"""
parser_engine.py — 宣告式解析引擎

把 parser 的三層解剖落實為程式：
  第 1 層 URL 路由      → SiteRegistry.resolve（純資料）
  第 2 層 章節清單解析  → 本檔的 parse_chapter_list（宣告式：rss / html selector）
  第 3 層 圖片位址解析  → 通用 <img> 抽取，或委派 plugins/ 下的命令式外掛

設計原則：能用設定檔（宣告式）解決的就不寫程式；只有第 3 層的反爬解密
（如 DM5 的 chapterfun.ashx + 混淆 JS）才落到 plugin 的 Python 程式碼。
"""

from __future__ import annotations

import importlib
import importlib.util
import inspect
import itertools
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .chapters import typos
from .http_gateway import HttpGateway, SiteSays
from .i18n import tr
from .outside import points_inside
from .site_registry import SiteConfig

# 外部 plugins 目錄（由 main.py 於啟動時設定為 exe 旁邊的 plugins/）。
# 設定後，image_plugin 優先從此目錄以檔案路徑載入，使用者新增外掛免重打包。
_plugin_dir: Path | None = None
_loaded: dict[Path, tuple] = {}         # 載入過的外掛：檔案 → ((修改時間, 大小), 模組)
_loading = threading.RLock()            # 好幾個下載執行緒會同時來要


def set_plugin_dir(path) -> None:
    global _plugin_dir
    _plugin_dir = Path(path) if path else None


def _load_plugin(name: str):
    """
    優先從外部 plugins 目錄以檔案路徑載入；失敗則退回打包內的模組匯入。
    每一話都會來要好幾次，檔案沒動過就用上次那份；使用者改了檔案，下次來要就是新的。
    """
    if _plugin_dir:
        candidate = _plugin_dir / f"{name}.py"
        with _loading:
            try:
                now = candidate.stat()
            except OSError:
                return importlib.import_module(f"plugins.{name}")
            mark = (now.st_mtime_ns, now.st_size)
            if (old := _loaded.get(candidate)) and old[0] == mark:
                return old[1]
            spec = importlib.util.spec_from_file_location(f"_ext_plugin_{name}", candidate)
            if spec and spec.loader:
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)         # 寫壞的會丟例外，不會被記住
                _loaded[candidate] = (mark, module)
                return module
    return importlib.import_module(f"plugins.{name}")


@dataclass
class Chapter:
    title: str
    url: str
    redo: bool = False    # 已經抓齊了也要換成這個網址的版本（使用者指定「換一站抓」）


@dataclass
class About:
    """漫畫主頁上的介紹。"""
    intro: str = ""       # 內容簡介
    cover: str = ""       # 封面圖網址


@dataclass
class ParseResult:
    comic_title: str
    chapters: list[Chapter]
    debug: dict           # 抓不到章節時的診斷資訊（狀態碼、body 長度等）
    about: About | None = None      # 讀章節時本來就讀了漫畫主頁的話，順便帶回來，不用再讀一次
    why: str = ""         # 網站有這部、但是不給看章節的原因，見 WHY

    def excuse(self) -> str:
        """沒有章節的時候，給使用者看的一句話。"""
        return tr(WHY[self.why][0]) if self.why else tr("讀不到章節")

    def excuse_ai(self) -> str:
        return WHY[self.why][1].format(switch=tr("自動確認年齡")) if self.why else (
            "MangaGet could not read a chapter list from this page. The site may have changed, or lists none.")


AGE = "age"
WHY = {AGE: ("網站把這部列為限制漫畫，要先確認滿 18 歲。到「網站」頁點這個網站，打開「自動確認年齡」就讀得到",
             ("This site marks the manga as restricted and shows its chapters only after the visitor confirms on the site that they are 18 or "
              "older. Nothing is broken. If the user is an adult, they can turn on \"{switch}\" for "
              "this site on the Sites page in MangaGet, then try again. AI cannot turn it on. Or look on other sites with find_other_sites."))}


class NeedsAge(SiteSays):
    """抓圖時才發現要先確認年齡。plugin 的 resolve() 丟這個，整個任務會停下來說原因，不會一話一話試。"""

    def __init__(self):
        super().__init__(tr(WHY[AGE][0]))


@dataclass
class SearchHit:
    """搜尋到的一部漫畫，由 plugin 的 search() 產生。"""
    title: str
    url: str              # 漫畫主頁，貼到網址列也能用的那種
    cover: str = ""       # 封面圖網址；沒有就留空，會畫替代封面
    info: str = ""        # 標題下方的補充，例如「104集」
    sure: bool = False    # 網站只回真的符合的（含別名）填 True；會混進不相干結果的填 False


class ImageList(list):
    """
    plugin.resolve() 的回傳值，可多帶一個 expected（網站標示這章應有幾張）。
    這樣核心才分得出「這章就是 9 張」和「有 30 張但查到第 9 張就斷了」。
    用一般 list 回傳也可以，此時視為 expected 未知、以清單長度為準。
    不必下載的頁（見 resolve 的 have）放空字串，位置要留著，頁碼才不會錯。
    """

    def __init__(self, items=(), expected: int | None = None):
        super().__init__(items)
        self.expected = expected


_ILLEGAL = re.compile(r'[\\/:*?"<>|]')


def _clean(text: str) -> str:
    return _ILLEGAL.sub("_", text).strip()


def _apply_transform(url: str, transform: dict | None) -> str:
    if not transform:
        return url
    return re.sub(transform["pattern"], transform["replace"], url)


def parse_chapter_list(gw: HttpGateway, cfg: SiteConfig, url: str) -> ParseResult:
    got = _chapter_list(gw, cfg, url)
    bad = {c.url for c in got.chapters if points_inside(c.url, url, look_up=False)}     # 清單裡夾著指向使用者區網的網址
    if bad:
        gw.log(tr("{site}: 有 {n} 話的網址指向你自己的電腦或區域網路，不要", site=cfg.name, n=len(bad)))
        got.chapters = [c for c in got.chapters if c.url not in bad]
    return got


def _chapter_list(gw: HttpGateway, cfg: SiteConfig, url: str) -> ParseResult:
    # 若 plugin 提供 list_chapters（複雜站台的章節清單自行處理），優先使用
    if cfg.image_plugin:
        plugin = _load_plugin(cfg.image_plugin)
        if hasattr(plugin, "list_chapters"):
            return plugin.list_chapters(gw, cfg, url)

    source_url = _apply_transform(url, cfg.list_url_transform)
    resp = gw.get(source_url, overrides=cfg.http, referer=url, description=tr("{site} 章節清單", site=cfg.name))
    debug = {"source_url": source_url, "status": resp.status_code, "body_len": len(resp.text)}

    if resp.status_code != 200:
        return ParseResult("", [], debug)

    if cfg.list_mode == "rss":
        return _parse_rss(cfg, resp.text, debug)
    return _parse_html_list(cfg, resp.text, url, debug)


def reading_order(chapters: list[Chapter]) -> list[Chapter]:
    """
    把網站的章節清單排成「從第 1 話開始」。網站幾乎都是新的在前，番外也已經插在對的位置，
    所以整串倒過來就好，不要自己照號碼重排；只有號碼明顯越來越大時（舊的在前）才維持原樣。
    """
    numbers = [m and float(m.group()) for m in (re.search(r"\d+(?:\.\d+)?", c.title) for c in chapters)]
    pairs = [(a, b) for a, b in itertools.pairwise(numbers) if a is not None and b is not None]
    old_first = sum(a < b for a, b in pairs) > sum(a > b for a, b in pairs)
    return list(chapters) if old_first else chapters[::-1]


def typo_urls(chapters: list[Chapter]) -> set[str]:
    """整份章節清單裡，網站把號碼打錯的那幾話（網址）。"""
    return {chapters[i].url for i in typos([c.title for c in chapters])}


def comic_of(gw: HttpGateway, cfg: SiteConfig, chapter_url: str) -> str:
    """從某一話的網址找回漫畫主頁；plugin 沒提供 comic_of()，或不是這個站的網址，回空字串。"""
    if not cfg.image_plugin:
        return ""
    plugin = _load_plugin(cfg.image_plugin)
    return plugin.comic_of(gw, cfg, chapter_url) if hasattr(plugin, "comic_of") else ""


def can_search(cfg: SiteConfig) -> bool:
    """這個站的 plugin 有沒有提供 search(gw, cfg, text)。"""
    try:
        return bool(cfg.image_plugin) and hasattr(_load_plugin(cfg.image_plugin), "search")
    except Exception:  # noqa: BLE001  plugin 壞掉不該讓別的網站也不能搜
        return False


def knows_both_scripts(cfg: SiteConfig) -> bool:
    """網站自己認得簡體和繁體（plugin 宣告 BOTH_SCRIPTS = True），問一種寫法就夠。"""
    return bool(getattr(_load_plugin(cfg.image_plugin), "BOTH_SCRIPTS", False))


def has_age_gate(cfg: SiteConfig) -> bool:
    """這個網站有的漫畫要先確認年齡，而且 plugin 會處理（宣告 AGE_GATE = True）。"""
    try:
        return bool(cfg.image_plugin) and bool(getattr(_load_plugin(cfg.image_plugin), "AGE_GATE", False))
    except Exception:  # noqa: BLE001  plugin 壞掉時，網站頁還是要打得開
        return False


def is_simplified(cfg: SiteConfig) -> bool:
    return bool(cfg.image_plugin) and bool(getattr(_load_plugin(cfg.image_plugin), "SIMPLIFIED", False))


def search_site(gw: HttpGateway, cfg: SiteConfig, text: str) -> list[SearchHit]:
    """用一種寫法問一個網站，只看第一頁。簡繁兩種寫法怎麼問、怎麼合併在 core/search.py。"""
    return _load_plugin(cfg.image_plugin).search(gw, cfg, text)


def get_chapter_downloader(cfg: SiteConfig):
    """
    若站台 plugin 提供 download_chapter（整話委派給外部下載器的通用機制），
    回傳該函式；否則回傳 None（走 MangaGet 自己的逐圖下載）。
    這是一個通用委派點，任何需要把整話交給外部後端處理的 plugin 都能用。
    """
    if cfg.image_plugin:
        plugin = _load_plugin(cfg.image_plugin)
        if hasattr(plugin, "download_chapter"):
            return plugin.download_chapter
    return None


def needs_postprocess(cfg: SiteConfig) -> bool:
    """
    站台 plugin 是否定義 postprocess（需要完整圖片 bytes 才能處理，如切片重組）。
    無後處理的站（如 DM5）可走串流下載，記憶體佔用極小。
    """
    if cfg.image_plugin:
        plugin = _load_plugin(cfg.image_plugin)
        return hasattr(plugin, "postprocess")
    return False


def postprocess_image(cfg: SiteConfig, meta: dict, raw_bytes: bytes) -> bytes:
    """
    下載後的圖片後處理 hook。若 plugin 定義 postprocess（如 JMComic 的切片重組），
    傳入該圖的 meta（含 scramble_num）與原始 bytes，回傳處理後 bytes。第 3.5 層。
    """
    if cfg.image_plugin:
        plugin = _load_plugin(cfg.image_plugin)
        if hasattr(plugin, "postprocess"):
            return plugin.postprocess(raw_bytes, meta or {})
    return raw_bytes


_DTD = ("<!ENTITY", "<!ATTLIST", "<!ELEMENT")      # RSS 用不到；Python 內附的 Expat 遇到惡意寫的會很慢


def _parse_rss(cfg: SiteConfig, xml: str, debug: dict) -> ParseResult:
    """
    以 Python 內建的 xml.etree.ElementTree 解析 RSS，不依賴 lxml。
    （lxml 在部分較新的 Python 版本上缺少預編譯 wheel、安裝易失敗，
    改用標準庫可讓工具在任何 Python 環境開箱即用。）
    """
    import xml.etree.ElementTree as ET

    item_tag = cfg.list_item or "item"
    title_tag = cfg.list_title or "title"
    link_tag = cfg.list_link or "link"

    def localname(tag: str) -> str:
        # 去掉 namespace，例如 '{http://...}title' -> 'title'
        return tag.rsplit("}", 1)[-1] if "}" in tag else tag

    text = xml if isinstance(xml, str) else xml.decode("utf-8", "replace")
    if any(word in text for word in _DTD):
        debug["xml_parse_error"] = "DTD"
        return ParseResult("", [], debug)
    try:
        root = ET.fromstring(xml.encode("utf-8") if isinstance(xml, str) else xml)     # noqa: S314  夾帶宣告的上面已經擋掉
    except ET.ParseError as exc:
        debug["xml_parse_error"] = str(exc)
        return ParseResult("", [], debug)

    # 作品標題：第一個非 item 底下的 <title>（通常在 channel 層）
    comic_title = ""
    for el in root.iter():
        if localname(el.tag) == "title" and el.text:
            comic_title = _clean(el.text)
            break

    chapters: list[Chapter] = []
    for item in root.iter():
        if localname(item.tag) != item_tag:
            continue
        title_text = None
        link_text = None
        for child in item:
            ln = localname(child.tag)
            if ln == title_tag and title_text is None:
                title_text = child.text
            elif ln == link_tag and link_text is None:
                link_text = child.text
        if not title_text or not link_text:
            continue
        chapters.append(Chapter(_clean(title_text), link_text.strip()))
    return ParseResult(comic_title, chapters, debug)


def _parse_html_list(cfg: SiteConfig, html: str, base: str, debug: dict) -> ParseResult:
    soup = BeautifulSoup(html, "html.parser")
    comic_title = ""
    if cfg.title_selector:
        el = soup.select_one(cfg.title_selector)
        if el:
            comic_title = _clean(el.get_text())
    if not comic_title and soup.title:
        comic_title = _clean(soup.title.get_text())

    scope = soup
    if cfg.list_container:
        scope = soup.select_one(cfg.list_container) or soup

    chapters: list[Chapter] = []
    seen: set[str] = set()
    selector = cfg.list_item or "a"
    for a in scope.select(selector):
        href = a.get("href", "")
        if not href:
            continue
        full = urljoin(cfg.base_url or base, href)
        if full in seen:
            continue
        seen.add(full)
        title = a.get_text(strip=True) or a.get("title", "")
        title = re.sub(r"[（(]\d+P[）)]", "", title).strip()
        if not title:
            continue
        chapters.append(Chapter(_clean(title), full))
    return ParseResult(comic_title, chapters, debug)


# 沒有 plugin 也沒設定 cover_selector 時，依序嘗試這些常見寫法
_COVER_GUESSES = ("meta[property='og:image']", "meta[name='og:image']", ".cover img", "img.cover", ".book-cover img")


_INTRO_GUESSES = (".intro", ".introduction", ".summary", "meta[property='og:description']", "meta[name='description']")


def about_comic(gw: HttpGateway, cfg: SiteConfig, comic_url: str) -> About:
    """讀一次漫畫主頁，封面和說明一起拿。plugin 可提供 about(gw, cfg, url) 自行處理；較舊的只有 cover_url()。"""
    if cfg.image_plugin:
        plugin = _load_plugin(cfg.image_plugin)
        if hasattr(plugin, "about"):
            return plugin.about(gw, cfg, comic_url)
        if hasattr(plugin, "cover_url"):
            return About(cover=plugin.cover_url(gw, cfg, comic_url) or "")
    resp = gw.get(comic_url, overrides=cfg.http, description=tr("{site} 漫畫頁", site=cfg.name))
    if resp.status_code != 200:
        return About()
    return About(pick_intro(resp.text, (cfg.intro_selector,) if cfg.intro_selector else _INTRO_GUESSES),
                 pick_cover(resp.text, comic_url, (cfg.cover_selector,) if cfg.cover_selector else _COVER_GUESSES) or "")


def pick_cover(html: str, base: str, selectors) -> str | None:
    soup = BeautifulSoup(html, "html.parser")
    for sel in selectors:
        el = soup.select_one(sel)
        src = el and (el.get("content") or el.get("data-src") or el.get("src"))
        if src:
            return urljoin(base, src.strip())
    return None


_WELCOME = re.compile(r"^(欢迎观看|歡迎觀看)[^，。：:！!？?\n]{0,60}([：:，]\s*|$)")      # 「欢迎观看漫画《某某》」：DM5 沒有說明時的客套話
_NO_INTRO = re.compile(r"(暂无|暫無|没有|沒有|無|无)?(內容|内容)?(簡介|简介|介紹|介绍|說明|说明)?[。.…]*")      # 「暫無簡介」


def pick_intro(html: str, selectors) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for sel in selectors:
        el = soup.select_one(sel)
        if el and (text := _intro_text(el)):
            return text
    return ""


def _intro_text(el) -> str:
    """
    DM5 和 Mangabz 會把長的說明折起來：「…小孩莫奇[+展开]奇。D.路飞…[-折叠]」，
    兩個按鈕不要，藏起來的那段開頭又會重複前一個字，也要拿掉。
    """
    if el.name == "meta":
        text = el.get("content", "")
    else:
        fold = el.select_one(".fold_open")
        rest = fold.find_next_sibling() if fold else None
        for a in el.select(".fold_open, .fold_close"):
            a.extract()
        if rest is not None:
            hidden = rest.get_text()
            rest.extract()
            shown = el.get_text()
            text = shown + (hidden[1:] if shown and hidden[:1] == shown[-1] else hidden)
        else:
            text = el.get_text()
    lines = [" ".join(line.split()) for line in text.splitlines()]
    text = _WELCOME.sub("", "\n".join(line for line in lines if line))
    return "" if _NO_INTRO.fullmatch(text) else text


def has_parallel_lookup(cfg: SiteConfig) -> bool:
    """這個站查圖片網址時能不能同時進行（plugin 宣告 PARALLEL_LOOKUP = True）；決定設定頁要不要顯示。"""
    try:
        return bool(cfg.image_plugin) and bool(getattr(_load_plugin(cfg.image_plugin), "PARALLEL_LOOKUP", False))
    except Exception:  # noqa: BLE001  plugin 壞掉不該影響設定頁
        return False


def needs_count_first(cfg: SiteConfig) -> bool:
    """
    核對舊資料夾前，要不要先用 count_images 問張數。
    resolve 收得下 have（已有哪幾頁）的 plugin，一次就能同時知道張數和缺頁的網址，不必先問；
    只有較舊、另外提供 count_images 的 plugin 才需要。
    """
    if not cfg.image_plugin:
        return False
    plugin = _load_plugin(cfg.image_plugin)
    return hasattr(plugin, "count_images") and not _takes_have(plugin)


def _takes_have(plugin) -> bool:
    return "have" in inspect.signature(plugin.resolve).parameters


def count_images(gw: HttpGateway, cfg: SiteConfig, chapter_url: str) -> int | None:
    """這章應有幾張圖（plugin 的 count_images）；不確定時回 None。"""
    return _load_plugin(cfg.image_plugin).count_images(gw, cfg, chapter_url)


def resolve_images(gw: HttpGateway, cfg: SiteConfig, chapter_url: str) -> list[str]:
    """回傳單一章節的所有圖片直鏈（純 URL 清單，向後相容）。第 3 層。"""
    return [u for u, _meta in resolve_images_with_meta(gw, cfg, chapter_url)]


def resolve_images_with_meta(gw: HttpGateway, cfg: SiteConfig, chapter_url: str, have=frozenset()):
    """
    回傳 [(image_url, meta_dict), ...]，第 1 項是第 1 頁。
    have 是硬碟上已有的頁碼；plugin 可以不查這些頁，該頁網址回空字串即可。
    plugin.resolve 可回傳 list[str]（DM5：無後處理）或 list[dict]（JMComic：
    含 scramble_num 等後處理所需 meta）。統一在此正規化為 (url, meta) 對，
    讓下載端一致處理、並把 meta 交給 postprocess。
    """
    if cfg.image_plugin:
        module = _load_plugin(cfg.image_plugin)
        raw = module.resolve(gw, cfg, chapter_url, **({"have": have} if have and _takes_have(module) else {}))
        out = ImageList(expected=getattr(raw, "expected", None))
        for item in raw:
            if isinstance(item, dict):
                out.append((item.get("url", ""), item))
            else:
                out.append((item, {}))
        return out

    # 通用模式：直接抓頁面裡的 <img>（僅適用無反爬的簡單站）
    resp = gw.get(chapter_url, overrides=cfg.http, referer=chapter_url,
                  description=tr("{site} 圖片頁", site=cfg.name))
    soup = BeautifulSoup(resp.text, "html.parser")
    out = ImageList()
    for img in soup.select(cfg.image_selector):
        src = img.get("src") or img.get("data-src") or ""
        if src:
            out.append((urljoin(chapter_url, src), {}))
    return out
