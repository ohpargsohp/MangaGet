"""
plugins/dm5.py — DM5 圖片位址解析（第 3 層，命令式）

這是「無法用設定檔表達」的那一層。DM5 的圖片交付流程：
  1. 章節頁 HTML 內嵌 DM5_CID / DM5_MID / DM5_SIGN / DM5_VIEWSIGN 等變數
  2. 以這些參數呼叫 chapterfun.ashx，回傳一段 Dean-Edwards packer 打包的混淆 JS
  3. 解包後得到 var d=[...] 圖片直鏈陣列

因為第 3 層是反爬主戰場，這段邏輯脆弱且會隨站台改版失效——
這正是我們保留 plugin 機制、不強行塞進 YAML 的原因。

2026-10 已由使用者在實站驗證可下載。若哪天圖片數變成 0，日誌會印出
chapterfun 的原始回應供除錯。
"""

from __future__ import annotations

import re
from urllib.parse import quote_plus

from core.http_gateway import HttpGateway
from core.i18n import tr
from core.parser_engine import ImageList, pick_cover
from core.site_registry import SiteConfig


PARALLEL_LOOKUP = True      # 查圖片網址支援同時進行（設定頁會出現對應選項）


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


def count_images(gw: HttpGateway, cfg: SiteConfig, chapter_url: str) -> int | None:
    """這一章應該有幾張圖。只抓一次章節頁，供核對舊資料夾用；不知道就回 None。"""
    return _page_total(_fetch_chapter_page(gw, cfg, chapter_url))


def resolve(gw: HttpGateway, cfg: SiteConfig, chapter_url: str) -> list[str]:
    html = _fetch_chapter_page(gw, cfg, chapter_url)

    cid = _extract_var(html, "DM5_CID")
    mid = _extract_var(html, "DM5_MID")
    dt = _extract_var(html, "DM5_VIEWSIGN_DT")
    # sign 直接讀 DM5_VIEWSIGN（DM5 已把算好的 MD5 簽章寫在頁面上，不需自行計算）
    sign = _extract_var(html, "DM5_VIEWSIGN")
    total = _page_total(html)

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

    gw.log(tr("DM5: 共解析出 {got} 張圖片（網站標示 {total} 張）", got=len(out), total=total))
    return ImageList(out, expected=total)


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
