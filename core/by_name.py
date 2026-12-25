"""
by_name.py — 在背景一部一部問各個網站（抓說明、幫書架找網站共用）

用名稱找一定要名稱完全一樣（不分簡繁、空白、標點）才算，寧可說找不到，也不要認錯。
"""

from __future__ import annotations

import threading
from dataclasses import replace

from PySide6.QtCore import QThread

from .http_gateway import WAIT_QUIETLY, Cancelled, HttpGateway, HttpPolicy
from .i18n import tr
from .parser_engine import SearchHit, can_search, is_simplified
from .search import alikeness, ask_site

PAUSE = 1.5                 # 兩部之間休息幾秒
SITE_GIVE_UP = 3            # 同一個網站連續失敗幾次，這一輪就不再問


class SiteAsker(QThread):
    """跟下載走同一個閘門；網站連續失敗或正在喊忙，就跳過它。"""

    def __init__(self, sites: list, policy: HttpPolicy, gate_of, logger=None, pause: float | None = None):
        super().__init__()
        self.pause = PAUSE if pause is None else pause
        self.cancel = threading.Event()
        # 不用等的先問；繁體的比簡體的先問
        self.sites = sorted((c for c in sites if can_search(c)), key=lambda c: (c.page_interval or 0, is_simplified(c)))
        self.policy, self.log, self.gate_of = replace(policy, timeout=15.0, max_retry=2), logger, gate_of
        self._gws: dict[str, HttpGateway] = {}
        self._fails: dict[str, int] = {}

    def run(self) -> None:
        try:
            self.work()
        except Cancelled:
            pass
        finally:
            for gw in self._gws.values():
                gw.close()

    def work(self) -> None:
        raise NotImplementedError

    def ask(self, cfg, how):
        """how(gw) 去問。回傳（結果, 網站有沒有好好回答）；沒有好好回答時結果是 None。"""
        gate = self.gate_of(cfg.key)
        if self._fails.get(cfg.key, 0) >= SITE_GIVE_UP or gate.hold_left() > WAIT_QUIETLY:
            return None, False
        if cfg.key not in self._gws:
            self._gws[cfg.key] = HttpGateway(self.policy, logger=self.log, cancel=self.cancel, gate=gate)
        try:
            out = how(self._gws[cfg.key])
        except Cancelled:
            raise
        except Exception as exc:  # noqa: BLE001  一部問不到不影響別的
            self._fails[cfg.key] = self._fails.get(cfg.key, 0) + 1
            if self.log:
                self.log(tr("背景問 {site} 失敗（不影響下載）: {reason}", site=cfg.name, reason=exc))
            return None, False
        self._fails[cfg.key] = 0
        return out, True


def same_title(gw: HttpGateway, cfg, title: str) -> list[SearchHit]:
    """這個網站上名稱完全一樣的。"""
    return [h for h in ask_site(gw, cfg, title) if alikeness(title, h) == 0]
