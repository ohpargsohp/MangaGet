"""
engine/verify_work.py — 核對「待核對」的話：開始、停止、收結果、補缺的頁。怎麼核對在 core/verify.py，一個網站一條執行緒
"""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, QTimer

from core import chapter_store
from core.i18n import tr
from core.parser_engine import Chapter
from core.shelf import record_id
from core.verify import Finding, Todo, Verifier, VerifyBook

RECOUNT = 3000              # 核對時每隔幾毫秒重數一次書架，太勤硬碟會一直讀


class VerifyWork:
    """引擎的一部分，只是分檔寫。"""

    def _verify_refresh(self) -> None:
        """進度有變。視窗會蓋掉。"""

    def _setup_verify(self) -> None:
        self.verify_book = VerifyBook(self.base_dir / "cache" / "verify.json")
        self._verifiers: list[Verifier] = []
        self._verify_total, self._verify_found = 0, []
        self._verify_stopped = False                # 使用者叫停的
        self._verify_dirty: set = set()             # 話數要重數的資料夾
        self._verify_timer = QTimer(self, singleShot=True, interval=RECOUNT)
        self._verify_timer.timeout.connect(self._verify_recount)

    @property
    def _verifying(self) -> bool:
        return any(not v.isFinished() for v in self._verifiers)

    def _verify(self, recs: list[dict]) -> int:
        """在背景核對這幾部。回傳真的會核對的有幾部；正在下載的、不知道是哪個網站的先跳過。"""
        if self._verifying:
            return 0
        sites, seen = {}, set()
        for r in recs:
            cfg, folder = self.registry.resolve(r["url"]) if r.get("url") else None, self._folder_of(r)
            if cfg is None or folder in seen or self._busy_titles([r]):
                continue
            seen.add(folder)
            sites.setdefault(cfg.key, (cfg, []))[1].append(Todo(record_id(r), r["title"], r["url"], folder))
        self._verify_total, self._verify_found, self._verify_stopped = 0, [], False
        self._verifiers = [Verifier(cfg, todo, self.verify_book, self.gw.policy, self.dl.gate_of, self._log) for cfg, todo in sites.values()]
        for v in self._verifiers:
            v.planned.connect(self._verify_planned, Qt.QueuedConnection)
            v.found.connect(self._verify_got, Qt.QueuedConnection)
            v.finished.connect(self._verify_done, Qt.QueuedConnection)
            v.start()
        if seen:
            self._log(tr("開始核對 {n} 部的頁數", n=len(seen)))
        self._verify_refresh()
        return len(seen)

    def _verify_stop(self) -> None:
        self._verify_stopped = True
        for v in self._verifiers:
            v.cancel.set()
        self._verify_refresh()

    def _verify_shutdown(self) -> None:
        for v in self._verifiers:
            v.cancel.set()
        for v in self._verifiers:
            v.wait(300)
        self.verify_book.save()

    def _verify_planned(self, n: int) -> None:
        self._verify_total += n
        self._verify_refresh()

    def _verify_got(self, f: Finding) -> None:
        self._verify_found.append(f)
        if f.verdict == "ok":
            self._verify_dirty.add(f.folder.parent)
            if not self._verify_timer.isActive():
                self._verify_timer.start()
        self._verify_refresh()

    def _verify_recount(self) -> None:
        dirty, self._verify_dirty = self._verify_dirty, set()
        self.saved.count(dirty)

    def _verify_done(self) -> None:
        if self._verifying:
            return
        for v in self._verifiers:
            v.wait()                # finished 發出時執行緒還在收尾，這時丟掉物件 Qt 會直接 abort
        self._verifiers = []
        self.verify_book.save()
        n = {k: len(self._verify_with(k)) for k in ("ok", "short", "more", "lost")}
        self._log(tr("核對完了：{ok} 話齊全，{short} 話可能缺頁，{more} 話比網站多頁，{lost} 話網站上找不到", **n))
        if same := len(self._verify_with("same")):
            self._log(tr("{n} 話有很多頁是同一張圖，沒有標成齊全", n=same))
        self._verify_recount()
        self._mark_downloaded()
        self._verify_refresh()

    def _verify_with(self, verdict: str) -> list[Finding]:
        return [f for f in self._verify_found if f.verdict == verdict]

    def _verify_fix(self, found: list[Finding]) -> list:
        """補缺的頁；很多頁是同一張圖的整話重抓。用原本的資料夾名稱，才會補在同一個資料夾裡。回傳加入的任務。"""
        by_comic: dict[str, list[Finding]] = {}
        for f in found:
            if f.chapter is not None and f.folder.is_dir():
                by_comic.setdefault(f.rid, []).append(f)
        tasks = []
        with self.dl.batch():
            for rid, some in by_comic.items():
                rec = self.shelf.get(rid)
                cfg = self.registry.resolve(some[0].chapter.url) or (self.registry.resolve(rec["url"]) if rec and rec.get("url") else None)
                if rec is None or cfg is None:
                    continue
                for f in some:
                    chapter_store.begin(f.folder, f.chapter.url)    # 不知道來源的，就當成這個網站的，只補缺的頁
                chapters = [Chapter(f.folder.name, f.chapter.url) for f in some]
                tasks.append(self._enqueue(cfg, rec | {"time": time.strftime("%Y-%m-%d %H:%M:%S")}, chapters, some[0].folder.parent))
        used = {id(f) for some in by_comic.values() for f in some}
        self._verify_found = [f for f in self._verify_found if id(f) not in used]
        self._verify_refresh()
        self._refresh_lists()
        return tasks
