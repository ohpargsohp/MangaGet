"""
site_registry.py — 站台註冊表

實現「站台設定外部化」：sites/ 目錄一站一檔（*.yaml），
新增站台 = 加檔案；停用 = enabled: false；刪除 = 刪檔。
啟動時掃描目錄載入所有設定，URL 路由改為對設定檔的 url_patterns 做正則比對，
取代舊架構那個身分不明的 Site enum。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from .i18n import tr


# 網址裡主機的那一段。不是正常寫法的（帳號@、反斜線、奇怪的字）一律不認
_HOST = re.compile(r"(?:https?://)?([\w.-]+|\[[0-9a-fA-F:.]+\])(?::\d+)?(?=[/?#]|$)", re.IGNORECASE)


@dataclass
class SiteConfig:
    key: str                              # 檔名（不含副檔名），站台唯一識別
    name: str                             # 顯示名稱
    enabled: bool = True
    url_patterns: list[str] = field(default_factory=list)  # 匹配此站的網址正則
    http: dict = field(default_factory=dict)               # 站台級 HTTP 政策覆寫
    page_interval: float | None = None    # 網站規定讀網頁至少要隔幾秒（robots.txt 的 Crawl-delay）
    speed: dict = field(default_factory=dict)       # 這個網站的預設速度，例如 {images: 2}；使用者在設定裡改過的優先

    # --- 第 2 層：章節清單解析（宣告式） ---
    list_mode: str = "html"               # "rss" | "html"
    list_url_transform: dict | None = None  # {pattern, replace} 主頁URL→清單來源URL
    list_container: str | None = None      # HTML 模式：章節清單容器 CSS selector
    list_item: str | None = None           # 章節連結項的 selector（html）或標籤名（rss）
    list_title: str | None = None          # 標題 selector/tag
    list_link: str | None = None           # 連結 selector/tag
    title_selector: str | None = None      # 作品標題 selector（html）
    base_url: str = ""                     # 相對連結補全用
    cover_selector: str | None = None      # 封面圖 selector（選用；沒填會自動猜）
    intro_selector: str | None = None      # 內容簡介 selector（選用；沒填會自動猜）

    # --- 第 3 層：圖片解析（命令式，指向 plugin） ---
    image_plugin: str | None = None        # plugins/ 下的模組名，None 表示用通用 <img> 抽取
    image_selector: str = "img"            # 通用模式的圖片 selector

    _adult: bool = False                   # 使用者開了「自動確認年齡」。不寫在設定檔裡，見 SiteRegistry.set_adult
    _compiled: list[re.Pattern] = field(default_factory=list, repr=False)

    def matches(self, url: str) -> bool:
        """
        這個網址是不是這個站的。規則要從主機開始對，而且從完整的一節開始：不然 http://192.168.1.1/?dm5.com/rss-
        和 evildm5.com 都會被當成 DM5，AI 被騙的時候，就能叫 MangaGet 連去使用者的路由器、或把字送到別人的網站。
        只寫路徑的規則（/comic/）也可以，但要從路徑的最前面開始。
        """
        if (host := _HOST.match(url)) is None:
            return False
        start, end = host.start(1), host.end()
        return any(m.start() <= start or m.start() == end or (m.start() < host.end(1) and url[m.start() - 1] == ".")
                   for p in self._compiled for m in p.finditer(url))

    @classmethod
    def from_dict(cls, key: str, data: dict) -> "SiteConfig":
        known = {f for f in cls.__dataclass_fields__ if not f.startswith("_")}
        filtered = {k: v for k, v in data.items() if k in known}
        cfg = cls(key=key, **filtered)
        cfg._compiled = [re.compile(p) for p in cfg.url_patterns]
        return cfg


def short_name(cfg) -> str:
    """書名下面的位置很小：「動漫屋 DM5」只寫 DM5。"""
    return (cfg.name.split() or [cfg.key])[-1]


def site_domain(cfg: SiteConfig) -> str:
    """網域，給人看的。設定檔有寫 base_url 就用它；沒有就從網址規則看，例如 (8comic|comicabc)\\.com/… → 8comic.com。"""
    if host := urlsplit(cfg.base_url or "").netloc:
        return host.removeprefix("www.")
    first = (cfg.url_patterns or [""])[0]
    m = re.search(r"([\w-]+)(?:\|[\w|-]+)?\)?((?:\.[A-Za-z]{2,})+)", first.replace("\\.", "."))
    return m.group(1) + m.group(2) if m else first


DEFAULT_ORDER = ["dm5", "8comic", "mangabz", "copymanga", "manhuagui", "manhua1234", "goda"]      # 還沒自己排過時，先用哪個網站


class SiteRegistry:
    def __init__(self, sites_dir: Path, logger=None):
        self.order: list[str] = list(DEFAULT_ORDER)     # 站台代號，前面的先用；沒列到的排最後
        self.sites_dir = Path(sites_dir)
        self.log = logger or (lambda m: None)
        self.sites: dict[str, SiteConfig] = {}
        self.adult: set[str] = set()                    # 哪些網站開了「自動確認年齡」

    def load(self) -> None:
        self.sites.clear()
        if not self.sites_dir.exists():
            self.sites_dir.mkdir(parents=True, exist_ok=True)
        for path in sorted(self.sites_dir.glob("*.yaml")):
            if path.stem.startswith("_"):   # _example.yaml 之類的模板不載入
                continue
            try:
                data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
                cfg = SiteConfig.from_dict(path.stem, data)
                cfg._adult = cfg.key in self.adult
                self.sites[cfg.key] = cfg
                self.log(tr("載入站台設定: {key} ({name}) enabled={enabled}",
                            key=cfg.key, name=cfg.name, enabled=cfg.enabled))
            except Exception as exc:  # noqa: BLE001
                self.log(tr("[警告] 站台設定 {file} 載入失敗: {reason}", file=path.name, reason=exc))

    def set_adult(self, keys) -> None:
        self.adult = set(keys)
        for cfg in self.sites.values():
            cfg._adult = cfg.key in self.adult

    def resolve(self, url: str) -> SiteConfig | None:
        """URL → 站台設定。回傳第一個 enabled 且 pattern 命中的站台。"""
        for cfg in self.sites.values():
            if cfg.enabled and cfg.matches(url):
                return cfg
        return None

    def all_sites(self) -> list[SiteConfig]:
        """照使用者排的順序；之後才多出來的網站接在後面，照預設的先後。"""
        rank = {k: i for i, k in enumerate(dict.fromkeys([*self.order, *DEFAULT_ORDER]))}
        return sorted(self.sites.values(), key=lambda c: rank.get(c.key, len(rank)))

    def move(self, key: str, delta: int) -> None:
        """跟前一個或後一個對調。"""
        keys = [c.key for c in self.all_sites()]
        i = keys.index(key)
        j = max(0, min(len(keys) - 1, i + delta))
        keys[i], keys[j] = keys[j], keys[i]
        self.order = keys

    def save(self, cfg: SiteConfig) -> None:
        """把一個站台設定寫回檔案（供 GUI 的新增/編輯使用）。「自動確認年齡」不在檔案裡，照使用者設的補回去。"""
        cfg._adult = cfg.key in self.adult
        exclude = {"key", "_compiled", "_adult"}
        data = {
            k: v for k, v in cfg.__dict__.items()
            if k not in exclude and v not in (None, [], {}, "")
        }
        path = self.sites_dir / f"{cfg.key}.yaml"
        path.write_text(
            yaml.safe_dump(data, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        self.log(tr("已寫出站台設定: {path}", path=path))

    def set_enabled(self, key: str, on: bool) -> None:
        """開關一個站台。只改 enabled 那一行，使用者在檔案裡寫的註解要留著。"""
        path = self.sites_dir / f"{key}.yaml"
        text = path.read_text(encoding="utf-8")
        line = f"enabled: {'true' if on else 'false'}"
        text, n = re.subn(r"(?m)^enabled:.*$", line, text, count=1)
        path.write_text(text if n else f"{text.rstrip()}\n{line}\n", encoding="utf-8")
        self.sites[key].enabled = on

    def text(self, key: str) -> str:
        """設定檔原本的內容，復原時用。"""
        return (self.sites_dir / f"{key}.yaml").read_text(encoding="utf-8")

    def put_back(self, key: str, text: str | None) -> None:
        """把設定檔改回這份內容；None 是本來沒有這個站台。"""
        path = self.sites_dir / f"{key}.yaml"
        if text is None:
            path.unlink(missing_ok=True)
            self.sites.pop(key, None)
            return
        path.write_text(text, encoding="utf-8")
        self.sites[key] = cfg = SiteConfig.from_dict(key, yaml.safe_load(text) or {})
        cfg._adult = key in self.adult

    def delete(self, key: str) -> None:
        path = self.sites_dir / f"{key}.yaml"
        if path.exists():
            path.unlink()
        self.sites.pop(key, None)
        self.log(tr("已刪除站台設定: {key}", key=key))
