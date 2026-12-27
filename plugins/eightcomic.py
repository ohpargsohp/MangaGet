"""
plugins/eightcomic.py — 無限動漫（8comic.com）

漫畫頁   https://www.8comic.com/html/<編號>.html               章節在 onclick="cview('<編號>-<話>.html',…)"
閱讀頁   https://articles.onemoreplace.tw/online/new-<編號>.html?ch=<話>   網站公開的閱讀器

兩個重點：
1. 閱讀頁必須帶 Referer: https://www.8comic.com/，否則會回一頁不相干的文章（以前以為的「假頁面」）。
2. 圖片網址由頁面上一段 JS 組出來，變數名稱每次都隨機。這裡用 core.minijs 照著執行，不猜變數名。

主站的 /view/ 閱讀器是 VIP 會員專用，本 plugin 不使用。
"""

from __future__ import annotations

import re
from urllib.parse import parse_qs, quote, urljoin, urlsplit

from bs4 import BeautifulSoup

from core.http_gateway import HttpGateway, SiteSays
from core.i18n import tr
from core.minijs import Interpreter, JsError, js_unescape
from core.parser_engine import About, Chapter, ImageList, ParseResult, SearchHit, pick_cover, pick_intro
from core.site_registry import SiteConfig

HOME = "https://www.8comic.com/"
SEARCH = HOME + "search/?key={text}"
READER = "https://articles.onemoreplace.tw/online/new-{comic}.html?ch={chapter}"

_CVIEW = re.compile(r"cview\(\s*['\"](\d+)-([0-9]+[a-z]?)\.html['\"]")
_RENDER = re.compile(r"\$\(\s*['\"]#comics-pics['\"]\s*\)\s*\.html\(\s*([\w$]+)\s*\)")
_AZ = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _fetch(gw: HttpGateway, cfg: SiteConfig, url: str, what: str) -> str:
    """抓頁面並正確解碼（伺服器不一定標明編碼；現為 UTF-8，舊頁可能是 Big5）。"""
    resp = gw.get(url, overrides=cfg.http, referer=HOME, description=f"8comic {what}")
    if resp.status_code != 200:
        gw.log(f"8comic: {what} HTTP {resp.status_code} {url}")
        return ""
    try:
        return resp.content.decode("utf-8")
    except UnicodeDecodeError:
        return resp.content.decode("big5hkscs", errors="replace")


def _comic_page(url: str) -> str:
    """任何一種 8comic 網址 → 漫畫頁網址。"""
    m = re.search(r"/(?:html/|online/new-|view/)(\d+)", url)
    return f"{HOME}html/{m.group(1)}.html" if m else url


# ---------- 章節清單與封面 ----------
def list_chapters(gw: HttpGateway, cfg: SiteConfig, url: str) -> ParseResult:
    page = _comic_page(url)
    html = _fetch(gw, cfg, page, tr("漫畫頁"))
    title, chapters = parse_comic(html)
    return ParseResult(title, chapters, {"source_url": page, "body_len": len(html)}, _about(html, page))


def parse_comic(html: str) -> tuple[str, list[Chapter]]:
    soup = BeautifulSoup(html, "html.parser")
    for s in soup("script"):
        s.decompose()
    head = soup.select_one(".item_content_box .h2")
    title = _clean(head.get_text()) if head else ""
    chapters, seen = [], set()
    for a in soup.select("#chapters a[onclick], .comic_chapters a[onclick]"):
        m = _CVIEW.search(a["onclick"])
        if not m or m.group(2) in seen:
            continue
        seen.add(m.group(2))
        name = _clean(a.get_text()) or f"{m.group(2)}話"
        chapters.append(Chapter(name, READER.format(comic=m.group(1), chapter=m.group(2))))
    chapters.reverse()              # 網站是舊到新；和其他站一致，改成最新的在前面
    return title, chapters


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|]', "_", text)).strip()


def about(gw: HttpGateway, cfg: SiteConfig, comic_url: str) -> About:
    page = _comic_page(comic_url)
    return _about(_fetch(gw, cfg, page, tr("漫畫頁")), page)


def _about(html: str, page: str) -> About:
    return About(pick_intro(html, (".item_info_detail",)), pick_cover(html, page, (".item-cover img",)) or "")


def comic_of(gw: HttpGateway, cfg: SiteConfig, chapter_url: str) -> str:
    """章節網址裡就有漫畫編號，不用連網。"""
    return _comic_page(chapter_url) if re.search(r"onemoreplace\.tw/online/new-\d+", chapter_url) else ""


# ---------- 搜尋 ----------
def search(gw: HttpGateway, cfg: SiteConfig, text: str) -> list[SearchHit]:
    html = _fetch(gw, cfg, SEARCH.format(text=quote(text)), tr("搜尋"))
    if not html:
        raise SiteSays(tr("網站沒有給搜尋結果"))
    return parse_search(html)


def parse_search(html: str) -> list[SearchHit]:
    """網站只列出真的符合的，連別名都認得（搜「灌籃高手」會找到「男兒當入樽」），所以 sure 一律是 True。"""
    soup = BeautifulSoup(html, "html.parser")
    hits = []
    for card in soup.select("a.cu-card[href]"):
        title = card.select_one(".cu-title")
        name = " ".join(title.get_text().split()) if title else ""
        if not name:
            continue
        img = card.select_one("img")
        cover = (img.get("data-cc-src") or img.get("src") or "") if img else ""
        info = " ".join(t for s in (".cu-range", ".cu-end") if (e := card.select_one(s)) and (t := e.get_text(strip=True)))
        hits.append(SearchHit(name, urljoin(HOME, card["href"]), urljoin(HOME, cover) if cover else "", info, sure=True))
    if not hits and not soup.select_one(".comic-search-results"):
        raise SiteSays(tr("看不懂搜尋頁，網站可能改版了"))
    return hits


# ---------- 圖片網址 ----------
def resolve(gw: HttpGateway, cfg: SiteConfig, chapter_url: str) -> list[str]:
    html = _fetch(gw, cfg, chapter_url, tr("閱讀頁"))
    if not html:
        return ImageList()
    chapter = parse_qs(urlsplit(chapter_url).query).get("ch", ["1"])[0]
    try:
        urls = decode_images(html, chapter, chapter_url)
    except JsError as exc:
        gw.log(tr("8comic: 圖片網址解不出來，網站可能改版了：{reason}", reason=exc))
        head = re.search(r"<title>([\s\S]*?)</title>", html)
        gw.log(tr("8comic: 頁面標題「{title}」，長度 {size}",
                  title=head.group(1).strip()[:80] if head else tr("無"), size=len(html)))
        return ImageList()
    gw.log(tr("8comic: 共解析出 {n} 張圖片", n=len(urls)))
    return ImageList(urls, expected=len(urls))


def decode_images(html: str, chapter: str, page_url: str) -> list[str]:
    """閱讀頁 HTML → 圖片網址。任何一步對不上都丟 JsError，不回傳可疑的結果。"""
    script = render = None
    for m in re.finditer(r"<script[^>]*>([\s\S]*?)</script>", html):
        render = _RENDER.search(m.group(1))
        if render:
            script = m.group(1)
            break
    if script is None:
        raise JsError(tr("頁面裡沒有圖片腳本"))
    start = script.find("var ch=")
    source = script[max(0, start):render.start()]    # 只執行到組出圖片 HTML 為止
    env = Interpreter({"request": lambda _name=None: chapter, "lc": _lc, "nn": _nn, "mm": _mm}).run(source)
    markup = env.get(render.group(1))
    if not isinstance(markup, str):
        raise JsError(tr("腳本沒有產生圖片清單"))
    urls = [urljoin(page_url, js_unescape(s)) for s in re.findall(r'<img\s+s="([^"]+)"', markup)]
    # 找不到指定的那一話時，腳本會默默用最後一話的資料，所以一定要核對
    if not _belongs(urls, env.get("ti"), chapter):
        raise JsError(tr("算出來的圖片不屬於第 {chapter} 話", chapter=chapter))
    return urls


def _belongs(urls: list[str], comic, chapter: str) -> bool:
    """每張圖的路徑都應該是 /<伺服器>/<漫畫編號>/<話>/<頁碼>_xxx.jpg，且頁碼從 1 連續。"""
    number = chapter.rstrip("abcdefghijklmnopqrstuvwxyz")
    part = chapter[len(number):]            # 有指定 a、b 就要對；沒指定的話，網站給的是那一話的第一份
    for i, u in enumerate(urls, 1):
        m = re.fullmatch(r"/\d+/(\d+)/(\d+)([a-z]?)/(\d+)_\w+\.\w+", urlsplit(u).path)
        if not m or m.group(1) != str(comic) or m.group(2) != number or (part and m.group(3) != part) or int(m.group(4)) != i:
            return False
    return bool(urls)


# 網站放在共用 js 檔裡的三個小函式
def _lc(v=""):
    """兩個字母 → 數字（52 進位）；其他長度原樣返回。"""
    if len(v) != 2:
        return v
    hi, lo = _AZ.find(v[0]), _AZ.find(v[1])
    return 8000 + lo if v[0] == "Z" else hi * 52 + lo


def _nn(n=0):
    return f"{int(n):03d}"


def _mm(p=0):
    return (int(p) - 1) // 10 % 10 + (int(p) - 1) % 10 * 3
