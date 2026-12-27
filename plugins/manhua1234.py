"""
plugins/manhua1234.py — 漫畫1234（m.wmh1234.com）

漫畫頁   /comic/<編號>.html                一頁就有全部章節、封面和內容簡介
章節頁   /comic/<編號>/<話>.html           只有一行「跳到閱讀頁」，閱讀頁在另一個網域
閱讀頁   https://reader…/r/<代碼>          整話的圖片網址都在頁面裡，帶期限和簽章
搜尋     /search/<字>

三件事要注意：
  1. 簡體版和繁體版是分開的兩部，所以搜尋時兩種寫法都要問（不宣告 BOTH_SCRIPTS）
  2. 有的話要會員或金幣（閱讀頁的 data-chapter-vip、data-chapter-cion），網站自己的 JS 會先確認權限。
     這種的不抓，就算頁面裡有圖片網址也一樣；兩個標記少了一個、看不懂，也當成要付費
  3. 圖片和封面的網址會過期，不要存起來重用
不需要登入。2026-12 在實站驗證。
"""

from __future__ import annotations

import re
from urllib.parse import quote, urljoin

from bs4 import BeautifulSoup

from core.hanzi import fold
from core.http_gateway import HttpGateway, SiteSays
from core.i18n import tr
from core.parser_engine import About, Chapter, ImageList, ParseResult, SearchHit, pick_cover, pick_intro
from core.site_registry import SiteConfig

SIMPLIFIED = True

HOME = "https://m.wmh1234.com"
_PATH = re.compile(r"/comic/(\d+)(?:/(\d+))?\.html")
_JUMP = re.compile(r"location\.replace\(\s*[\"'](https://[^\"'\s]+)[\"']")


def _home(cfg: SiteConfig) -> str:
    return (cfg.base_url or HOME).rstrip("/")


def _comic_page(cfg: SiteConfig, url: str) -> str:
    m = _PATH.search(url)
    return f"{_home(cfg)}/comic/{m.group(1)}.html" if m else url


def _fetch(gw: HttpGateway, cfg: SiteConfig, url: str, what: str, kind: str = "page") -> str:
    resp = gw.get(url, overrides=cfg.http, referer=_home(cfg) + "/", description=tr("漫畫1234 {what}", what=what), kind=kind)
    if resp.status_code != 200:
        gw.log(tr("漫畫1234: {what} HTTP {code} {url}", what=what, code=resp.status_code, url=url))
        return ""
    return resp.content.decode("utf-8", errors="replace")


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|]', "_", text)).strip()


# ---------- 漫畫頁 ----------
def list_chapters(gw: HttpGateway, cfg: SiteConfig, url: str) -> ParseResult:
    page = _comic_page(cfg, url)
    html = _fetch(gw, cfg, page, tr("漫畫頁"))
    title, chapters = parse_comic(html, page)
    return ParseResult(title, chapters, {"source_url": page, "body_len": len(html)}, _about(html, page))


def parse_comic(html: str, page: str) -> tuple[str, list[Chapter]]:
    """網站已經是最新的在前面。有的連結是「下載 APP」，不是話。"""
    soup = BeautifulSoup(html, "html.parser")
    head = soup.select_one("#mintWorkTitle")
    chapters = [Chapter(_clean(a.get_text()), urljoin(page, a["href"]))
                for a in soup.select(".mint-chapter-grid a[href]") if _PATH.search(a["href"]) and a.get_text(strip=True)]
    return _clean(head.get_text()) if head else "", chapters


def about(gw: HttpGateway, cfg: SiteConfig, comic_url: str) -> About:
    page = _comic_page(cfg, comic_url)
    return _about(_fetch(gw, cfg, page, tr("漫畫頁")), page)


def _about(html: str, page: str) -> About:
    return About(pick_intro(html, ("#mintIntroPanel > div",)), pick_cover(html, page, ("#mintWorkCover",)) or "")


def comic_of(gw: HttpGateway, cfg: SiteConfig, chapter_url: str) -> str:
    """章節網址裡就有漫畫編號，不用連網。"""
    m = _PATH.search(chapter_url)
    return _comic_page(cfg, chapter_url) if m and m.group(2) and cfg.matches(chapter_url) else ""


# ---------- 搜尋 ----------
def search(gw: HttpGateway, cfg: SiteConfig, text: str) -> list[SearchHit]:
    html = _fetch(gw, cfg, f"{_home(cfg)}/search/{quote(text, safe='')}", tr("搜尋"))
    if not html:
        raise SiteSays(tr("網站沒有給搜尋結果"))
    return parse_search(html, text, _home(cfg))


def parse_search(html: str, text: str, home: str) -> list[SearchHit]:
    """結果後面還有一排「推薦漫畫」，那不是結果，不要。"""
    soup = BeautifulSoup(html, "html.parser")
    count = re.search(r"共\s*(\d+)\s*个结果", soup.get_text(" "))
    if not count:
        raise SiteSays(tr("看不懂搜尋頁，網站可能改版了"))
    hits = []
    for card in soup.select(".comic-card")[:int(count.group(1))]:
        a, name = card.select_one("a.comic-card__link[href]"), card.select_one(".comic-card__title")
        if a is None or name is None or card.find_parent(class_="comic-section"):
            continue
        img, last = card.select_one("img"), card.select_one(".comic-card__chapter")
        title, newest = name.get_text(strip=True), last.get_text(strip=True) if last else ""
        hits.append(SearchHit(title, urljoin(home, a["href"]), urljoin(home, img.get("data-src") or "") if img and img.get("data-src") else "",
                              tr("最新 {title}", title=newest) if newest else "", sure=fold(text) in fold(title)))
    return hits


# ---------- 圖片網址 ----------
def resolve(gw: HttpGateway, cfg: SiteConfig, chapter_url: str) -> list[str]:
    html = _fetch(gw, cfg, chapter_url, tr("章節頁"))
    if jump := _JUMP.search(html):
        html = _fetch(gw, cfg, jump.group(1), tr("章節頁"), "part")
    if not html:
        return ImageList()
    urls = image_urls(html)
    gw.log(tr("漫畫1234: 共解析出 {n} 張圖片", n=len(urls)))
    return ImageList(urls, expected=len(urls) or None)


def image_urls(html: str) -> list[str]:
    """要會員或金幣的丟 PermissionError，原因會顯示給使用者看。"""
    soup = BeautifulSoup(html, "html.parser")
    reader = soup.select_one("[data-mint-reader]")
    if reader is None:
        return []
    if any(reader.get(k, "").strip() != "0" for k in ("data-chapter-vip", "data-chapter-cion")):
        raise PermissionError(tr("這一話要會員或付費才能看，MangaGet 不抓"))
    return [i["data-src"] for i in reader.select("img.reader-image[data-src]")]
