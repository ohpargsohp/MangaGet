"""
plugins/manhuagui.py — 漫畫櫃（manhuagui.com，網頁是簡體，圖裡的字簡繁都有）

漫畫頁   /comic/<編號>/              一頁就有全部章節、封面和內容簡介
章節頁   /comic/<編號>/<話>.html     整話的圖片清單就在頁面裡，不用再問
搜尋     /s/<字>.html                只認得簡體，所以先轉成簡體再問；會比對別名

三件事要注意：
  1. 網站規定讀網頁要隔 10 秒（yaml 的 page_interval），抓太快會被封 IP，所以圖片也抓慢一點（yaml 的 speed）
  2. 圖片清單是打包過的 JS，字典那一段又用 LZString 壓縮過（core/lzstring.py）
  3. 限制級的漫畫，要先確認滿 18 歲才顯示清單（頁面上有 checkAdult）。清單就在 __VIEWSTATE 裡，用 LZString 壓縮；
     使用者在「網站」頁打開「自動確認年齡」才解開，沒打開就說原因
2026-12 在實站驗證。
"""

from __future__ import annotations

import json
import re
from urllib.parse import quote, urljoin

from bs4 import BeautifulSoup

from core.hanzi import fold, simplified
from core.http_gateway import HttpGateway, SiteSays
from core.i18n import tr
from core.lzstring import decompress
from core.packed import unpack
from core.parser_engine import AGE, About, Chapter, ImageList, ParseResult, SearchHit, pick_cover, pick_intro
from core.site_registry import SiteConfig

SIMPLIFIED = True
AGE_GATE = True             # 有的漫畫要先確認年齡，見 has_age_gate()
BOTH_SCRIPTS = True         # 繁體在 search() 裡就轉好了，不用問兩次

HOME = "https://www.manhuagui.com"
IMAGES = "https://eu1.hamreus.com"
_GATE = re.compile(r"\bid=.(?:checkAdult|__VIEWSTATE)\b")
_HIDDEN = re.compile(r"\bid=.__VIEWSTATE.[^>]*\bvalue=.([A-Za-z0-9+/=]+)")
_PATH = re.compile(r"/comic/(\d+)(?:/(\d+)\.html)?")
_PACKED = re.compile(r"(\}\('.*',\d+,\d+,)'([A-Za-z0-9+/=]+)'\[[^\]]*\]\('\\x7c'\)", re.DOTALL)


def _home(cfg: SiteConfig) -> str:
    return (cfg.base_url or HOME).rstrip("/")


def _comic_page(cfg: SiteConfig, url: str) -> str:
    """手機版、繁體版的網址都換成一般的。"""
    m = _PATH.search(url)
    return f"{_home(cfg)}/comic/{m.group(1)}/" if m else url


def _fetch(gw: HttpGateway, cfg: SiteConfig, url: str, what: str) -> str:
    resp = gw.get(url, overrides=cfg.http, referer=_home(cfg) + "/", description=tr("漫畫櫃 {what}", what=what))
    if resp.status_code != 200:
        gw.log(tr("漫畫櫃: {what} HTTP {code} {url}", what=what, code=resp.status_code, url=url))
        return ""
    return resp.content.decode("utf-8", errors="replace")


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|]', "_", text)).strip()


# ---------- 漫畫頁 ----------
def list_chapters(gw: HttpGateway, cfg: SiteConfig, url: str) -> ParseResult:
    page = _comic_page(cfg, url)
    html = _fetch(gw, cfg, page, tr("漫畫頁"))
    title, chapters = parse_comic(html, page)
    debug = {"source_url": page, "body_len": len(html)}
    why = ""
    if not chapters and _GATE.search(html):
        if cfg._adult:
            try:
                chapters = parse_comic(decompress((_HIDDEN.search(html) or [""] * 2)[1]), page)[1]
            except (ValueError, IndexError) as exc:
                debug["reason"] = f"{type(exc).__name__}: {exc}"
        else:
            why = AGE
    return ParseResult(title, chapters, debug, _about(html, page), why)


def parse_comic(html: str, page: str) -> tuple[str, list[Chapter]]:
    """
    最新的在前面。話多的時候網站每 90 話切一段，段落是舊到新、段落裡是新到舊，所以段落要倒過來。
    「单话」以外的分組（番外篇、单行本）排在後面，話名前面加上組名，才不會跟第幾話混在一起。
    """
    soup = BeautifulSoup(html, "html.parser")
    head, first, rest = soup.select_one(".book-title h1"), [], []
    for box in soup.select("[id^=chapter-list-]"):
        label = box.find_previous("h4")
        group = label.get_text(strip=True) if label else ""
        main = group in ("", "单话")
        for part in reversed(box.select("ul")):
            for a in part.select("li a[href]"):
                name = a.get("title") or a.get_text(strip=True)
                (first if main else rest).append(Chapter(_clean(name if main else f"{group} {name}"), urljoin(page, a["href"])))
    return _clean(head.get_text()) if head else "", first + rest


def about(gw: HttpGateway, cfg: SiteConfig, comic_url: str) -> About:
    page = _comic_page(cfg, comic_url)
    return _about(_fetch(gw, cfg, page, tr("漫畫頁")), page)


def _about(html: str, page: str) -> About:
    return About(pick_intro(html, ("#intro-all", "#intro-cut")), pick_cover(html, page, (".hcover img",)) or "")


def comic_of(gw: HttpGateway, cfg: SiteConfig, chapter_url: str) -> str:
    """章節網址裡就有漫畫編號，不用連網。"""
    m = _PATH.search(chapter_url)
    return _comic_page(cfg, chapter_url) if m and m.group(2) and cfg.matches(chapter_url) else ""


# ---------- 搜尋 ----------
def search(gw: HttpGateway, cfg: SiteConfig, text: str) -> list[SearchHit]:
    html = _fetch(gw, cfg, f"{_home(cfg)}/s/{quote(simplified(text), safe='')}.html", tr("搜尋"))
    if not html:
        raise SiteSays(tr("網站沒有給搜尋結果"))
    return parse_search(html, text, _home(cfg))


def parse_search(html: str, text: str, home: str) -> list[SearchHit]:
    """名稱或別名裡有這幾個字的才算真的符合。"""
    soup = BeautifulSoup(html, "html.parser")
    if not soup.select_one(".book-result"):
        raise SiteSays(tr("看不懂搜尋頁，網站可能改版了"))
    hits = []
    for box in soup.select(".book-result li"):
        a = box.select_one(".book-detail dt > a[href]")
        if a is None:
            continue
        img, last = box.select_one(".bcover img[src]"), box.select_one(".status a")
        names = [a.get_text()] + [x.get_text() for x in box.select("dt small a, dd.tags a[href^='/comic/']")]
        name = last.get_text(strip=True) if last else ""
        hits.append(SearchHit(a.get("title") or a.get_text(strip=True), urljoin(home, a["href"]),
                              urljoin(home, img["src"]) if img else "", tr("最新 {title}", title=name) if name else "",
                              sure=any(fold(text) in fold(n) for n in names)))
    return hits


# ---------- 圖片網址 ----------
def resolve(gw: HttpGateway, cfg: SiteConfig, chapter_url: str) -> list[str]:
    html = _fetch(gw, cfg, chapter_url, tr("章節頁"))
    if not html:
        return ImageList()
    try:
        urls = image_urls(html)
    except (ValueError, KeyError, TypeError) as exc:
        gw.log(tr("漫畫櫃: 圖片清單讀不出來：{reason}", reason=exc))
        return ImageList()
    gw.log(tr("漫畫櫃: 共解析出 {n} 張圖片", n=len(urls)))
    return ImageList(urls, expected=len(urls))


def image_urls(html: str) -> list[str]:
    """SMH.imgData({files, path, sl:{e, m}})：資料夾＋檔名，後面帶網站給的期限和簽章。"""
    m = _PACKED.search(html)
    if not m:
        raise ValueError(tr("頁面裡沒有圖片清單"))
    js = unpack(f"{m.group(1)}'{decompress(m.group(2))}'.split('|')")
    body = re.search(r"\((\{.*\})\)", js, re.DOTALL)
    if not body:
        raise ValueError(tr("頁面裡沒有圖片清單"))
    data = json.loads(body.group(1))
    tail = f"?e={data['sl']['e']}&m={data['sl']['m']}"
    return [IMAGES + quote(data["path"] + name, safe="/()!*'~,;:@&=+$") + tail for name in data["files"]]
