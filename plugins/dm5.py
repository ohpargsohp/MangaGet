"""
plugins/dm5.py — DM5 圖片位址解析（第 3 層，命令式）

這是「無法用設定檔表達」的那一層。依請求數由少到多，有三種拿法，前一種不行才用下一種：

  1. 手機版 m.dm5.com：一個網頁就帶了整話的圖片網址（newImgs），每話只要 1 次請求
  2. 一般版章節頁：條漫類的頁面直接附上圖片（#barChapter img.load-src）
  3. chapterfun.ashx：一般頁漫的老方法，每兩頁問一次

手機版沒寫總頁數，所以任務的第一話、張數突然少很多的話、以及檔名不是從 1 開始的話
（網站把一話拆成上下兩半時，下半的檔名會接著編），會多讀一次一般版章節頁核對；對不上就整個任務改用後面兩種，寧可多問也不能把半話當成整話。

手機版與 chapterfun 的回應都是 Dean-Edwards packer 打包的 JS，由 _unpack_packed_js 還原。
第 3 層是反爬主戰場，這段邏輯脆弱且會隨站台改版失效——
這正是我們保留 plugin 機制、不強行塞進 YAML 的原因。

第 3 種 2026-10、第 1 與第 2 種 2026-12 在實站驗證，拿到的圖檔完全相同。
若哪天圖片數變成 0，日誌會印出 chapterfun 的原始回應供除錯。
"""

from __future__ import annotations

import re
from urllib.parse import quote, quote_plus, urljoin

from bs4 import BeautifulSoup

from core.http_gateway import Cancelled, HttpGateway, SiteBusy
from core.i18n import tr
from core.parser_engine import ImageList, SearchHit, pick_cover
from core.site_registry import SiteConfig


PARALLEL_LOOKUP = True      # 查圖片網址支援同時進行（設定頁會出現對應選項）

HOME = "https://www.dm5.com/"
SEARCH = HOME + "search?title={text}&language=1"
MOBILE = "https://m.dm5.com/m{cid}/"
MOBILE_UA = ("Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) "
             "Chrome/126.0.0.0 Mobile Safari/537.36")
MOBILE_MISSES = 2           # 手機版連續幾話拿不到，這個任務就不再試，免得每話都白問一次


def _extract_var(html: str, name: str) -> str | None:
    """
    從頁面抽取 JS 變數值。支援三種形式：
      1. 雙引號包住（可能含空格，如 DM5_VIEWSIGN_DT="2026-07-06 21:41:00"）
      2. 單引號包住
      3. 裸值（數字，如 DM5_CID=1318670）
    不要求 var 前綴（DM5 頁面可能為壓縮後的裸賦值）。
    以 (?![\\w]) 確保名稱完整比對，避免 DM5_VIEWSIGN 誤匹配 DM5_VIEWSIGN_DT。
    """
    # 引號值（含空格）
    m = re.search(rf'{re.escape(name)}\s*=\s*"([^"]*)"', html)
    if m:
        return m.group(1)
    m = re.search(rf"{re.escape(name)}\s*=\s*'([^']*)'", html)
    if m:
        return m.group(1)
    # 裸值（數字或無引號字串，到分號/逗號/空白為止）
    m = re.search(rf'{re.escape(name)}\s*=\s*([^;,\s]+)', html)
    return m.group(1) if m else None


def _unpack_packed_js(packed: str) -> str:
    """
    還原 Dean-Edwards packer：eval(function(p,a,c,k,e,d){...}('payload',radix,count,'w0|w1|...'.split('|')))
    以 base-N 解碼 token，用 k 陣列做字典替換。純 Python 實作，免 JS 引擎。
    """
    m = re.search(
        r"}\('(.*)',\s*(\d+),\s*(\d+),\s*'(.*?)'\.split\('\|'\)",
        packed, re.DOTALL,
    )
    if not m:
        return packed
    payload, radix, count, words_raw = m.group(1), int(m.group(2)), int(m.group(3)), m.group(4)
    words = words_raw.split("|")
    payload = payload.encode().decode("unicode_escape")

    def base_n(num: int, base: int) -> str:
        digits = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
        if num == 0:
            return "0"
        out = ""
        while num:
            out = digits[num % base] + out
            num //= base
        return out

    mapping = {}
    for i in range(count):
        key = base_n(i, radix)
        mapping[key] = words[i] if i < len(words) and words[i] else key

    return re.sub(r"\b\w+\b", lambda mo: mapping.get(mo.group(0), mo.group(0)), payload)


def _fetch_chapter_page(gw: HttpGateway, cfg: SiteConfig, chapter_url: str) -> str:
    resp = gw.get(chapter_url, overrides=cfg.http, referer=chapter_url,
                  description=tr("DM5 章節頁"), cookies={"isAdult": "1"})
    return resp.text if resp.status_code == 200 else ""


def _page_total(html: str) -> int | None:
    """章節頁自己宣告的總頁數（DM5_IMAGE_COUNT）；讀不到回 None。"""
    try:
        n = int(_extract_var(html, "DM5_IMAGE_COUNT") or "")
    except ValueError:
        return None
    return n if n > 0 else None


def cover_url(gw: HttpGateway, cfg: SiteConfig, comic_url: str) -> str | None:
    """漫畫主頁的封面圖網址。"""
    page = comic_url.replace(".com/rss-", ".com/manhua-")
    resp = gw.get(page, overrides=cfg.http, description=tr("DM5 封面"), cookies={"isAdult": "1"})
    if resp.status_code != 200:
        return None
    return pick_cover(resp.text, page, ("div.banner_detail_form .cover img", "div.banner_detail_form img"))


def comic_of(gw: HttpGateway, cfg: SiteConfig, chapter_url: str) -> str:
    """章節頁最上面有回到漫畫主頁的連結（要讀一頁）。"""
    if not re.search(r"dm5\.com/m\d+", chapter_url):
        return ""
    resp = gw.get(chapter_url, overrides=cfg.http, referer=HOME, description=tr("章節頁"), cookies={"isAdult": "1"})
    if resp.status_code != 200:
        return ""
    a = BeautifulSoup(resp.text, "html.parser").select_one('.right-arrow a[href^="/manhua-"], .view-header-2 a[href^="/manhua-"]')
    return urljoin(HOME, a["href"]) if a else ""


def search(gw: HttpGateway, cfg: SiteConfig, text: str) -> list[SearchHit]:
    page = SEARCH.format(text=quote(text))
    resp = gw.get(page, overrides=cfg.http, referer=HOME, description=tr("搜尋"), cookies={"isAdult": "1"})
    if resp.status_code != 200:
        raise OSError(f"HTTP {resp.status_code}")
    return parse_search(resp.text)


def parse_search(html: str) -> list[SearchHit]:
    """
    最上面可能有一部放大介紹（banner），其他在 .mh-item。
    DM5 找不到時不會說找不到，而是湊滿一頁名字有點像的，所以 sure 一律是 False。
    """
    soup = BeautifulSoup(html, "html.parser")
    hits = []
    for box in soup.select(".banner_detail_form, .mh-item"):
        a = box.select_one(".title a[href]")
        if a is None:
            continue
        img, style = box.select_one(".cover img"), box.select_one(".mh-cover[style]")
        found = re.search(r"url\(['\"]?([^'\")]+)", style["style"]) if style else None
        cover = img.get("src", "") if img else found.group(1) if found else ""
        last = box.select_one(".chapter a")
        name = last.get_text(strip=True) if last else ""
        hits.append(SearchHit(a.get("title") or a.get_text(strip=True), urljoin(HOME, a["href"]),
                              urljoin(HOME, cover) if cover else "", tr("最新 {title}", title=name) if name else ""))
    if not hits and "mh-list" not in html:
        raise OSError(tr("看不懂搜尋頁，網站可能改版了"))
    return hits


def resolve(gw: HttpGateway, cfg: SiteConfig, chapter_url: str, have=frozenset()) -> list[str]:
    """have：硬碟上已有的頁碼，用老方法時可以不查。"""
    # gw 是每個任務專用的，所以「這個任務學到的事」記在它身上（dm5_ 開頭的屬性）
    mobile = _from_mobile(gw, cfg, chapter_url)
    usual = getattr(gw, "dm5_usual", 0)             # 上一話核對過的張數
    if mobile and usual and len(mobile) * 2 >= usual and _page_no(mobile[0]) == 1:
        gw.dm5_usual = len(mobile)
        return _found(gw, mobile)

    html = _fetch_chapter_page(gw, cfg, chapter_url)
    total = _page_total(html)
    if mobile and total == len(mobile):
        gw.dm5_usual = total
        return _found(gw, mobile)
    if mobile and total:
        gw.dm5_mobile_off = True
        gw.log(tr("DM5: 手機版給 {got} 張、一般版標示 {total} 張，這個任務改用一般版",
                  got=len(mobile), total=total))

    direct = _direct_images(html)
    if total and len(direct) == total:
        return _found(gw, direct)

    cid = _extract_var(html, "DM5_CID")
    mid = _extract_var(html, "DM5_MID")
    dt = _extract_var(html, "DM5_VIEWSIGN_DT")
    # sign 直接讀 DM5_VIEWSIGN（DM5 已把算好的 MD5 簽章寫在頁面上，不需自行計算）
    sign = _extract_var(html, "DM5_VIEWSIGN")

    if not cid:
        gw.log(tr("DM5: 章節頁未找到 DM5_CID，可能被反爬阻擋或頁面結構已變更"))
        return ImageList(expected=total)
    if not sign or not dt:
        gw.log(tr("DM5: 缺少簽章參數 sign={sign} dt={dt}，無法請求 chapterfun", sign=sign, dt=dt))
        return ImageList(expected=total)

    if not total:
        # 不猜頁數：猜錯會變成「只抓到兩張卻以為抓完了」
        gw.log(tr("DM5: 章節頁讀不到總頁數 DM5_IMAGE_COUNT，頁面結構可能已變更"))
        return ImageList()

    base = chapter_url.rstrip("/")

    misses = [0]        # 連續失敗次數

    def fetch(g: HttpGateway, page: int) -> list[str]:
        """查第 page 頁。連續失敗 3 次就不再問，網站掛掉時才不會每頁都慢慢重試。"""
        if misses[0] >= 3:
            return []
        urls = query(g, page)
        misses[0] = 0 if urls else misses[0] + 1
        return urls

    def query(g: HttpGateway, page: int) -> list[str]:
        """請求 chapterfun 的第 page 頁；通常回傳「該頁 + 預載下一頁」兩張。失敗回空清單。"""
        params = (
            f"cid={cid}&page={page}&key=&language=1&gtk=6&_cid={cid}"
            f"&_mid={mid or ''}"
            f"&_dt={quote_plus(dt)}"
            f"&_sign={sign}"
        )
        fun_url = f"{base}/chapterfun.ashx?{params}"
        try:
            r = g.get(fun_url, overrides=cfg.http, referer=chapter_url,
                      description=f"DM5 chapterfun p{page}", cookies={"isAdult": "1"})
        except (Cancelled, SiteBusy):
            raise
        except Exception as exc:  # noqa: BLE001  一頁查不到不拖垮其他頁
            gw.log(tr("DM5: chapterfun 第{page}頁查詢失敗: {reason}", page=page, reason=exc))
            return []
        if r.status_code != 200 or not r.text.strip():
            gw.log(tr("DM5: chapterfun 第{page}頁回應異常 status={status}", page=page, status=r.status_code))
            _dump_chapterfun(gw, fun_url, r)
            return []
        unpacked = _unpack_packed_js(r.text)
        urls = _extract_image_urls(unpacked)
        if not urls:
            gw.log(tr("DM5: 第{page}頁解包後未取得圖片 URL", page=page))
            _dump_chapterfun(gw, fun_url, r, unpacked)
        return urls

    missing = [p for p in range(1, total + 1) if p not in have]
    if not missing:
        return ImageList([""] * total, expected=total)
    if len(missing) * 2 <= total:                   # 只缺一些：只問缺的那幾頁
        some = _lookup_missing(gw, fetch, missing)
        if len(some) == len(missing):
            gw.log(tr("DM5: 只查缺的 {n} 張（網站標示 {total} 張）", n=len(missing), total=total))
            return ImageList([some.get(p, "") for p in range(1, total + 1)], expected=total)
        misses[0] = 0                               # 對不起來就當作沒問過，照完整的方法重來

    # 每次回應通常帶兩頁，所以隔頁問即可（1、3、5…），請求數約減半。
    # 結果必須「不重複、而且剛好等於總頁數」才採用；對不上就改成每一頁都問。
    first = fetch(gw, 1)
    if not first:
        return ImageList(expected=total)
    out: list[str] | None = None
    if getattr(gw, "dm5_fast", True):
        out, answered = _gather(gw, fetch, misses, first, range(1 + len(first), total + 1, len(first)))
        if answered and len(out) != total:
            gw.log(tr("DM5: 隔頁查詢取得 {got} 張、應有 {total} 張，改成每頁都查", got=len(out), total=total))
            out = None
    if out is None:
        out, _ = _gather(gw, fetch, misses, first, range(2, total + 1))
        if len(out) == total:
            gw.dm5_fast = False   # 每頁都問才拿得齊，代表隔頁問不適用；本任務後續不再嘗試

    return _found(gw, out, total)


def _found(gw: HttpGateway, urls: list[str], total: int | None = None) -> ImageList:
    total = total or len(urls)
    gw.log(tr("DM5: 共解析出 {got} 張圖片（網站標示 {total} 張）", got=len(urls), total=total))
    return ImageList(urls, expected=total)


def _from_mobile(gw: HttpGateway, cfg: SiteConfig, chapter_url: str) -> list[str]:
    """手機版網頁 → 整話的圖片網址。沒開放、改版或看起來怪怪的都回空清單，交給後面的方法。"""
    m = re.search(r"/m(\d+)", chapter_url)
    if not m or getattr(gw, "dm5_mobile_off", False):
        return []
    url = MOBILE.format(cid=m.group(1))
    try:
        r = gw.get(url, overrides={**cfg.http, "user_agent": MOBILE_UA}, referer=url,
                   description=tr("DM5 手機版"), cookies={"isAdult": "1"})
        urls = _mobile_images(r.text, m.group(1)) if r.status_code == 200 else []
    except (Cancelled, SiteBusy):
        raise
    except Exception:  # noqa: BLE001  原因 gw 已經寫進日誌；手機版連不上不代表一般版也連不上
        urls = []
    gw.dm5_mobile_missed = 0 if urls else getattr(gw, "dm5_mobile_missed", 0) + 1
    if gw.dm5_mobile_missed >= MOBILE_MISSES:
        gw.dm5_mobile_off = True
        gw.log(tr("DM5: 手機版拿不到這部漫畫的圖片，這個任務改用一般版"))
    return urls


def _mobile_images(html: str, cid: str) -> list[str]:
    """
    var newImgs=['https://…/<漫畫>/<話>/<頁碼>_xxxx.jpg?cid=…&key=…', …]，外面再包一層 packer。
    每張都要屬於這一話，而且檔名開頭的編號一張接一張，才採用。
    """
    for script in re.findall(r"<script[^>]*>([\s\S]*?)</script>", html):
        if "newImgs" not in script:
            continue
        found = re.search(r"newImgs\s*=\s*\[([^\]]*)\]", _unpack_packed_js(script))
        urls = re.findall(r"""['"](https?://[^'"]+)['"]""", found.group(1)) if found else []
        first = _page_no(urls[0]) if urls else None
        if first and all(f"/{cid}/" in u and _page_no(u) == i for i, u in enumerate(urls, first)):
            return urls
    return []


def _page_no(url: str) -> int | None:
    """圖片檔名開頭的編號，例如 …/15_1711.jpg → 15。"""
    m = re.search(r"/(\d+)_[^/]*$", url.split("?", 1)[0])
    return int(m.group(1)) if m else None


def _direct_images(html: str) -> list[str]:
    """一般版章節頁直接附的圖片（條漫類）；沒有就回空清單。"""
    if "load-src" not in html:
        return []
    tags = BeautifulSoup(html, "html.parser").select("#barChapter img.load-src")
    return list(dict.fromkeys(src for t in tags if (src := (t.get("data-src") or "").strip()).startswith("http")))


def _lookup_missing(gw: HttpGateway, fetch, missing: list[int]) -> dict[int, str]:
    """只問缺的頁，回傳 {頁碼: 網址}。每次回應通常連下一頁也給，所以相鄰的兩頁問一次就好。"""
    asks: list[int] = []
    for p in missing:
        if not asks or p > asks[-1] + 1:
            asks.append(p)
    out: dict[int, str] = {}
    shift: set = set()          # 檔名編號和頁碼差多少；拆成兩半的話不是 0，但整話應該都一樣

    def take(page: int, urls: list[str]) -> None:
        for p, u in enumerate(urls, page):
            if p in missing:
                out.setdefault(p, u)
                shift.add((_page_no(u) or p) - p)
    for page, urls in zip(asks, gw.map(fetch, asks)):
        take(page, urls)
    for page in missing:                            # 沒有順便給下一頁的，補問
        if page not in out and page not in asks:
            take(page, fetch(gw, page))
    return out if len(shift) <= 1 else {}


def _gather(gw: HttpGateway, fetch, misses: list[int], first: list[str], pages) -> tuple[list[str], bool]:
    """
    同時查 pages 各頁，依頁序合併並去重。查失敗的頁會逐一補查；補查又失敗就從那頁截斷，
    因為後面的圖片會對不上頁碼。回傳 (圖片網址, 是否每頁都有回應)。
    """
    pages = list(pages)
    results = gw.map(fetch, pages)
    failed = [i for i, urls in enumerate(results) if not urls]
    if failed and gw.lookup_workers > 1:
        gw.slow_down()
        gw.log(tr("DM5: {failed} 頁查詢失敗，改為逐頁補查；之後同時查 {lookups} 個",
                  failed=len(failed), lookups=gw.lookup_workers))
        for i in failed:
            misses[0] = 0
            results[i] = fetch(gw, pages[i])
            if not results[i]:
                break
    out: list[str] = []
    seen: set[str] = set()
    for urls in [first, *results]:
        if not urls:
            break
        for u in urls:
            path = u.split("?", 1)[0]      # 不同次查詢的 key 可能不同，只比路徑
            if path not in seen:
                seen.add(path)
                out.append(u)
    return out, all(results)


def _extract_image_urls(unpacked_js: str) -> list[str]:
    """
    從解包後的 dm5imagefun() JS 抽出圖片直鏈。

    DM5 實際格式（2026 驗證）：
        var cid=1318670;
        var key='6b19e95b...';
        var pix="https://xxx.cdndm5.com/81/80792/1318670";
        var pvalue=["/1_8702.jpg","/2_2994.jpg"];
        pvalue[i] = pix + pvalue[i] + '?cid=' + cid + '&key=' + key
    最終 URL = pix + 檔名 + "?cid={cid}&key={key}"
    """
    urls: list[str] = []

    pix_m = re.search(r'''var\s+pix\s*=\s*["']([^"']+)["']''', unpacked_js)
    pvalue_m = re.search(r'var\s+pvalue\s*=\s*\[([^\]]*)\]', unpacked_js)

    if pix_m and pvalue_m:
        pix = pix_m.group(1)
        cid_m = re.search(r'var\s+cid\s*=\s*([^;]+);', unpacked_js)
        key_m = re.search(r'''var\s+key\s*=\s*["']([^"']*)["']''', unpacked_js)
        cid = cid_m.group(1).strip() if cid_m else ""
        key = key_m.group(1) if key_m else ""
        query = f"?cid={cid}&key={key}" if (cid or key) else ""
        for a, b in re.findall(r"'([^']+)'|\"([^\"]+)\"", pvalue_m.group(1)):
            name = a or b
            urls.append(pix + name + query)
        return urls

    # 退路 1：舊格式 var d=['完整http網址', ...]
    arr = re.search(r"=\s*\[([^\]]*)\]", unpacked_js)
    scope = arr.group(1) if arr else unpacked_js
    for a, b in re.findall(r"'([^']+)'|\"([^\"]+)\"", scope):
        u = a or b
        if u.startswith("http"):
            urls.append(u)
    return urls


def _dump_chapterfun(gw: HttpGateway, url: str, response, unpacked: str = "") -> None:
    """chapterfun 失敗時記錄請求與回應，供除錯（不中斷流程）。"""
    gw.log(tr("=== DM5 chapterfun 診斷 ==="))
    gw.log(f"  request: {url}")
    gw.log(f"  status : {getattr(response, 'status_code', '?')}")
    body = getattr(response, "text", "") or ""
    gw.log(tr("  response(前500字): {body}", body=body[:500]))
    if unpacked:
        gw.log(tr("  unpacked(前500字): {body}", body=unpacked[:500]))
