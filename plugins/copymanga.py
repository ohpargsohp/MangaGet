"""
plugins/copymanga.py — 拷貝漫畫（2026copy.com，每年換網址，見 sites/copymanga.yaml 的 base_url）

漫畫頁   /comic/<代號>                       封面、簡介；章節清單由網頁另外去拿 /comicdetail/<代號>/chapters
章節頁   /comic/<代號>/chapter/<編號>        圖片清單直接放在頁面裡
搜尋     /api/kb/web/searchcl/comics         自己認得簡體、繁體和別名

章節清單和圖片清單都是 AES 加密的 JSON，鑰匙就在同一頁，瀏覽器打開時自己解開；不需要登入。
三件事要注意：
  1. 圖片的順序看清單，不要看檔名。檔名最後三位像頁碼，但是打亂的（2026-12 逐頁看圖確認過）
  2. 網站規定讀網頁要隔 10 秒，由 SiteGate 控制。章節清單跟漫畫頁是同一次瀏覽，所以用 kind="part"
  3. 變數名稱會換，所以不認名稱，只認長相：很長的十六進位是資料，16 個字的是鑰匙
"""

from __future__ import annotations

import json
import re
from urllib.parse import quote, urlsplit

from bs4 import BeautifulSoup

from core.aes import decrypt_cbc
from core.hanzi import fold
from core.http_gateway import HttpGateway, SiteSays
from core.i18n import tr
from core.parser_engine import About, Chapter, ImageList, ParseResult, SearchHit, pick_cover, pick_intro
from core.site_registry import SiteConfig

BOTH_SCRIPTS = True         # 搜尋時簡體繁體問一次就好

_PATH = re.compile(r"/comic/([\w-]+)(?:/chapter/([\w-]+))?")
_KEY = re.compile(r"=\s*['\"]([^'\"\s]{16})['\"]")


def _home(cfg: SiteConfig, url: str = "") -> str:
    """現在的網址以設定檔為準；設定檔沒寫就照原本的。"""
    parts = urlsplit(url)
    return (cfg.base_url or f"{parts.scheme}://{parts.netloc}").rstrip("/")


def _comic_page(cfg: SiteConfig, url: str) -> str:
    m = _PATH.search(url)
    return f"{_home(cfg, url)}/comic/{m.group(1)}" if m else url


def _fetch(gw: HttpGateway, cfg: SiteConfig, url: str, what: str) -> str:
    resp = gw.get(url, overrides=cfg.http, referer=_home(cfg, url) + "/", description=tr("拷貝漫畫 {what}", what=what))
    if resp.status_code != 200:
        gw.log(tr("拷貝漫畫: {what} HTTP {code} {url}", what=what, code=resp.status_code, url=url))
        return ""
    return resp.content.decode("utf-8", errors="replace")


def unlock(secret: str, html: str):
    """前 16 個字是起始值，後面是資料。鑰匙在頁面上；都打不開就丟 ValueError。"""
    for key in dict.fromkeys(_KEY.findall(html)):
        try:
            return json.loads(decrypt_cbc(bytes.fromhex(secret[16:]), key.encode(), secret[:16].encode()))
        except ValueError:          # JSON、UTF-8、填充、長度不對都是 ValueError
            continue
    raise ValueError(tr("資料解不開，網站可能改版了"))


# ---------- 漫畫頁 ----------
def list_chapters(gw: HttpGateway, cfg: SiteConfig, url: str) -> ParseResult:
    page = _comic_page(cfg, url)
    html = _fetch(gw, cfg, page, tr("漫畫頁"))
    debug = {"source_url": page, "body_len": len(html)}
    if not html:
        return ParseResult("", [], debug)
    soup = BeautifulSoup(html, "html.parser")
    head, mark = soup.select_one(".comicParticulars-title-right h6"), soup.select_one("#dnt[value]")
    title = _clean(head.get("title") or head.get_text()) if head else ""
    home, name = page.split("/comic/")
    r = gw.get(f"{home}/comicdetail/{name}/chapters", overrides=cfg.http, referer=page, kind="part",
               extra_headers={"dnts": mark["value"]} if mark else None, description=tr("拷貝漫畫 {what}", what=tr("章節清單")))
    chapters: list[Chapter] = []
    try:
        chapters = parse_chapters(unlock(r.json()["results"], html), page)
    except (ValueError, KeyError, TypeError) as exc:
        debug["reason"] = str(exc)
    return ParseResult(title, chapters, debug, _about(html, page))


def parse_chapters(data: dict, page: str) -> list[Chapter]:
    """網站是舊到新，改成最新的在前面。「默認」以外的分組（別的版本、單行本）在話名前面加上組名。"""
    out = []
    for key, group in data["groups"].items():
        prefix = "" if key == "default" else f"{group.get('name') or key} "
        out += [Chapter(_clean(prefix + c["name"]), f"{page}/chapter/{c['id']}") for c in reversed(group["chapters"])]
    return out


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|]', "_", text)).strip()


def about(gw: HttpGateway, cfg: SiteConfig, comic_url: str) -> About:
    page = _comic_page(cfg, comic_url)
    return _about(_fetch(gw, cfg, page, tr("漫畫頁")), page)


def _about(html: str, page: str) -> About:
    return About(pick_intro(html, ("p.intro",)), pick_cover(html, page, (".comicParticulars-left-img img",)) or "")


def comic_of(gw: HttpGateway, cfg: SiteConfig, chapter_url: str) -> str:
    """章節網址裡就有漫畫代號，不用連網。"""
    m = _PATH.search(chapter_url)
    return _comic_page(cfg, chapter_url) if m and m.group(2) and cfg.matches(chapter_url) else ""


# ---------- 搜尋 ----------
def search(gw: HttpGateway, cfg: SiteConfig, text: str) -> list[SearchHit]:
    home = _home(cfg)
    r = gw.get(f"{home}/api/kb/web/searchcl/comics?offset=0&platform=2&limit=12&q={quote(text)}&q_type=",
               overrides=cfg.http, referer=f"{home}/search", description=tr("拷貝漫畫 {what}", what=tr("搜尋")))
    if r.status_code != 200:
        raise SiteSays(f"HTTP {r.status_code}")
    try:
        return parse_search(r.json(), text, home)
    except (ValueError, KeyError, TypeError):
        raise SiteSays(tr("看不懂搜尋頁，網站可能改版了")) from None


def parse_search(data: dict, text: str, home: str) -> list[SearchHit]:
    """結果會混進不相干的；別名裡有這幾個字的才算真的符合。"""
    return [SearchHit(c["name"], f"{home}/comic/{c['path_word']}", c.get("cover") or "",
                      sure=fold(text) in fold(c.get("alias") or "")) for c in data["results"]["list"]]


# ---------- 圖片網址 ----------
def resolve(gw: HttpGateway, cfg: SiteConfig, chapter_url: str) -> list[str]:
    m = _PATH.search(chapter_url)
    page = _home(cfg, chapter_url) + m.group(0) if m else chapter_url
    html = _fetch(gw, cfg, page, tr("章節頁"))
    if not html:
        return ImageList()
    try:
        urls = decode_images(html)
    except (ValueError, KeyError, TypeError) as exc:
        gw.log(tr("拷貝漫畫: 圖片清單讀不出來：{reason}", reason=exc))
        return ImageList()
    gw.log(tr("拷貝漫畫: 共解析出 {n} 張圖片", n=len(urls)))
    return ImageList(urls, expected=len(urls))


def decode_images(html: str) -> list[str]:
    """照清單的順序；不要用檔名排序（見檔案開頭第 1 點）。"""
    secret = re.search(r"['\"]([^'\"\s]{16}[0-9a-f]{32,})['\"]", html)
    if not secret:
        raise ValueError(tr("頁面裡沒有圖片清單"))
    return [i["url"] for i in unlock(secret.group(1), html)]
