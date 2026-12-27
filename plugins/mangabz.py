"""
plugins/mangabz.py — Mangabz（mangabz.com，繁體）

漫畫頁   https://mangabz.com/<編號>bz/     一頁就有全部章節、封面和內容簡介
章節頁   https://mangabz.com/m<話>/        只有總頁數和簽章；圖片網址要另外問 chapterimage.ashx

跟 DM5 是同一套系統，但沒有「一次給整話」的手機版。chapterimage.ashx 每次回答兩張（問的那頁和下一頁），
所以隔頁問就好。回應是打包過的 JS，由 core.packed 還原。2026-12 在實站驗證。
"""

from __future__ import annotations

import re
from urllib.parse import quote, quote_plus, urljoin

from bs4 import BeautifulSoup

from core.http_gateway import Cancelled, HttpGateway, SiteBusy, SiteSays
from core.i18n import tr
from core.packed import unpack
from core.parser_engine import About, Chapter, ImageList, ParseResult, SearchHit, pick_cover, pick_intro
from core.site_registry import SiteConfig

PARALLEL_LOOKUP = True

HOME = "https://mangabz.com/"
SEARCH = HOME + "search?title={text}"


def _fetch(gw: HttpGateway, cfg: SiteConfig, url: str, what: str) -> str:
    resp = gw.get(url, overrides=cfg.http, referer=HOME, description=f"Mangabz {what}")
    if resp.status_code != 200:
        gw.log(f"Mangabz: {what} HTTP {resp.status_code} {url}")
        return ""
    return resp.content.decode("utf-8", errors="replace")


# ---------- 漫畫頁 ----------
def list_chapters(gw: HttpGateway, cfg: SiteConfig, url: str) -> ParseResult:
    if re.search(r"/m\d+", url):                    # 貼的是某一話的網址：先找回漫畫頁
        url = comic_of(gw, cfg, url) or url
    html = _fetch(gw, cfg, url, tr("漫畫頁"))
    title, chapters = parse_comic(html)
    return ParseResult(title, chapters, {"source_url": url, "body_len": len(html)}, _about(html, url))


def parse_comic(html: str) -> tuple[str, list[Chapter]]:
    soup = BeautifulSoup(html, "html.parser")
    head = soup.select_one(".detail-info-title")
    chapters = []
    for a in soup.select("#chapterlistload a.detail-list-form-item[href]"):
        for pages in a.select("span"):              # 「（20P）」
            pages.extract()
        if name := _clean(a.get_text()):
            chapters.append(Chapter(name, urljoin(HOME, a["href"])))
    return _clean(head.get_text()) if head else "", chapters


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|]', "_", text)).strip()


def about(gw: HttpGateway, cfg: SiteConfig, comic_url: str) -> About:
    return _about(_fetch(gw, cfg, comic_url, tr("漫畫頁")), comic_url)


def _about(html: str, page: str) -> About:
    return About(pick_intro(html, (".detail-info-content",)), pick_cover(html, page, ("img.detail-info-cover",)) or "")


def comic_of(gw: HttpGateway, cfg: SiteConfig, chapter_url: str) -> str:
    """章節頁最上面有回到漫畫頁的連結（要讀一頁）。"""
    if not re.search(r"mangabz\.com/m\d+", chapter_url):
        return ""
    m = re.search(r'class="top-title"[^>]*>\s*<a href="(/\d+bz/)"', _fetch(gw, cfg, chapter_url, tr("章節頁")))
    return urljoin(HOME, m.group(1)) if m else ""


# ---------- 搜尋 ----------
def search(gw: HttpGateway, cfg: SiteConfig, text: str) -> list[SearchHit]:
    html = _fetch(gw, cfg, SEARCH.format(text=quote(text)), tr("搜尋"))
    if not html:
        raise SiteSays(tr("網站沒有給搜尋結果"))
    return parse_search(html)


def parse_search(html: str) -> list[SearchHit]:
    """會混進名字有點像的，所以 sure 一律是 False。"""
    soup = BeautifulSoup(html, "html.parser")
    hits = []
    for box in soup.select(".mh-item"):
        a = box.select_one(".title a[href]")
        if a is None:
            continue
        img, last = box.select_one("img.mh-cover"), box.select_one(".chapter a")
        name = last.get_text(strip=True) if last else ""
        hits.append(SearchHit(a.get("title") or a.get_text(strip=True), urljoin(HOME, a["href"]),
                              urljoin(HOME, img["src"]) if img and img.get("src") else "",
                              tr("最新 {title}", title=name) if name else ""))
    if not hits and "mh-list" not in html:
        raise SiteSays(tr("看不懂搜尋頁，網站可能改版了"))
    return hits


# ---------- 圖片網址 ----------
def _var(html: str, name: str) -> str:
    m = re.search(rf"\b{name}\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|(\d+))", html)
    return next((g for g in m.groups() if g), "") if m else ""


def resolve(gw: HttpGateway, cfg: SiteConfig, chapter_url: str, have=frozenset()) -> list[str]:
    """have：硬碟上已有的頁碼，可以不查。"""
    html = _fetch(gw, cfg, chapter_url, tr("章節頁"))
    cid, mid, sign, dt = (_var(html, f"MANGABZ_{n}") for n in ("CID", "MID", "VIEWSIGN", "VIEWSIGN_DT"))
    total = int(_var(html, "MANGABZ_IMAGE_COUNT") or 0)
    if not (total and cid and sign and dt):
        gw.log(tr("Mangabz: 章節頁讀不到總頁數或簽章，網站可能改版了"))
        return ImageList()

    misses = [0]        # 連續幾次問不到；網站掛掉時不要每一頁都慢慢重試

    def ask(g: HttpGateway, page: int) -> list[str]:
        if misses[0] >= 3:
            return []
        url = (f"{chapter_url.rstrip('/')}/chapterimage.ashx?cid={cid}&page={page}&key=&_cid={cid}&_mid={mid}"
               f"&_dt={quote_plus(dt)}&_sign={sign}")
        try:
            r = g.get(url, overrides=cfg.http, referer=chapter_url, description=f"Mangabz p{page}", kind="part")
            urls = image_urls(r.text) if r.status_code == 200 else []
        except (Cancelled, SiteBusy):
            raise
        except Exception:  # noqa: BLE001  原因 gw 已經寫進日誌；一頁查不到不拖垮其他頁
            urls = []
        misses[0] = 0 if urls else misses[0] + 1
        return urls

    need = [p for p in range(1, total + 1) if p not in have]
    asks: list[int] = []
    for p in need:
        if not asks or p > asks[-1] + 1:
            asks.append(p)
    found: dict[int, str] = {}
    for page, urls in zip(asks, gw.map(ask, asks)):
        found.update((p, u) for p, u in enumerate(urls, page) if p in need)
    for page in need:                               # 沒有順便給到的，一頁一頁補問
        if page not in found:
            misses[0] = min(misses[0], 2)
            found.update((p, u) for p, u in enumerate(ask(gw, page), page) if p in need)
    names = [u.split("?", 1)[0] for u in found.values()]
    if len(set(names)) != len(names):               # 兩頁給同一張，表示編號對不上，寧可不要
        gw.log(tr("Mangabz: 圖片編號對不上，這一話先不下載"))
        return ImageList(expected=total)
    gw.log(tr("Mangabz: 共解析出 {got} 張圖片（網站標示 {total} 張）", got=len(found) + total - len(need), total=total))
    return ImageList([found.get(p, "") for p in range(1, total + 1)], expected=total)


def image_urls(packed: str) -> list[str]:
    """pix（資料夾）＋ pvalue（檔名）＋ cid、key 組出圖片網址。"""
    js = unpack(packed)
    pix = re.search(r"\bpix\s*=\s*[\"']([^\"']+)", js)
    names = re.search(r"\bpvalue\s*=\s*\[([^\]]*)\]", js)
    if not pix or not names:
        return []
    cid, key = re.search(r"\bcid\s*=\s*(\w+)", js), re.search(r"\bkey\s*=\s*[\"']([^\"']*)", js)
    tail = f"?cid={cid.group(1) if cid else ''}&key={key.group(1) if key else ''}"
    return [pix.group(1) + n + tail for n in re.findall(r"[\"']([^\"']+)[\"']", names.group(1))]
