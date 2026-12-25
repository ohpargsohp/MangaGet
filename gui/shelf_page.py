"""
gui/shelf_page.py — 書架：篩選、排序、管理（加入、移除、刪檔案、換網站）

移除和刪檔案是兩件事，按鈕、說明、結果都分開：
  從書架移除   只拿掉紀錄，檔案不動。不問，但可以復原
  刪除檔案     丟資源回收筒，一定先問。丟不進去就不刪，不會永久刪除
"""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, Qt, QThread, QThreadPool, QTimer, Signal
from PySide6.QtWidgets import QCheckBox, QFileDialog, QFrame, QHBoxLayout, QMessageBox, QVBoxLayout, QWidget

from core import chapter_store
from core.download_manager import DownloadTask, TaskState
from core.hanzi import fold
from core.http_gateway import HttpGateway
from core.i18n import tr
from core.intros import IntroBook, IntroFinder
from core.parser_engine import Chapter, comic_of
from core.shelf import record_id
from core.trash import to_trash, why_not
from gui.check_list import PickDialog
from gui.intro import IntroDialog, tip
from gui.rescan_dialog import RescanDialog
from gui.source_dialog import SourceDialog
from gui.widgets import EDGE, ElidedLabel, button, choices, label, put

LOOKUP_PAUSE = 1.5          # 從硬碟加入後找網址：兩部之間隔幾秒
INTRO_DELAY = 4000          # 書架有變動後隔幾毫秒才去找說明；畫面先出來，也讓連續的變動一次處理


class _FindComics(QThread):
    """從已經抓過的某一話，找回是哪部漫畫。一部一部來，跟下載走同一個閘門。"""
    found = Signal(str, str)        # 書架代號, 漫畫主頁

    def __init__(self, todo: list[tuple[str, str]], sites: list, win):
        super().__init__()
        self.todo, self.sites = todo, sites
        self.policy, self.log, self.cancel, self.gate_of = win.gw.policy, win._log, win.gw.cancel, win.dl.gate_of

    def run(self) -> None:
        gws = {c.key: HttpGateway(self.policy, logger=self.log, cancel=self.cancel, gate=self.gate_of(c.key)) for c in self.sites}
        try:
            for rid, chapter in self.todo:
                asked = time.monotonic()
                for cfg in self.sites:
                    try:
                        url = comic_of(gws[cfg.key], cfg, chapter)
                    except Exception as exc:  # noqa: BLE001  找不到就留給使用者自己配對
                        self.log(tr("找不到這一話是哪部漫畫: {reason}", reason=exc))
                        url = ""
                    if url:
                        self.found.emit(rid, url)
                        break
                if self.cancel.is_set():
                    return
                if time.monotonic() - asked > 0.05 and self.cancel.wait(LOOKUP_PAUSE):      # 有連網才要休息
                    return
        finally:
            for gw in gws.values():
                gw.close()


class _ScanBridge(QObject):
    done = Signal(object)


class _Scan(QRunnable):
    """看一個資料夾底下有哪些漫畫：[(路徑, 確認抓齊幾話, 其他幾話)]。"""

    def __init__(self, bridge: _ScanBridge, root: Path):
        super().__init__()
        self.bridge, self.root = bridge, root

    def run(self) -> None:
        found = []
        try:
            for d in sorted(self.root.iterdir(), key=lambda p: p.name):
                if d.is_dir() and not any((d / n).exists() for n in ("MangaGet.exe", "MangaKit.exe")):
                    done, other = chapter_store.count_saved(d)
                    if done or other:
                        found.append((d, done, other))
        except OSError:
            pass
        try:
            self.bridge.done.emit(found)
        except RuntimeError:
            pass


class AddFolders(PickDialog):
    """從硬碟加入：列出還不在書架上的資料夾，勾選要加的。"""

    def __init__(self, win, root: Path):
        super().__init__(win, "從硬碟加入", "這些資料夾還不在書架上。加入只是讓書架看得到，不會搬動或更改任何檔案。", "加入")
        self.root = Path(root)
        self.head.insertWidget(1, button("換一個資料夾", self._pick_root, name="text"))
        self._bridge = _ScanBridge(self)
        self._bridge.done.connect(self._show, Qt.QueuedConnection)
        self.pool = QThreadPool(self)
        self._scan()

    def _scan(self) -> None:
        self.where.set_full(str(self.root))
        self.list.clear()
        self.ok_btn.setEnabled(False)
        put(self.hint, "正在看有哪些漫畫…")
        self.pool.start(_Scan(self._bridge, self.root))

    def _pick_root(self) -> None:
        out = QFileDialog.getExistingDirectory(self, tr("選擇放漫畫的資料夾"), str(self.root))
        if out:
            self.root = Path(out)
            self._scan()

    def _show(self, found) -> None:
        for path, done, other in found:
            if self.win.shelf.by_folder(path) is None:
                self.list.add(tr("{title}　{n} 話", title=path.name, n=done + other), path, tip=str(path))
        self.refresh()

    def refresh(self) -> None:
        super().refresh()
        if total := self.list.possible():
            put(self.hint, "已選 {n} 部，共 {total} 部", n=len(self.chosen()), total=total)
        else:
            put(self.hint, "這裡的漫畫都已經在書架上了。")

    def done(self, code: int) -> None:
        self.pool.waitForDone(5000)
        super().done(code)


class GrabDialog(PickDialog):
    """抓新話：列出每部有哪幾話，取消不要的。jobs 是 [(名稱, 新的話, …)]，chosen() 回傳留下來的。"""

    def __init__(self, win, jobs: list[tuple]):
        super().__init__(win, "抓全部新話", "這些漫畫有新的一話。不想抓的取消打勾，下次還會提醒。", "下載")
        for job in jobs:
            title, chapters = job[0], job[1]
            names = [c.title for c in chapters[:4]] + ["…"] * (len(chapters) > 4)
            self.list.add(f"{title}\n" + tr("{n} 話：{names}", n=len(chapters), names=names), job, on=True)
        self.refresh()

    def refresh(self) -> None:
        super().refresh()
        n = sum(len(job[1]) for job in self.chosen())
        put(self.where, "{n} 部有新的一話", n=self.list.possible())
        put(self.ok_btn, "下載 {n} 話" if n else "下載", **({"n": n} if n else {}))


class ShelfPage:
    """MainWindow 的一部分，只是分檔寫；用到的 self.shelf、self.saved 等都在 MainWindow。"""

    def _build_shelf(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        head = QHBoxLayout()
        head.setContentsMargins(10, 0, EDGE, 0)
        head.setSpacing(4)
        self.shelf_title = label("書架", "h1")
        self.shelf_hint = ElidedLabel("", "muted")
        head.addWidget(self.shelf_title)
        head.addSpacing(10)
        head.addWidget(self.shelf_hint, 1)
        self.resume_bar = QWidget()
        r = QHBoxLayout(self.resume_bar)
        r.setContentsMargins(0, 0, 0, 0)
        r.setSpacing(12)
        self.resume_label = label("")
        r.addWidget(self.resume_label)
        r.addWidget(button("繼續下載", self._on_resume, icon="play", name="soft"))
        head.addWidget(self.resume_bar)
        head.addWidget(button("從硬碟加入", self._add_from_disk, name="text"))
        self.rescan_btn = button("重掃來源", lambda: self._rescan(self.shelf.all()), name="text")
        head.addWidget(self.rescan_btn)
        self.manage_btn = button("管理", self._toggle_manage, name="text")
        head.addWidget(self.manage_btn)
        v.addLayout(head)

        self.shelf_tools = QWidget()
        t = QHBoxLayout(self.shelf_tools)
        t.setContentsMargins(10, 6, EDGE, 2)
        t.setSpacing(12)
        self._shelf_only, self._shelf_sort = "all", self._settings.get("shelf_sort", "time")
        t.addWidget(choices((("all", "全部"), ("new", "有新話"), ("part", "沒抓齊")), "all", self._set_shelf_only))
        t.addStretch()
        t.addWidget(choices((("time", "最近的在前"), ("name", "照名稱")), self._shelf_sort, self._set_shelf_sort))
        v.addWidget(self.shelf_tools)
        self.match_bar = QFrame()
        self.match_bar.setObjectName("card")
        m = QHBoxLayout(self.match_bar)
        m.setContentsMargins(18, 6, 8, 6)
        m.setSpacing(6)
        self.match_label = ElidedLabel("")
        m.addWidget(self.match_label, 1)
        m.addWidget(button("不用了", self._skip_matching, name="text"))
        m.addWidget(button("幫它們找網站", self._match_sites, name="soft"))
        self.match_bar.hide()
        wrap = QHBoxLayout()
        wrap.setContentsMargins(10, 6, EDGE, 2)
        wrap.addWidget(self.match_bar)
        v.addLayout(wrap)
        check = self._build_verify_bar()
        check.setContentsMargins(10, 6, EDGE, 2)
        v.addLayout(check)
        v.addSpacing(4)
        self.shelf_wall = self._wall("", self._shelf_menu)
        self.shelf_wall.tip = lambda rec: tip(rec.get("title", ""), self.intros.text(record_id(rec)))
        self.shelf_wall.itemSelectionChanged.connect(self._refresh_manage)
        self._shelf_covers = QTimer(self, singleShot=True, interval=200)
        self._shelf_covers.timeout.connect(self._want_shelf_covers)
        for signal in (self.shelf_wall.verticalScrollBar().valueChanged, self.shelf_wall.verticalScrollBar().rangeChanged):
            signal.connect(lambda *_: self._shelf_covers.start())
        v.addWidget(self.shelf_wall, 1)

        self.manage_bar = QFrame()
        self.manage_bar.setObjectName("card")
        b = QHBoxLayout(self.manage_bar)
        b.setContentsMargins(16, 8, 8, 8)
        b.setSpacing(3)                             # 最小的視窗裡，英文的五個按鈕要剛好放得下
        self.manage_label = label("", "h2")
        b.addWidget(self.manage_label)
        b.addWidget(button("全選", self._pick_all, name="text"))
        b.addStretch()
        self.verify_btn = button("核對頁數", lambda: self._verify_click(self.shelf_wall.picked()), name="text",
                                 tip="拿待核對的話去跟網站比頁數，對得上就標成齊全。不會重新下載")
        b.addWidget(self.verify_btn)
        self.unshelve_btn = button("從書架移除", lambda: self._unshelve(self.shelf_wall.picked()), name="text")
        self.trash_btn = button("刪除檔案…", lambda: self._trash(self.shelf_wall.picked()))
        b.addWidget(self.unshelve_btn)
        b.addWidget(self.trash_btn)
        b.addWidget(button("完成", self._toggle_manage, name="primary"))
        self.manage_bar.hide()
        wrap = QHBoxLayout()
        wrap.setContentsMargins(10, 0, EDGE, 12)
        wrap.addWidget(self.manage_bar)
        v.addLayout(wrap)
        self._finder: _FindComics | None = None
        return w

    # ---------- 內容 ----------
    def _shelf_records(self) -> list[dict]:
        text = self.url_input.text().strip()
        want = "" if self._is_url(text) else fold(text)         # 邊打邊篩書架；按 Enter 才上網搜尋
        out = [r for r in self.shelf.all() if want in fold(r.get("title", ""))]
        if self._shelf_only == "new":
            out = [r for r in out if self._bookmark_new(r)]
        elif self._shelf_only == "part":
            out = [r for r in out if self._is_partial(r)]
        if self._shelf_sort == "name":
            return sorted(out, key=lambda r: fold(r.get("title", "")))
        return sorted(out, key=lambda r: r.get("time", ""), reverse=True)

    def _is_partial(self, rec: dict) -> bool:
        t = self._task_for(rec)
        if t is not None and t.state != TaskState.DONE:
            return True
        done, other = self.saved.get(self._folder_of(rec)) or (1, 0)
        return other > 0 or not done

    def _fill_shelf(self) -> None:
        records, total = self._shelf_records(), len(self.shelf.all())
        self.shelf_wall.fill(records, self._shelf_note, self._bookmark_new, self._shelf_progress)
        typed = bool(self.url_input.text().strip()) and not self._is_url(self.url_input.text())
        if typed:
            put(self.shelf_hint, "書架上有 {n} 部符合，按 Enter 上網搜尋", n=len(records))
        elif total:
            put(self.shelf_hint, "{n} 部" if len(records) == total else "{n} 部，共 {total} 部", n=len(records), total=total)
        else:
            put(self.shelf_hint, "")
        self.shelf_tools.setVisible(total > 0)
        self.manage_btn.setEnabled(total > 0)
        self.rescan_btn.setEnabled(total > 0)
        self.shelf_wall.set_empty(
            "書架還是空的。\n在上面輸入漫畫名稱來搜尋，或按「從硬碟加入」把已經有的漫畫放上來。" if not total
            else "書架上沒有這部，按 Enter 上網搜尋。" if typed
            else "目前沒有新的一話。" if self._shelf_only == "new"
            else "全部都抓齊了。")
        self._refresh_manage()
        self._refresh_match_bar()
        self._shelf_covers.start()

    def _want_shelf_covers(self) -> None:
        if not self._closing and self.pages.currentIndex() == 0 and self.download_stack.currentIndex() == 0 \
                and self.start_stack.currentIndex() == 0:
            for rec in self.shelf_wall.in_view():
                self.covers.request(record_id(rec), self._folder_of(rec))

    def _set_shelf_only(self, which: str) -> None:
        self._shelf_only = which
        self._fill_shelf()
        self.shelf_wall.scrollToTop()

    def _set_shelf_sort(self, how: str) -> None:
        self._shelf_sort = self._settings["shelf_sort"] = how
        self._save_settings()
        self._fill_shelf()
        self.shelf_wall.scrollToTop()

    # ---------- 右鍵選單與管理模式 ----------
    def _shelf_menu(self, rec: dict) -> list:
        url = rec.get("url", "")
        marked = self._bookmarked(url)
        follow = [("移除書籤" if marked else "加入書籤", lambda: self._set_followed(rec, not marked))] if url else []
        intro = ("看說明" if self.intros.text(record_id(rec)) else "抓說明", lambda: self._show_intro(rec))
        check = [("核對頁數", lambda: self._verify_click([rec]))] if url else []
        return [intro, *follow, *check, ("換網站追…" if url else "找出是哪個網站的…", lambda: self._switch_source(rec)), ("", None),
                ("從書架移除", lambda: self._unshelve([rec])), ("刪除檔案…", lambda: self._trash([rec]))]

    def _toggle_manage(self) -> None:
        on = self.manage_bar.isHidden()
        self.manage_bar.setVisible(on)
        self.shelf_wall.set_picking(on)
        self.manage_btn.setVisible(not on)              # 管理列上已經有「完成」
        self._refresh_manage()

    def _pick_all(self) -> None:
        if len(self.shelf_wall.picked()) == self.shelf_wall.count():
            self.shelf_wall.clearSelection()
        else:
            self.shelf_wall.selectAll()

    def _refresh_manage(self) -> None:
        if not self.manage_bar.isHidden():
            n = len(self.shelf_wall.picked())
            put(self.manage_label, "已選 {n} 部", n=n)
            self.verify_btn.setEnabled(n > 0)
            self.unshelve_btn.setEnabled(n > 0)
            self.trash_btn.setEnabled(n > 0)

    # ---------- 移除 ----------
    def _busy_titles(self, recs: list[dict]) -> list[str]:
        """正在抓或排隊中的，要先停下來才能移除或換網站。"""
        return [r["title"] for r in recs if any(
            t._submitted and (t.source_url == record_id(r) or t.out_dir == self._folder_of(r)) for t in self.dl.tasks)]

    def _refuse_busy(self, recs: list[dict]) -> bool:
        if busy := self._busy_titles(recs):
            QMessageBox.information(self, tr("正在下載"), tr("先停止下載，再來處理：\n{names}", names=busy[:8]))
        return bool(busy)

    def _unshelve(self, recs: list[dict]) -> None:
        """從書架拿掉，書籤也一起（不在書架上就不追了）。檔案不動。"""
        if recs and not self._refuse_busy(recs):
            self.toast.say("已從書架移除 {n} 部，檔案都還在", self._take_off(recs), n=len(recs))

    def _take_off(self, recs: list[dict]):
        """真的拿掉，回傳復原。正在下載的要先擋掉（_busy_titles）。"""
        ids = {record_id(r) for r in recs}
        shelf, marks = self.shelf.remove(ids), self.bookmarks.all()
        books = {i: self.updates.forget(i) for i in ids}
        self.bookmarks.set_all([b for b in marks if b.get("url") not in ids])
        self.updates.save()

        def undo() -> None:
            self.shelf.put_back(shelf, ids)
            here = {b.get("url") for b in self.bookmarks.all()}
            self.bookmarks.set_all([b for b in marks if b.get("url") in here | ids]
                                   + [b for b in self.bookmarks.all() if b not in marks])
            for i, book in books.items():
                self.updates.put_back(i, book)
            self.updates.save()
            self._refresh_lists()
        self._log(tr("從書架移除: {names}", names=[r["title"] for r in recs]))
        self._refresh_lists()
        return undo

    def _trash(self, recs: list[dict]) -> None:
        """把整個資料夾丟到資源回收筒。"""
        if not recs or self._refuse_busy(recs):
            return
        keep = [self.download_root, self.base_dir]
        have = [r for r in recs if not why_not(self._folder_of(r), keep)]
        if not have:
            QMessageBox.information(self, tr("沒有可以刪的檔案"), tr("選到的漫畫在硬碟上沒有資料夾。"))
            return
        lines = []
        for r in have[:8]:
            done, other = chapter_store.count_saved(self._folder_of(r))
            lines.append(tr("{title}　{n} 話", title=r["title"], n=done + other))
        if len(have) > 8:
            lines.append(tr("…還有 {n} 部", n=len(have) - 8))
        box = QMessageBox(QMessageBox.Warning, tr("刪除檔案"), tr("把這 {n} 部的資料夾丟到資源回收筒？", n=len(have)),
                          QMessageBox.NoButton, self)
        box.setInformativeText("\n".join(lines) + "\n\n" + tr("反悔的話，可以到資源回收筒還原。"))
        also = QCheckBox(tr("同時從書架移除"))
        also.setChecked(True)
        box.setCheckBox(also)
        yes = box.addButton(tr("丟到資源回收筒"), QMessageBox.DestructiveRole)
        box.setDefaultButton(box.addButton(tr("取消"), QMessageBox.RejectRole))
        box.exec()
        if box.clickedButton() is yes:
            self._do_trash(have, also.isChecked())

    def _do_trash(self, recs: list[dict], unshelve: bool) -> None:
        gone, stuck = self._trash_now(recs, unshelve)
        if gone:
            self.toast.say("{n} 部已丟到資源回收筒", n=len(gone))
        if stuck:
            QMessageBox.warning(self, tr("有些刪不掉"), tr(
                "這些沒有刪，檔案都還在。可能正被別的程式打開，或是放不進資源回收筒：\n{names}", names=stuck[:8]))

    def _trash_now(self, recs: list[dict], unshelve: bool) -> tuple[list[str], list[str]]:
        """真的丟到資源回收筒，不問也不跳視窗。回傳（丟掉的, 沒丟成的）名稱。"""
        gone = [r for r in recs if to_trash(self._folder_of(r))]
        stuck = [r["title"] for r in recs if r not in gone]
        if gone:
            self._log(tr("丟到資源回收筒: {names}", names=[r["title"] for r in gone]))
            ids = {record_id(r) for r in gone}
            folders = {self._folder_of(r) for r in gone}
            self.dl.tasks[:] = [t for t in self.dl.tasks if t.out_dir not in folders]
            if unshelve:
                self.shelf.remove(ids)
                self.bookmarks.set_all([b for b in self.bookmarks.all() if b.get("url") not in ids])
                for i in ids:
                    self.updates.forget(i)
                self.updates.save()
            self._refresh_tasks()
            self._refresh_lists()
        return [r["title"] for r in gone], stuck

    # ---------- 從硬碟加入 ----------
    def _add_from_disk(self) -> None:
        dlg = AddFolders(self, self.download_root)
        if dlg.exec():
            self._add_folders(dlg.chosen())
        dlg.deleteLater()

    def _add_folders(self, folders: list[Path]) -> None:
        recs, todo = [], []
        for folder in folders:
            chapter = next((o["url"] for d in chapter_store.chapter_folders(folder)
                            if (o := chapter_store.origin(d)).get("url")), "")
            url = self.updates.comic_of(chapter) if chapter else ""
            if url and self.shelf.get(url):             # 同一部已經在架上，只是放在別的資料夾
                url = ""
            rec = {"title": folder.name, "url": "", "site": "", "site_key": "", "path": str(folder), "chapter": chapter,
                   "time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(folder.stat().st_mtime))}
            if url:
                rec |= self._site_of(url)
            elif chapter:
                todo.append((record_id(rec), chapter))
            recs.append(rec)
        added = self.shelf.add_many(recs)
        self._log(tr("從硬碟加入書架: {names}", names=[r["title"] for r in added]))
        self._refresh_lists()
        ids = {record_id(r) for r in added}
        self.toast.say("已加入 {n} 部", lambda: (self.shelf.remove(ids), self._refresh_lists()), n=len(added))
        self._find_comics([t for t in todo if t[0] in ids])

    def _site_of(self, url: str) -> dict:
        cfg = self.registry.resolve(url)
        return {"url": url, "site": cfg.name if cfg else "", "site_key": cfg.key if cfg else ""}

    def _find_comics(self, todo: list[tuple[str, str]]) -> None:
        """在背景把網址找回來，之後才能看章節、加書籤。"""
        if not todo or self._finder is not None:
            return
        f = _FindComics(todo, [c for c in self.registry.all_sites() if c.enabled], self)
        f.found.connect(self._on_comic_found, Qt.QueuedConnection)
        f.finished.connect(self._on_finder_done, Qt.QueuedConnection)
        self._finder = f
        f.start()

    def _on_comic_found(self, rid: str, url: str) -> None:
        if self.shelf.get(rid) and not self.shelf.get(url):     # 找的途中可能已經被移除或自己配對好了
            self.shelf.change(rid, **self._site_of(url))
            self.intros.copy(rid, url)
            self._fill_shelf()

    def _on_finder_done(self) -> None:
        self._finder.wait()
        self._finder = None
        self._refresh_match_bar()
        self._intro_timer.start()                   # 剛找到網站的，可以去拿說明了

    # ---------- 說明 ----------
    def _setup_intros(self) -> None:
        self.intros = IntroBook(self.base_dir / "intros.json", logger=self._log)
        self.intros.keep_only({record_id(r) for r in self.shelf.all()})
        self.covers.intro.connect(self._on_page_intro)
        self._intro_finder: IntroFinder | None = None
        self._intro_asked = ""                      # 使用者按「抓說明」在等的那一部
        self._intro_seen: set[str] = set()          # 這次打開程式已經找過的，網站沒回應也不要一直重找
        self._intro_timer = QTimer(self, singleShot=True, interval=INTRO_DELAY)
        self._intro_timer.timeout.connect(self._find_intros)

    def _intro_job(self, rec: dict) -> tuple:
        url = rec.get("url", "")
        return record_id(rec), rec.get("title", ""), url, self.registry.resolve(url) if url else None

    def _find_intros(self, first: dict | None = None) -> None:
        """書架上缺說明的，在背景一部一部找。first 是使用者正在等的，插到最前面。"""
        if self._closing:
            return
        if self._intro_finder is not None:
            if first:
                self._intro_finder.push(self._intro_job(first))
            return                                  # 找完這一輪會再看一次
        jobs = [] if self._finder is not None else [        # 還在找是哪個網站的，等它找完再說
            self._intro_job(r) for r in sorted(self.shelf.all(), key=lambda r: r.get("time", ""), reverse=True)
            if self.intros.wants(record_id(r)) and record_id(r) not in self._intro_seen]
        if first:
            jobs = [self._intro_job(first), *(j for j in jobs if j[0] != record_id(first))]
        if not jobs:
            return
        self._intro_seen |= {j[0] for j in jobs}
        f = IntroFinder(jobs, [c for c in self.registry.all_sites() if c.enabled], self.gw.policy, self.dl.gate_of, self._log)
        f.found.connect(self._on_intro_found, Qt.QueuedConnection)
        f.finished.connect(self._on_intros_done, Qt.QueuedConnection)
        self._intro_finder = f
        f.start()

    def _on_intro_found(self, rid: str, text: str, site: str, by_name: bool) -> None:
        if self.shelf.get(rid) or rid == self._current_url:
            self._keep_intro(rid, text, site, by_name)
        if rid == self._intro_asked:
            self._intro_asked = ""
            if text:
                self.toast.say("說明抓好了")
            else:
                self.toast.say("各個網站都找不到這部的說明")

    def _on_intros_done(self) -> None:
        self._intro_finder.wait()
        self._intro_finder = None
        self.intros.save()
        if self._intro_asked:
            self._intro_asked = ""
            self.toast.say("網站沒有回應，晚點再試")
        if not self._closing:
            self._intro_timer.start()               # 這段時間新加入的

    def _keep_intro(self, rid: str, text: str, site: str, by_name: bool = False) -> None:
        if self.intros.put(rid, text, site, by_name):
            self.intros.save()
        if rid == self._current_url:
            self.hero.intro.set_text(self.intros.text(rid))

    def _on_page_intro(self, url: str, text: str) -> None:
        """抓封面時順便讀到的。"""
        cfg = self.registry.resolve(url)
        self._keep_intro(url, text, cfg.name if cfg else "")

    def _intro_opened(self, cfg, text: str) -> None:
        """打開了一部漫畫：網站剛給的說明最新，直接用；沒給又還沒有的，去找。"""
        url = self._current_url
        if text:
            self._keep_intro(url, text, cfg.name)
        self.hero.intro.set_text(self.intros.text(url))
        if self.intros.wants(url) and self.covers.files(url)[0].exists():      # 沒封面的，抓封面時就會順便拿到
            self._find_intros(first={"title": self._current_title, "url": url})

    def _show_intro(self, rec: dict) -> None:
        rid = record_id(rec)
        if not self.intros.text(rid):
            self._ask_intro(rec)
            return
        dlg = IntroDialog(self, rec["title"], self.intros.text(rid), *self.intros.source(rid))
        dlg.exec()
        answer = dlg.answer
        dlg.deleteLater()
        if answer == "again":
            self._ask_intro(rec)
        elif answer == "remove":
            self.intros.remove(rid)
            self.intros.save()
            if rid == self._current_url:
                self.hero.intro.set_text("")

    def _ask_intro(self, rec: dict) -> None:
        """使用者要抓（或重抓）這部的說明。舊的先留著，抓到新的才換掉。"""
        self.intros.allow(record_id(rec))
        self._intro_asked = record_id(rec)
        self.toast.say("正在找《{title}》的說明…", title=rec["title"])
        self._find_intros(first=rec)

    # ---------- 換網站 ----------
    def _switch_source(self, rec: dict) -> None:
        """整部改從另一個網站追。硬碟上已經有的話先對照好，不會重抓。"""
        if self._refuse_busy([rec]):
            return
        dlg = SourceDialog(self, rec["title"], self._folder_of(rec), skip_url=rec.get("url", ""))
        dlg.exec()
        picked = dlg.picked
        dlg.deleteLater()
        if picked:
            self._apply_source(rec, picked)

    def _apply_source(self, rec: dict, picked: dict) -> None:
        old, new = record_id(rec), picked["url"]
        if self.shelf.get(new) and new != old:
            QMessageBox.information(self, tr("已在書架"), tr(
                "那個網站的這部漫畫已經在書架上了。先把其中一部從書架移除，再換。"))
            return
        self.toast.say("《{title}》已改從 {site} 追", self._move_source(rec, picked), title=rec["title"], site=picked["cfg"].name)

    def _move_source(self, rec: dict, picked: dict):
        """換過去，畫面也更新。回傳復原。"""
        old, new = record_id(rec), picked["url"]
        change_back = self._set_source(rec, picked)

        def undo() -> None:
            change_back()
            self.updates.save()
            self._refresh_lists()
            self._leave_comic(new)
        self.updates.save()
        self._refresh_lists()
        self._leave_comic(old)
        return undo

    def _set_source(self, rec: dict, picked: dict, follow: bool = False, pin: bool = True):
        """
        只改資料，不更新畫面；回傳改回去的函式。原本有書籤的書籤也跟著換；
        沒有的，follow=True 就加一個，硬碟上最新的那一話之後都算新的。pin：使用者指定的，重掃來源時不要自己建議換掉。
        """
        old, new, cfg = record_id(rec), picked["url"], picked["cfg"]
        shelved = self.shelf.get(old)
        mark = next((b for b in self.bookmarks.all() if b.get("url") == old), None)
        books = {u: self.updates.snapshot(u) for u in {rec.get("url", ""), new} if u}
        site = {"url": new, "site": cfg.name, "site_key": cfg.key}
        was = [*rec.get("was", []), *([rec["url"]] if rec.get("url") else [])]
        self.shelf.change(old, **site, was=was, path=str(self._folder_of(rec)), pin=pin)
        self.intros.copy(old, new)
        if mark:
            self.bookmarks.set_all([b | site if b.get("url") == old else b for b in self.bookmarks.all()])
            self.updates.move(old, new, picked["chapters"])
        elif follow:
            self.bookmarks.add({"title": rec["title"], **site, "time": time.strftime("%Y-%m-%d %H:%M:%S")}, dedup_key="url")
            self.updates.follow(new, picked["chapters"], [
                *(d.name for d in chapter_store.chapter_folders(self._folder_of(rec))), *(c.title for _d, c in picked["pairs"])])
        self._log(tr("《{title}》改從 {site} 追: {url}", title=rec["title"], site=cfg.name, url=new))

        def change_back() -> None:          # 標記裡多記的網址不用拿掉，兩邊的網址都算同一話
            self.shelf.replace(new, shelved)
            if mark:
                self.bookmarks.set_all([mark if b.get("url") == new else b for b in self.bookmarks.all()])
            elif follow:
                self.bookmarks.remove("url", new)
            self.updates.forget(new)
            for u, book in books.items():
                self.updates.put_back(u, book)
        return change_back

    # ---------- 不知道是哪個網站的 ----------
    def _siteless(self) -> list[dict]:
        """不知道是哪個網站的；找過但沒有的、使用者說不用了的不算。"""
        skip = set(self._settings.get("match_skipped", []))
        return [r for r in self.shelf.all() if not r.get("url") and record_id(r) not in skip]

    def _refresh_match_bar(self) -> None:
        n = 0 if self._finder is not None else len(self._siteless())    # 剛加入的還在認，等它認完
        self.match_bar.setVisible(n > 0)
        if n:
            put(self.match_label, "有 {n} 部不知道是哪個網站的，所以不會提醒新話", n=n)

    def _skip_matching(self, recs: list[dict] | None = None) -> None:
        here = {record_id(r) for r in self.shelf.all()}
        skip = set(self._settings.get("match_skipped", [])) & here
        self._settings["match_skipped"] = sorted(skip | {record_id(r) for r in (self._siteless() if recs is None else recs)})
        self._save_settings()
        self._refresh_match_bar()

    # ---------- 重掃來源 ----------
    def _match_sites(self) -> None:
        self._rescan(self._siteless(), "幫書架找網站", follow=True)

    def _rescan(self, recs: list[dict], title: str = "重掃來源", follow: bool = False) -> None:
        """一次看好幾部在各網站的狀況，大量選要用哪個。"""
        if not recs:
            return
        dlg = RescanDialog(self, sorted(recs, key=lambda r: fold(r.get("title", ""))), title, follow)
        if dlg.exec():
            self._apply_sources(dlg.picked, dlg.plans, dlg.follow.isChecked(), dlg.looked)
        dlg.deleteLater()

    def _apply_sources(self, picked: list[tuple], plans: list[tuple], follow: bool, looked: set[str] = frozenset()) -> None:
        """picked 是 [(書架記錄, Offer, 是不是使用者自己指定的)]；plans 是還沒抓完的任務要怎麼分，見 ApplyThread。"""
        backs = []
        for rec, offer, pin in picked:
            if self.shelf.get(offer.url):           # 書架上另一部已經在用這個網址
                continue
            backs.append(self._set_source(rec, {"url": offer.url, "cfg": offer.cfg, "chapters": offer.chapters, "pairs": offer.pairs},
                                          follow, pin))
        moved = [(old, self._split_task(old, offer, new, left), going) for old, offer, new, left, going in plans]
        with self.dl.batch():
            for old, new, going in moved:
                self.dl.swap_in(old, new, going)
        self.updates.save()
        # 找過了、網站也都回答了，卻沒有選的：不要一直提醒（之後還是可以在封面按右鍵找）
        skipped = list(self._settings.get("match_skipped", []))
        if looked:
            self._skip_matching([r for r in self._siteless() if record_id(r) in looked])

        def undo() -> None:
            with self.dl.batch():
                for old, new, going in reversed(moved):
                    self.dl.swap_back(old, new, going)
            for back in reversed(backs):
                back()
            self._settings["match_skipped"] = skipped
            self._save_settings()
            self.updates.save()
            self._refresh_lists()
        self._refresh_lists()
        self.toast.say("已換好 {n} 部的來源", undo, n=len(backs))

    def _split_task(self, old, offer, moved: list, left: list) -> list:
        """還沒抓完的話：新網站有的去新網站抓，沒有的留在原本的網站。"""
        parts = [(offer.cfg, moved), (old.cfg, left)]
        if moved:
            self._log(tr("《{title}》剩下的 {n} 話改到 {site} 抓", title=old.title, n=len(moved), site=offer.cfg.name))
        return [DownloadTask(cfg=cfg, title=old.title, chapters=chapters, out_dir=old.out_dir, source_url=offer.url)
                for cfg, chapters in parts if chapters]

    def _borrow(self) -> None:
        """選好的幾話改抓另一個網站的版本，這部漫畫其他話不受影響。"""
        chosen = [it.data(Qt.UserRole) for it in self._chapter_items() if it.isSelected()]
        rec = {"title": self._current_title, "url": self._current_url}
        if not chosen or self._refuse_busy([rec]):
            return
        dlg = SourceDialog(self, self._current_title, self._current_folder(), skip_url=self._current_url, wanted=chosen)
        dlg.exec()
        picked = dlg.picked
        dlg.deleteLater()
        if picked and picked["pairs"]:
            self._start_borrow(picked)

    def _start_borrow(self, picked: dict) -> None:
        self._borrow_from(picked["cfg"], self._current_record(), [(mine.title, theirs.url, mine.url, None) for mine, theirs in picked["pairs"]],
                          self._current_folder())
        self.chapter_grid.clearSelection()
        self._go(1)                                 # PAGE_TASKS

    def _borrow_from(self, cfg, rec: dict, jobs: list[tuple], out: Path) -> tuple[DownloadTask, list[Path]]:
        """
        幾話改從 cfg 這個網站抓。jobs 是 [(話名, 那邊的網址, 原本的網址或空的, 已經有的資料夾或 None)]。
        回傳（任務, 這次才開的資料夾）。
        """
        index = chapter_store.FolderIndex(out)
        chapters, used, new = [], set(), []
        for title, url, mine, folder in jobs:
            folder = folder or chapter_store.pick_folder(out, chapter_store.safe_name(title), mine or url, used, index)
            used.add(folder)
            if not folder.exists():
                new.append(folder)
            chapter_store.link(folder, url, known_as=mine)              # 抓好之後，原本網站的這一話也算抓過了
            chapters.append(Chapter(title, url, redo=True))
        task = self._enqueue(cfg, rec, chapters, out)
        self._refresh_lists()
        return task, new
