"""
plugins/goda.py — GoDa 漫畫（godamh.com，也叫 G站漫畫；g-mh.org 等是同一個網站的別的網址）

漫畫頁   /manga/<代號>                      封面、簡介、漫畫編號（data-mid）、最新一話的編號（#chaplistlast）
章節清單 <API>/manga/get?mid=<編號>          網頁自己也是另外去拿
章節頁   /manga/<代號>/<話>                  圖片清單由網頁另外去拿 <API>/chapter/getinfo
搜尋     /s/<字>                             簡體、繁體都認得

四件事要注意：
  1. 章節清單的快取最久放 30 天，直接問會漏掉新的話。所以把漫畫頁上最新一話的編號帶在網址後面：
     沒有新話時照樣用快取，有新話才會重拿
  2. 圖片放在哪一台，看清單裡的 line，每一話不一定一樣
  3. 圖片清單是打亂過的文字，decode() 還原網站 chapter-decoder.js 做的事。步驟和對照表改寫自
     keiyoushi/extensions-source 的 zh/baozimhorg（Dto.kt，Apache License 2.0）：https://github.com/keiyoushi/extensions-source
  4. 章節網址後面的 #<漫畫編號>/<話的編號> 是我們自己加的，抓圖時就不用再讀一次章節頁
不需要登入。2026-12 在實站驗證。
"""

from __future__ import annotations

import base64
import json
import re
from html import unescape
from urllib.parse import quote, urljoin

from bs4 import BeautifulSoup

from core.hanzi import fold
from core.http_gateway import HttpGateway, SiteSays
from core.i18n import tr
from core.parser_engine import About, Chapter, ImageList, ParseResult, SearchHit, pick_cover, pick_intro
from core.site_registry import SiteConfig

SIMPLIFIED = True
BOTH_SCRIPTS = True         # 搜尋時簡體繁體問一次就好

HOME = "https://godamh.com"
API = "https://v2.apikk.top/api/v2"
IMAGES = {"2": "https://c-nd2-1.6wm.top"}
IMAGES_REST = "https://c-nd3-1.6wm.top"
_PATH = re.compile(r"/manga/([\w-]+)(?:/([\w-]+))?/?(?:\?[^#]*)?(?:#(\d+)/(\d+))?$")
_SHUFFLED = "_-9876543210abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
_NORMAL = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


def _home(cfg: SiteConfig) -> str:
    return (cfg.base_url or HOME).rstrip("/")


def _comic_page(cfg: SiteConfig, url: str) -> str:
    m = _PATH.search(url)
    return f"{_home(cfg)}/manga/{m.group(1)}" if m else url


def _get(gw: HttpGateway, cfg: SiteConfig, url: str, what: str, kind: str = "page"):
    """拿不到就回 None，原因寫進日誌。"""
    resp = gw.get(url, overrides=cfg.http, referer=_home(cfg) + "/", description=f"GoDa {what}", kind=kind)
    if resp.status_code != 200:
        gw.log(f"GoDa: {what} HTTP {resp.status_code} {url}")
        return None
    return resp


def _fetch(gw: HttpGateway, cfg: SiteConfig, url: str, what: str) -> str:
    resp = _get(gw, cfg, url, what)
    return resp.content.decode("utf-8", errors="replace") if resp is not None else ""


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|]', "_", unescape(text))).strip()


# ---------- 漫畫頁 ----------
def list_chapters(gw: HttpGateway, cfg: SiteConfig, url: str) -> ParseResult:
    page = _comic_page(cfg, url)
    html = _fetch(gw, cfg, page, tr("漫畫頁"))
    soup = BeautifulSoup(html, "html.parser")
    head, box, last = soup.select_one("main h1") or soup.select_one("h1"), soup.select_one("[data-mid]"), soup.select_one("#chaplistlast[data-cid]")
    title = _clean("".join(head.find_all(string=True, recursive=False))) if head else ""        # 旁邊的「連載中」不要
    debug = {"source_url": page, "body_len": len(html)}
    chapters: list[Chapter] = []
    if box is not None:
        ask = f"{API}/manga/get?mid={quote(box['data-mid'])}&mode=all" + (f"&last={quote(last['data-cid'])}" if last else "")
        try:
            if (resp := _get(gw, cfg, ask, tr("章節清單"), "part")) is not None:
                chapters = parse_chapters(resp.json()["data"], page)
        except (ValueError, KeyError, TypeError) as exc:
            debug["reason"] = f"{type(exc).__name__}: {exc}"
    return ParseResult(title, chapters, debug, _about(html, page))


def parse_chapters(data: dict, page: str) -> list[Chapter]:
    """網站是舊到新，改成最新的在前面。"""
    return [Chapter(_clean(c["attributes"]["title"]), f"{page}/{c['attributes']['slug']}#{data['id']}/{c['id']}")
            for c in reversed(data["chapters"])]


def about(gw: HttpGateway, cfg: SiteConfig, comic_url: str) -> About:
    page = _comic_page(cfg, comic_url)
    return _about(_fetch(gw, cfg, page, tr("漫畫頁")), page)


def _about(html: str, page: str) -> About:
    intro = re.sub(r"^[^，。]{1,80}漫画\s*，\s*", "", pick_intro(html, ("main p.line-clamp-4", "p.line-clamp-4")))      # 開頭固定是「某某漫画 ，」
    return About(intro, pick_cover(html, page, ("main img.object-cover", "img.object-cover")) or "")


def comic_of(gw: HttpGateway, cfg: SiteConfig, chapter_url: str) -> str:
    """章節網址裡就有漫畫代號，不用連網。"""
    m = _PATH.search(chapter_url)
    return _comic_page(cfg, chapter_url) if m and m.group(2) and cfg.matches(chapter_url) else ""


# ---------- 搜尋 ----------
def search(gw: HttpGateway, cfg: SiteConfig, text: str) -> list[SearchHit]:
    html = _fetch(gw, cfg, f"{_home(cfg)}/s/{quote(text, safe='')}?page=1", tr("搜尋"))
    if not html:
        raise SiteSays(tr("網站沒有給搜尋結果"))
    return parse_search(html, text, _home(cfg))


def parse_search(html: str, text: str, home: str) -> list[SearchHit]:
    """結果會混進不相干的；名稱裡有這幾個字的才算真的符合。"""
    soup = BeautifulSoup(html, "html.parser")
    if not soup.select_one(".cardlist"):
        raise SiteSays(tr("看不懂搜尋頁，網站可能改版了"))
    if re.search(r"總數[：:]\s*0(?!\d)", soup.get_text()):          # 沒有結果時，下面放的是推薦的漫畫
        return []
    hits = []
    for a in soup.select(".cardlist a[href^='/manga/']"):
        name, img = a.select_one("h3"), a.select_one("img[src]")
        if name is None:
            continue
        title = unescape(name.get_text(" ", strip=True))
        hits.append(SearchHit(title, urljoin(home, a["href"]), urljoin(home, img["src"]) if img else "", sure=fold(text) in fold(title)))
    return hits


# ---------- 圖片網址 ----------
def resolve(gw: HttpGateway, cfg: SiteConfig, chapter_url: str) -> list[str]:
    m = _PATH.search(chapter_url)
    mid, cid = m.group(3, 4) if m else (None, None)
    if not cid:                                     # 自己貼的章節網址，後面沒有編號
        html = _fetch(gw, cfg, chapter_url, tr("章節頁"))
        box = BeautifulSoup(html, "html.parser").select_one("#chapterContent[data-ms][data-cs]")
        if box is None:
            return ImageList()
        mid, cid = box["data-ms"], box["data-cs"]
    if (resp := _get(gw, cfg, f"{API}/chapter/getinfo?m={quote(mid)}&c={quote(cid)}", tr("章節頁"), "page" if m and m.group(4) else "part")) is None:
        return ImageList()
    try:
        urls = image_urls(resp.json()["data"]["info"]["images"])
    except (ValueError, KeyError, TypeError) as exc:
        gw.log(tr("GoDa: 圖片清單讀不出來：{reason}", reason=exc))
        return ImageList()
    gw.log(tr("GoDa: 共解析出 {n} 張圖片", n=len(urls)))
    return ImageList(urls, expected=len(urls))


def image_urls(images: dict) -> list[str]:
    host = IMAGES.get(str(images.get("line")), IMAGES_REST)
    return [host + i["url"] for i in sorted(decode(images["images"]), key=lambda i: i["order"])]


def decode(text: str) -> list:
    """「J7r」一「kD」二「W4s」三「nQ」：順序是三一二，每 7 個字的第偶數段前後顛倒，再換回一般的 Base64。"""
    size = len(text) - 10                           # 四個記號一共 10 個字
    third = size // 3
    first = (size - third) // 2
    second = size - third - first
    a, b = 3 + first, 5 + first + second
    if size < 1 or (text[:3], text[a:a + 2], text[b:b + 3], text[-2:]) != ("J7r", "kD", "W4s", "nQ"):
        raise ValueError(tr("資料解不開，網站可能改版了"))
    mixed = text[b + 3:-2] + text[3:a] + text[a + 2:b]
    plain = "".join(mixed[i:i + 7][::-1] if i // 7 % 2 else mixed[i:i + 7] for i in range(0, size, 7))
    plain = plain.translate(str.maketrans(_SHUFFLED, _NORMAL))
    return json.loads(base64.urlsafe_b64decode(plain + "=" * (-size % 4)))
