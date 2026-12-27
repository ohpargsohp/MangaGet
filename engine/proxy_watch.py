"""
engine/proxy_watch.py — 每天自動測一次代理，照結果調整每個網站的順序（預設關著）

什麼時候測：MangaGet 開著、有網站用清單裡的代理、沒有在下載。一天一次，新加入的先測一次。
什麼時候調：那一站沒在下載、今天還沒動過、最近一天沒有喊忙或擋我們。怎麼比看 core/proxy_diary.py。
調出來的另外存（ProxyBook.tuned），使用者自己排的不改掉：關掉就回到他排的樣子。
不連沒設代理的那條路：使用者設代理是有理由的，不能趁他不注意用他自己的位址去連漫畫網站。
"""

from __future__ import annotations

import time

from core.i18n import tr
from core.proxy_diary import STEADY


class ProxyWatch:
    """視窗才會定時叫 _proxy_day()；無頭版只幫忙記網站什麼時候喊過忙。"""

    def _proxy_auto(self) -> bool:
        return bool(self._settings.get("proxy_auto"))

    def _set_proxy_auto(self, on: bool) -> None:
        self._settings["proxy_auto"] = on
        self.proxies.tune({})
        self._save_proxies()
        if on:
            self._proxy_day()

    def _note_refused(self) -> None:
        """把各站喊忙的時間抄進紀錄：關掉再打開也要記得。"""
        new = {k: g.refused for k, g in list(self.dl._gates.items()) if g.refused > self.diary.refused.get(k, 0.0)}
        if new:
            self.diary.refused.update(new)
            self.diary.save()

    def _proxy_sites(self) -> list[str]:
        """開著、而且用清單裡的代理的網站。"""
        return [c.key for c in self.registry.all_sites() if c.enabled and self.proxies.using(c.key)]

    def _proxy_day(self) -> None:
        """看看今天要不要測、要不要調。每半小時叫一次也沒關係。"""
        if self._closing or not self._proxy_auto() or self._testing_proxies():
            return
        self._note_refused()
        ids, sites = self.diary.due([p.id for p in self.proxies.list]), self._proxy_sites()
        if ids and not any(t._submitted for t in self.dl.tasks):       # 正在下載時量出來的不準
            where = [s for s in self._site_addresses() if s[0] in sites and self.diary.calm(s[0])]
            if where:
                self._test_proxies(ids, where)          # 測完會再叫 _tune_proxies()
                return
        self._tune_proxies()

    def _testing_proxies(self) -> bool: ...
    def _test_proxies(self, ids: list[str], sites: list[tuple[str, str, int]]) -> None: ...

    def _tune_proxies(self) -> None:
        if self._closing or not self._proxy_auto():
            return
        self._note_refused()
        busy = {t.cfg.key for t in self.dl.tasks if t._submitted}
        tuned, said = dict(self.proxies.tuned), []
        for key in self._proxy_sites():
            line = self.proxies.using(key)
            if key in busy or not self.diary.settled(key, own=bool(self.proxies.line(key))):
                continue
            new, why = self.diary.order(key, line)
            if new == line:
                continue
            tuned[key] = new
            if why:
                self.diary.move(key, new[0], why)
                said.append(tr("{site} 的代理順序自動調整了，先用「{name}」：{why}", site=self._proxy_place(key),
                               name=self.proxies.get(new[0]).name, why=tr("比較穩" if why == STEADY else "比較快")))
            else:
                self.diary.touched[key] = time.time()
        if tuned != self.proxies.tuned:
            self.proxies.tune(tuned)
            self._save_proxies()
            self.diary.save()
            for text in said:
                self._log(text)
            self._refresh_sites()
