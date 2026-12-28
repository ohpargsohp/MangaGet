"""
page.py — 讀網頁、看懂網頁時，每個網站外掛都要做的幾件事

網頁是別人寫的，什麼都可能放。所以這裡找東西一律從頭到尾只掃一次：
用正則找「開頭…結尾」，碰到一直有開頭、沒有結尾的網頁，時間會跟長度的平方成正比，200 KB 就能卡住 20 秒以上。
"""

from __future__ import annotations

import re
from collections.abc import Iterator

from .http_gateway import HttpGateway
from .site_registry import SiteConfig

MAX_PAGES = 5000            # 網站說一話有這麼多張以上，就是網頁不對勁，不要照著準備


def home_of(cfg: SiteConfig, default: str) -> str:
    """網站首頁，後面不帶斜線。常換網址的網站以設定檔的 base_url 為準。"""
    return (cfg.base_url or default).rstrip("/")


def ask(gw: HttpGateway, cfg: SiteConfig, url: str, what: str, home: str, kind: str = "page"):
    """拿不到就回 None，原因寫進日誌。what 是給人看的（漫畫頁、章節頁…）；home 是這個網站的首頁。"""
    resp = gw.get(url, overrides=cfg.http, referer=home_of(cfg, home) + "/", description=f"{cfg.name} {what}", kind=kind)
    if resp.status_code != 200:
        gw.log(f"{cfg.name}: {what} HTTP {resp.status_code} {url}")
        return None
    return resp


def read_page(gw: HttpGateway, cfg: SiteConfig, url: str, what: str, home: str, kind: str = "page", old: str = "") -> str:
    """網頁的內容；拿不到就回空字串。old：網站還有舊頁面不是 UTF-8 的話，用哪一種編碼。"""
    resp = ask(gw, cfg, url, what, home, kind)
    if resp is None:
        return ""
    try:
        return resp.content.decode("utf-8")
    except UnicodeDecodeError:
        return resp.content.decode(old or "utf-8", errors="replace")


def clean_name(text: str) -> str:
    """漫畫名、話名：拿掉不能當資料夾名稱的字，連續的空白變成一個。"""
    return re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|]', "_", text)).strip()


def page_count(text: str | None) -> int:
    """網頁上寫的總張數；看不懂、或多得離譜，回 0。"""
    n = int(text) if text and re.fullmatch(r"[0-9]{1,6}", text) else 0
    return n if n <= MAX_PAGES else 0


def between(text: str, start: str, end: str) -> str:
    """第一個 start 到它後面第一個 end 中間的字；沒有就回空字串。start 是正則，end 是一般文字。"""
    m = re.search(start, text)
    to = text.find(end, m.end()) if m else -1
    return text[m.end():to] if to >= 0 else ""


def scripts(html: str) -> Iterator[str]:
    """每一段 <script> 的內容。"""
    at = 0
    while (at := html.find("<script", at)) >= 0:
        head = html.find(">", at)
        end = html.find("</script>", head) if head >= 0 else -1
        if end < 0:
            return
        yield html[head + 1:end]
        at = end


def array_of(js: str, name: str = "") -> str:
    """「name = [ … ]」中括號裡面的字；沒給 name 就是第一個。"""
    return between(js, (rf"\b{re.escape(name)}" if name else "") + r"\s{0,20}=\s{0,20}\[", "]")
