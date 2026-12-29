"""
engine/site_watch.py — 每週看一次各網站還能不能用（預設關著），壞了跳通知

什麼時候看：MangaGet 的視窗開著、沒有在下載。一週一次；壞掉的那幾站每天再看一次，好了就不再提。
怎麼看：跟 smoke_test.py 一樣（core/site_check.py），每站只送幾個請求，用這個網站平常的間隔和代理。
沒有網路、代理斷了、網站正在喊忙，都不算網站壞掉，晚點再看。
"""

from __future__ import annotations

import time

from PySide6.QtCore import Qt

from core import notify
from core.i18n import tr
from core.site_check import COMICS, SiteChecker

DAY, WEEK = 86400, 7 * 86400


class SiteWatch:
    """Engine 的一部分。只有視窗會定時叫 _site_week()。"""

    def _set_site_check(self, on: bool) -> None:
        self._settings["site_check"] = on
        self._save_settings()
        if on:
            self._site_week()
        elif self._site_checker is not None:
            self._site_checker.cancel.set()
        self._refresh_site_check()

    def _site_seen(self) -> dict:
        """上次看的結果：{"week": 上次全部看過的時間, "at": 上次看的時間, "bad": {網站代號: 壞在哪}}。"""
        got = self._settings.get("site_seen")
        got = got if isinstance(got, dict) else {}
        bad = got.get("bad")
        return {"week": _number(got.get("week")), "at": _number(got.get("at")), "bad": dict(bad) if isinstance(bad, dict) else {}}

    def _site_week(self) -> None:
        """到時候了沒？每半小時叫一次也沒關係。"""
        if self._closing or not self._settings.get("site_check") or self._site_checker is not None or any(t._submitted for t in self.dl.tasks):
            return
        seen, now = self._site_seen(), time.time()
        everything = not 0 <= now - seen["week"] < WEEK
        if not everything and not (seen["bad"] and not 0 <= now - seen["at"] < DAY):
            return
        jobs = [(c, gate) for c in self.registry.all_sites() if c.enabled and c.key in COMICS and (everything or c.key in seen["bad"])
                and not (gate := self.dl.gate_of(c.key)).hold_left()]
        if not jobs:
            return
        c = SiteChecker(jobs)
        c.result.connect(lambda got: self._on_sites_checked(got, everything), Qt.QueuedConnection)
        c.finished.connect(self._on_site_check_finished, Qt.QueuedConnection)
        self._site_checker = c
        self._refresh_site_check()
        c.start()

    def _on_sites_checked(self, got: dict, everything: bool) -> None:
        if self._closing or not got:                # 一站都試不出來（沒有網路）：半小時後再看
            return
        seen, now = self._site_seen(), time.time()
        bad = {k: v for k, v in (seen["bad"] | got).items() if v and k in self.registry.sites}
        new = [k for k in bad if k not in seen["bad"]]
        self._settings["site_seen"] = {"week": now if everything else seen["week"], "at": now, "bad": bad}
        self._save_settings()
        self._log(tr("檢查網站：{n} 站，不能用的：{names}", n=len(got), names=self._site_names(bad) or "0"))
        if new:
            text, args = "{names} 現在好像不能用。可能是網站改版了，或暫時擋我們。先換別的網站抓，也看看 MangaGet 有沒有新版", {"names": self._site_names(new)}
            if self._watching():
                self._tell(text, **args)
            elif not notify.show(tr("網站"), tr(text, **args), self._show_me):
                self._log(tr("沒辦法跳出通知：{text}", text=tr(text, **args)))

    def _site_names(self, keys) -> list[str]:
        return [self.registry.sites[k].name for k in keys if k in self.registry.sites]

    def _on_site_check_finished(self) -> None:
        self._site_checker.wait()                   # 理由同 _on_check_finished
        self._site_checker = None
        self._refresh_site_check()

    def _refresh_site_check(self) -> None: ...


def _number(value) -> float:
    return value if isinstance(value, (int, float)) else 0
