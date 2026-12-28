"""gui/parse_thread.py — 在背景讀一部漫畫的章節清單，不卡畫面"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QThread, Signal

from core.chapters import match
from core.http_gateway import HttpGateway
from core.i18n import tr
from core.parser_engine import parse_chapter_list
from core.sources import Offer, choose


class ParseThread(QThread):
    """
    others 是其他網站上同名的這一部：一起讀，挑一個用（先看有沒有最新話，再照網站順序）。
    結束後 url 是真的用了哪個；why 是給人看的原因（中文原文, 參數），只有一個網站時是 None。
    """
    done = Signal(object, object)   # (ParseResult, SiteConfig)
    failed = Signal(str)

    def __init__(self, gw, registry, url, gate_of, others=()):
        super().__init__()
        self.gw, self.registry, self.url, self.gate_of = gw, registry, url, gate_of
        self.why: tuple[str, dict] | None = None
        todo = [(u, c) for u in dict.fromkeys([url, *others]) if (c := registry.resolve(u))]
        order = [c.key for c in registry.all_sites()]
        self.todo = sorted(todo, key=lambda t: order.index(t[1].key))

    def run(self):
        if not self.todo:
            self.failed.emit(tr("找不到能處理此網址的站台設定"))
            return
        with ThreadPoolExecutor(len(self.todo)) as pool:
            got = list(pool.map(lambda t: self._read(*t), self.todo))
        main = next(i for i, (url, _c) in enumerate(self.todo) if url == self.url) if self.url in [t[0] for t in self.todo] else 0
        good = [(url, cfg, r) for (url, cfg), r in zip(self.todo, got, strict=False) if not isinstance(r, str)]
        if not good:
            self.failed.emit(got[main])
            return
        # 名稱一樣、話卻大多對不起來的，是另一部作品，不拿來比
        ref = [c.title for c in next((r for u, _c, r in good if u == self.url), good[0][2]).chapters]
        good = [g for g in good if g[0] == self.url or 2 * len(match([c.title for c in g[2].chapters], ref)) >= min(len(g[2].chapters), len(ref))] or good[:1]
        best, passed = choose([Offer(cfg, url, r.chapters) for url, cfg, r in good])
        url, cfg, result = next(g for g in good if g[0] == best.url)
        if passed is not None:
            self.why = "{site} 只到第 {n} 話", {"site": passed.cfg.name, "n": passed.latest}
        elif len(good) > 1:
            self.why = "{n} 個網站都有，照你排的順序用這個", {"n": len(good)}
        self.url = url
        self.done.emit(result, cfg)

    def _read(self, url: str, cfg):
        """回傳 ParseResult；讀不到就回原因。"""
        gate = self.gate_of(cfg.key)                # 跟下載走同一個閘門
        gw = HttpGateway(self.gw.policy, logger=self.gw.log, cancel=self.gw.cancel, gate=gate)
        try:
            gate.refuse_if_busy()
            result = parse_chapter_list(gw, cfg, url)
            if result.why:
                return result.excuse()
            return result if result.chapters else tr("未解析到章節。診斷: {debug}", debug=result.debug)
        except Exception as exc:  # noqa: BLE001
            return str(exc)
        finally:
            gw.close()
