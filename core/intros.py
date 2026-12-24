"""
intros.py — 漫畫說明（內容簡介）

IntroBook    記住每部漫畫的說明，存在 intros.json（只在主執行緒用）
IntroFinder  背景執行緒，書架上缺說明的一部一部去找

先問它自己的網站；沒有網站（別的工具抓的）或網站沒寫，才用名稱去各站找。
用名稱找一定要名稱完全一樣（不分簡繁）才採用，並且記下是照名稱找到的，畫面上會說明。
"""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from . import safe_json
from .hanzi import fold
from .http_gateway import WAIT_QUIETLY, Cancelled, HttpGateway, HttpPolicy
from .i18n import tr
from .parser_engine import about_comic, can_search, is_simplified
from .search import alikeness, ask_site

PAUSE = 1.5                 # 兩部之間休息幾秒
SITE_GIVE_UP = 3            # 同一個網站連續失敗幾次，這一輪就不再問
TRY_AGAIN = 30 * 86400      # 問過了但沒有說明的，多久後再問一次


class IntroBook:
    """intros.json：{書架代號: {"text": 說明, "site": 網站名稱, "by_name": 是不是照名稱找到的, "tried": 時間}}"""

    def __init__(self, path: Path, logger=None):
        self.path, self.log = Path(path), logger or (lambda m: None)
        data = safe_json.load(self.path, dict, self.log)
        self._all: dict[str, dict] = {k: v for k, v in data.items() if isinstance(v, dict)}

    def save(self) -> None:
        try:
            safe_json.save(self.path, self._all)
        except Exception as exc:  # noqa: BLE001
            self.log(tr("[警告] 寫入 {file} 失敗: {reason}", file=self.path.name, reason=exc))

    def text(self, rid: str) -> str:
        return self._all.get(rid, {}).get("text", "")

    def source(self, rid: str) -> tuple[str, bool]:
        """（哪個網站寫的, 是不是照名稱找到的）"""
        e = self._all.get(rid, {})
        return e.get("site", ""), bool(e.get("by_name"))

    def wants(self, rid: str) -> bool:
        """還沒有說明，而且該去找了嗎？"""
        e = self._all.get(rid)
        return e is None or (not e.get("text") and not e.get("never") and not 0 <= time.time() - e.get("tried", 0) < TRY_AGAIN)

    def put(self, rid: str, text: str, site: str = "", by_name: bool = False) -> bool:
        """記下結果；text 是空的表示問過了、沒有。回傳畫面要不要更新。"""
        old = self._all.get(rid, {})
        if old.get("never") or (not text and old.get("text")):
            return False
        self._all[rid] = {"text": text, "site": site, "by_name": by_name, "tried": time.time()}
        return text != old.get("text", "")

    def remove(self, rid: str) -> None:
        """使用者說這段不對：拿掉，以後也不要自己再抓。"""
        self._all[rid] = {"never": True}

    def allow(self, rid: str) -> None:
        """使用者自己按了抓說明：之前說不要的也算數了。"""
        self._all.get(rid, {}).pop("never", None)

    def copy(self, old: str, new: str) -> None:
        """換了網站，還是同一部漫畫。"""
        if old in self._all and new not in self._all:
            self._all[new] = dict(self._all[old])

    def keep_only(self, rids: set[str]) -> None:
        """打開程式時清掉已經不在書架上的。"""
        self._all = {k: v for k, v in self._all.items() if k in rids}


class IntroFinder(QThread):
    """todo 的每一項是（書架代號, 名稱, 漫畫主頁, SiteConfig 或 None）；執行中可以再用 push() 插隊。"""
    found = Signal(str, str, str, bool)         # 書架代號, 說明（空的表示都沒有）, 網站名稱, 是不是照名稱找到的

    def __init__(self, todo: list[tuple], sites: list, policy: HttpPolicy, gate_of, logger=None, pause: float | None = None):
        super().__init__()
        self.todo, self.pause = deque(todo), PAUSE if pause is None else pause
        self.cancel = threading.Event()
        # 照名稱找的時候：不用等的先問；繁體的比簡體的先問
        self.sites = sorted((c for c in sites if can_search(c)), key=lambda c: (c.page_interval or 0, is_simplified(c)))
        self.policy, self.log, self.gate_of = replace(policy, timeout=15.0, max_retry=2), logger, gate_of
        self._gws: dict[str, HttpGateway] = {}
        self._fails: dict[str, int] = {}

    def push(self, item: tuple) -> None:
        self.todo.appendleft(item)

    def run(self) -> None:
        try:
            while self.todo and not self.cancel.is_set():
                rid, title, url, cfg = self.todo.popleft()
                text, site, by_name, sure = self._look(title, url, cfg)
                if text or sure:                # 網站沒回應的不要記成「沒有說明」，下次再問
                    self.found.emit(rid, text, site, by_name)
                if self.todo and self.cancel.wait(self.pause):
                    return
        except Cancelled:
            pass
        finally:
            for gw in self._gws.values():
                gw.close()

    def _look(self, title: str, url: str, cfg) -> tuple[str, str, bool, bool]:
        sure = True
        if cfg is not None:
            text, ok = self._ask(cfg, lambda gw: about_comic(gw, cfg, url).intro)
            if text:
                return text, cfg.name, False, True
            sure = ok
        if len(fold(title)) < 2:
            return "", "", False, sure
        for c in self.sites:
            if c is cfg:
                continue
            text, ok = self._ask(c, lambda gw, c=c: self._by_name(gw, c, title))
            if text:
                return text, c.name, True, True
            sure = sure and ok
        return "", "", False, sure

    @staticmethod
    def _by_name(gw: HttpGateway, cfg, title: str) -> str:
        hit = next((h for h in ask_site(gw, cfg, title) if alikeness(title, h) == 0), None)
        return about_comic(gw, cfg, hit.url).intro if hit else ""

    def _ask(self, cfg, how) -> tuple[str, bool]:
        """回傳（說明, 網站有沒有好好回答）。"""
        gate = self.gate_of(cfg.key)
        if self._fails.get(cfg.key, 0) >= SITE_GIVE_UP or gate.hold_left() > WAIT_QUIETLY:
            return "", False
        if cfg.key not in self._gws:
            self._gws[cfg.key] = HttpGateway(self.policy, logger=self.log, cancel=self.cancel, gate=gate)
        try:
            text = how(self._gws[cfg.key])
        except Cancelled:
            raise
        except Exception as exc:  # noqa: BLE001  說明是附加的，一部抓不到不影響別的
            self._fails[cfg.key] = self._fails.get(cfg.key, 0) + 1
            if self.log:
                self.log(tr("抓說明失敗（不影響下載）: {reason}", reason=exc))
            return "", False
        self._fails[cfg.key] = 0
        return text, True
