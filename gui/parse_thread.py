"""gui/parse_thread.py — 在背景讀一部漫畫的章節清單，不卡畫面"""

from __future__ import annotations

from PySide6.QtCore import QThread, Signal

from core.http_gateway import HttpGateway
from core.i18n import tr
from core.parser_engine import parse_chapter_list


class ParseThread(QThread):
    done = Signal(object, object)   # (ParseResult, SiteConfig)
    failed = Signal(str)

    def __init__(self, gw, registry, url, gate_of):
        super().__init__()
        self.gw, self.registry, self.url, self.gate_of = gw, registry, url, gate_of

    def run(self):
        cfg = self.registry.resolve(self.url)
        if not cfg:
            self.failed.emit(tr("找不到能處理此網址的站台設定"))
            return
        gate = self.gate_of(cfg.key)                # 跟下載走同一個閘門
        gw = HttpGateway(self.gw.policy, logger=self.gw.log, cancel=self.gw.cancel, gate=gate)
        try:
            gate.refuse_if_busy()
            result = parse_chapter_list(gw, cfg, self.url)
            if not result.chapters:
                self.failed.emit(tr("未解析到章節。診斷: {debug}", debug=result.debug))
                return
            self.done.emit(result, cfg)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))
        finally:
            gw.close()
