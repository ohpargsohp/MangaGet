"""
engine/base.py — 引擎：MangaGet 真正做事的部分，不碰任何畫面

視窗（gui/main_window.py）和無頭版（engine/headless.py）都是「引擎＋外殼」，用的是同一份程式，
所以不管是按按鈕、AI 叫的，還是打指令，做出來的結果都一樣。

這裡的類別只是一組方法，要跟一個 QObject 合在一起用。資料有變時會叫「看得到的地方」那一段的方法，
這裡什麼都不做；視窗用同名的方法蓋掉它，把畫面更新。
這個資料夾只能用 QtCore，不能載入 gui 或 QtWidgets（tests/test_engine.py 會擋），
不然無頭版在沒有螢幕、沒有人登入的時候就跑不起來。
"""

from __future__ import annotations

import time
from dataclasses import asdict, replace
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal

from core import chapter_store, notify, safe_json, task_store
from core.ai_desk import one_line
from core.chapter_store import safe_name
from core.download_manager import DownloadManager, DownloadTask, SiteSpeed, TaskState, group_of
from core.failover import ALL, BACK, NEXT
from core.health import Facts, address
from core.http_gateway import HttpGateway, HttpPolicy
from core.i18n import tr
from core.intros import IntroBook
from core.json_store import JsonListStore
from core.parser_engine import Chapter, reading_order
from core.planner import Pace, fastest_first
from core.proxy import NONE, SAME, SYSTEM, ProxyBook
from core.proxy_diary import Diary
from core.shelf import Shelf, record_id
from core.site_registry import SiteRegistry, site_domain
from core.sources import SourceBook
from core.speedtest import rank
from core.trash import to_trash
from core.updates import UpdateBook, UpdateChecker
from engine.backup_work import BackupWork
from engine.proxy_watch import ProxyWatch
from engine.saved import SavedCounts
from engine.site_watch import SiteWatch

CHECK_SECOND = 1.0          # 設定裡的「秒」有多長；測試時改成 0
NOTIFY_WAIT = 3000          # 全部抓完後，等幾毫秒沒有再排進來才通知


def done_text(tasks: list) -> str:
    """通知要寫什麼。使用者自己按停的不算；都按停了就不用通知，回空的。漫畫名是網站寫的，先收成一行。"""
    tasks = [t for t in tasks if t.state != TaskState.STOPPED]
    if not tasks:
        return ""
    bad = [t for t in tasks if t.state != TaskState.DONE]
    if bad:
        names = tr("、").join(tr("《{title}》", title=one_line(t.title, 30)) for t in bad[:2]) + ("…" if len(bad) > 2 else "")
        return tr("有 {n} 部沒抓齊：{names}", n=len(bad), names=names)
    n = sum(t.fetched for t in tasks)
    if len(tasks) == 1:
        title = one_line(tasks[0].title, 60)
        return tr("《{title}》抓好了，共 {n} 話", title=title, n=n) if n else tr("《{title}》本來就抓齊了", title=title)
    return tr("{m} 部都抓好了，共 {n} 話", m=len(tasks), n=n) if n else tr("{m} 部本來就抓齊了", m=len(tasks))


_PROXY_MOVED = {
    NEXT: "代理「{names}」壞了，有排別的代理的網站先換下一個。它恢復了會自己換回來",
    BACK: "代理「{names}」恢復了，已經換回來",
    ALL: "代理 {names} 都沒反應。用它們的網站先等著，恢復了會自己接著抓",
}


class _ProxySignal(QObject):
    """代理換下一個、換回來是在背景發生的，用 signal 送回主執行緒。"""
    moved = Signal(str, list)           # 發生什麼（failover.NEXT 等）、代理的名稱


class Engine(ProxyWatch, BackupWork, SiteWatch):
    """用到的 self.cbz、self.desk 等在同一個資料夾的其他檔案。"""

    # ---------- 看得到的地方：視窗會蓋掉 ----------
    def _tell(self, text: str, undo=None, **args) -> None:
        """告訴使用者一句話，可以附一個復原。沒有畫面就寫進日誌。"""
        self._log(tr(text, **args))

    def _refresh_tasks(self) -> None:
        self._save_tasks()

    def _on_task_updated(self, task_id: int) -> None:
        t = next((t for t in self.dl.tasks if t.task_id == task_id), None)
        if t is not None and (t.state != TaskState.RUNNING or t.done_chapters == 0):
            self._save_tasks()
        if t is not None and t.state not in (TaskState.RUNNING, TaskState.QUEUED):
            self.saved.count([t.out_dir])

    def _refresh_lists(self) -> None: ...
    def _refresh_bookmarks(self) -> None: ...
    def _refresh_bookmark_status(self, step: int = 0, total: int = 0) -> None:
        self._check_step = (step, total)

    def _refresh_match_bar(self) -> None: ...
    def _refresh_sites(self) -> None: ...
    def _refresh_total_hint(self) -> None: ...
    def _rebuild_settings(self) -> None: ...
    def _root_changed(self) -> None: ...
    def _mark_changed(self) -> None: ...
    def _site_switched(self) -> None: ...
    def _mark_downloaded(self) -> None: ...
    def _apply_theme(self) -> None: ...
    def _auto_check_version(self) -> None: ...
    def _leave_comic(self, url: str) -> None: ...

    def _show_me(self) -> dict:
        """把視窗叫到使用者面前。回傳要給 AI 的話。"""
        return {"status": "shown"}

    # ---------- 打開 ----------
    def _open_settings(self, base_dir: Path) -> None:
        """最先做：語言和其他設定都在裡面。"""
        self.base_dir = Path(base_dir)
        self._closing = False
        self._leftovers: list = []                  # 已經不需要、但還在等網站回應的執行緒
        self._settings_path = self.base_dir / "settings.json"
        safe_json.keep_private(self._settings_path)
        self._settings = self._load_settings()

    def _open_engine(self) -> None:
        base_dir = self.base_dir
        self.registry = SiteRegistry(base_dir / "sites", logger=self._log)
        if isinstance(adult := self._settings.get("adult_sites"), list):
            self.registry.set_adult(map(str, adult))
        self.registry.load()
        if isinstance(order := self._settings.get("site_order"), list):
            self.registry.order = [str(k) for k in order]
        self._proxy_signal = _ProxySignal()
        self._proxy_signal.moved.connect(self._on_proxy_moved, Qt.QueuedConnection)
        self.proxies = ProxyBook(self._settings.get("proxy"), self._proxy_signal.moved.emit)
        self.diary = Diary(base_dir / "cache" / "proxy_tests.json", self._log)
        self.gw = HttpGateway(HttpPolicy(), logger=self._log, route=self.proxies.route)
        self.dl = DownloadManager(self.gw)
        self.dl.route_of = lambda key: self.proxies.route(key)
        self.dl.page_interval = lambda key: float(getattr(self.registry.sites.get(key), "page_interval", 0) or 0)
        # 顯式用 QueuedConnection：下載 worker 在背景執行緒 emit 這些 signal，
        # 佇列連接強制槽函式一定在「主執行緒的事件迴圈」執行。這是 PySide6 的鐵律——
        # 若讓槽在 worker 執行緒碰 UI，會直接 C 層 segfault、視窗瞬間消失且沒有任何
        # Python 錯誤。（signal 之外還有「直接函式呼叫」這條路，見 _log。）
        self.dl.signals.task_updated.connect(self._on_task_updated, Qt.QueuedConnection)
        self.dl.signals.task_list_changed.connect(self._refresh_tasks, Qt.QueuedConnection)
        self.dl.signals.log.connect(self._log, Qt.QueuedConnection)
        self.dl.signals.all_ended.connect(self._on_all_ended, Qt.QueuedConnection)
        self._done_tasks: list = []                 # 抓完了、還沒通知使用者的
        self._done_timer = QTimer(self, singleShot=True, interval=NOTIFY_WAIT)
        self._done_timer.timeout.connect(self._notify_done)
        self.dl.signals.chapter_ready.connect(self._cbz_chapter_ready, Qt.QueuedConnection)

        # 歷史與書籤：共用 JSON 清單持久化，存在 exe 旁邊
        self.history = JsonListStore(base_dir / "history.json", logger=self._log)
        self.bookmarks = JsonListStore(base_dir / "bookmarks.json", logger=self._log)
        self.shelf = Shelf(base_dir / "shelf.json", logger=self._log)
        self.updates = UpdateBook(base_dir / "updates.json", logger=self._log)
        self.sources = SourceBook(base_dir / "cache" / "sources.json", logger=self._log)
        self.intros = IntroBook(base_dir / "intros.json", logger=self._log)
        self._checker: UpdateChecker | None = None
        self._site_checker = None                   # 每週檢查網站的執行緒，見 site_watch.py
        self.saved = SavedCounts(self)
        self.download_root = Path(self._settings.get("download_root") or (base_dir / "Comic"))
        if self.shelf.first_time:                   # v21 以前書架是借用歷史，第一次用 v22 時搬過來
            self.shelf.move_in(self.history.all(), self.bookmarks.all(), self._folder_of)
        self.intros.keep_only({record_id(r) for r in self.shelf.all()})
        self._setup_backup()
        self._setup_cbz()
        self._setup_verify()
        self._setup_rescan()
        self._setup_ai()
        # v12-v13 只有一個全域張數：當作各站的起始值，之後各站分開調整
        self.dl.default_speed = SiteSpeed(images=self._settings.get("image_workers", 4)).clamped()
        self.dl.pace = Pace(base_dir / "cache" / "pace.json")
        if isinstance(total := self._settings.get("total_comics"), int):
            self.dl.set_total(total)
        self._settings.pop("level_sites", None)      # v26 的「放慢快的網站」，v27 拿掉了
        for key, cfg in self.registry.sites.items():
            if cfg.speed:                            # 網站設定檔寫的預設；使用者改過的在下面蓋過去
                self.dl.site_speed[key] = self.dl.default_speed.changed(cfg.speed)
        for key, sp in self._settings.get("site_speed", {}).items():
            self.dl.site_speed[key] = self.dl.speed_of(key).changed(sp)         # v24 以前沒有 comics，用這個網站的預設

        # 上次沒下載完的任務：先放回清單，不自動開始
        self._tasks_path = base_dir / "tasks.json"
        tasks, self._interrupted, self._orphan_tasks = task_store.restore(
            safe_json.load(self._tasks_path, list, self._log), self.registry.sites, self._log)
        self.dl.tasks.extend(tasks)
        self._saved_tasks: list | None = None

    def _carry_on(self) -> None:
        """打開之後：CBZ 接著轉；更新或交接之前正在抓的接著抓。"""
        self._cbz_resume()
        if urls := self._settings.pop("resume", None):
            self._save_settings()
            with self.dl.batch():                   # 只接之前正在抓的；原本就停著的照舊等使用者按
                for t in [t for t in self._interrupted if t.source_url in urls]:
                    self.dl.start_task(t)
            self._refresh_tasks()
        if ids := self._settings.pop("resume_verify", None):
            self._save_settings()
            self._verify([r for r in self.shelf.all() if record_id(r) in ids])
        self.desk.take_over(self.ai.again)

    def _note_running(self) -> None:
        """要換一個程式接手了（更新、交接）：記下正在抓的，下一個接著抓。"""
        self._settings["resume"] = [t.source_url for t in self.dl.tasks if t._submitted or t.state == TaskState.RUNNING]
        if self._verifying:
            self._settings["resume_verify"] = [t.rid for v in self._verifiers for t in v.todo]
        self._save_settings()

    def _shut_engine(self) -> None:
        """叫背景的都停下來，每一個最多等一下下。網站完全沒回應時等不到，剩下的看 _engine_busy()。"""
        self._done_timer.stop()
        notify.clear()
        self.ai.stop()
        self.desk.close()
        self._save_tasks()                      # 停下來之前先存，才分得出哪些是被關閉打斷的
        self._cbz_close()
        self._closing = True
        self._note_refused()
        self.proxies.close()
        try:
            if self._checker is not None:
                self._checker.cancel.set()
            if self._site_checker is not None:
                self._site_checker.cancel.set()
            for t in list(self.dl.tasks):
                self.dl.stop_task(t)
            self.gw.cancel.set()                # 解析章節如果正在等重試，也一起放棄
            self._rescan_shutdown()
            self._verify_shutdown()
            self.dl.pool.waitForDone(2000)
            if self._checker is not None:
                self._checker.wait(500)
                self.updates.save()
            if self._site_checker is not None:
                self._site_checker.wait(500)
            for t in self._leftovers:           # 已經叫停的，通常幾毫秒就結束
                t.wait(300)
            self.saved.pool.waitForDone(300)
        except Exception:  # noqa: BLE001
            pass

    def _engine_busy(self) -> bool:
        """關掉之後，是否還有背景執行緒卡在等網站回應。"""
        return any(p.activeThreadCount() > 0 for p in (self.dl.pool, self.saved.pool)) or any(
            th is not None and th.isRunning() for th in (self._checker, self._site_checker, *self._verifiers, *self._rescan_threads(), *self._leftovers))

    # ---------- 設定 ----------
    def _load_settings(self) -> dict:
        return safe_json.load(self._settings_path, dict, self._log)

    def _save_settings(self) -> None:
        self._settings["download_root"] = str(self.download_root)
        try:
            safe_json.save(self._settings_path, self._settings)
        except Exception as exc:  # noqa: BLE001
            self._log(tr("[警告] 儲存設定失敗: {reason}", reason=exc))

    def _set_root(self, path: Path) -> None:
        self.download_root = path
        self._save_settings()
        self._root_changed()
        self._log(tr("下載根目錄已設為: {path}", path=path))

    def _put_order(self, order: list[str]) -> None:
        self.registry.order = self._settings["site_order"] = list(order)
        self._save_settings()
        self._log(tr("網站順序：{names}", names=[c.name for c in self.registry.all_sites()]))

    def _order_by_speed(self) -> list[str] | None:
        """照這台電腦量到的速度重排網站。回傳原本的順序，給復原用；本來就是這樣排的，或都還說不準，就不動，回 None。"""
        now = [c.key for c in self.registry.all_sites()]
        new = fastest_first(now, {k: self.dl.rate_of(k) for k in now})
        if new == now or not self._rated():
            return None
        self._put_order(new)
        return now

    def _rated(self) -> bool:
        """至少有一個網站量得夠準。"""
        return any(self.dl.rate_of(k).level in ("fast", "fine", "slow") for k in self.registry.sites)

    def _set_site_enabled(self, key: str, on: bool) -> None:
        try:
            self.registry.set_enabled(key, on)
        except OSError as exc:
            self._log(tr("[警告] 儲存設定失敗: {reason}", reason=exc))
        self._log(tr("{site}：已開啟" if on else "{site}：已關閉", site=key))
        self._site_switched()

    def _set_adult(self, key: str, on: bool) -> None:
        """
        「自動確認年齡」：使用者說自己滿 18 歲了，之後這個網站問的時候都照這樣回答。只有他能在視窗裡改，
        沒有 AI 工具或指令，也不可以加：滿不滿 18 歲，只有本人能說。
        """
        self.registry.set_adult(self.registry.adult | {key} if on else self.registry.adult - {key})
        self._settings["adult_sites"] = sorted(self.registry.adult)
        self._save_settings()
        self.sources.forget()               # 記著的「這個網站沒有」，可能只是那時候看不到
        self._log(tr("{site}：已開啟自動確認年齡" if on else "{site}：已關閉自動確認年齡", site=key))

    def _set_total(self, n: int) -> None:
        self.dl.set_total(n)
        self._settings["total_comics"] = self.dl.total
        self._save_settings()
        self._refresh_total_hint()
        self._log(tr("全部網站加起來，同時下載 {n} 部", n=self.dl.total or tr("不限")))

    def _set_speed(self, key: str, **change) -> None:
        sp = replace(self.dl.speed_of(key), **change)
        self.dl.set_speed(key, sp)
        self._settings.setdefault("site_speed", {})[key] = asdict(sp)
        self._save_settings()
        self._log(tr("{site}：同時下載 {comics} 部，同時抓圖 {images} 張，同時查網址 {lookups} 個，每話休息 {rest} 秒；"
                     "檢查新話一次 {checks} 部，每部隔 {check_rest} 秒", site=key, **asdict(sp)))

    def _speed_default(self, key: str) -> SiteSpeed:
        """網站設定檔寫的預設；沒寫就是大家的預設。"""
        cfg = self.registry.sites.get(key)
        return self.dl.default_speed.changed(cfg.speed if cfg else {})

    def _put_speeds(self, speeds: dict[str, SiteSpeed | None]) -> dict[str, SiteSpeed | None]:
        """一次改好幾個網站的速度；None 是恢復預設。回傳原本的，給復原用。"""
        saved = self._settings.setdefault("site_speed", {})
        before = {k: self.dl.speed_of(k) if k in saved else None for k in speeds}
        for key, sp in speeds.items():
            self.dl.set_speed(key, sp or self._speed_default(key))
            if sp is None:
                saved.pop(key, None)
            else:
                saved[key] = asdict(sp)
        self._save_settings()
        return before

    # ---------- 代理 ----------
    def _save_proxies(self) -> None:
        """日誌只寫名稱，位址和帳密不寫。"""
        self._settings["proxy"] = self.proxies.dump()
        self._save_settings()

    def _pick_proxy(self, key: str, value) -> None:
        """key 是空字串：整體；"github"：檢查新版和更新。value 是 proxy.py 的 SYSTEM 等，或一串排好的代理。"""
        if isinstance(value, list):
            self.proxies.arrange(key, value)
        else:
            self.proxies.pick(key, value)
        self.diary.touched[key] = time.time()       # 使用者剛排的，今天不要自動改掉
        self.diary.save()
        self._save_proxies()
        what = [self.proxies.get(i).name for i in self.proxies.line(key)] or tr(
            {SYSTEM: "跟著 Windows 的設定", NONE: "不用代理"}.get(self.proxies.choice(key), "跟整體一樣"))
        self._log(tr("{site} 的代理改成：{what}", site=self._proxy_place(key), what=what))

    def _proxy_place(self, key: str) -> str:
        return self.registry.sites[key].name if key in self.registry.sites else tr("MangaGet 更新" if key else "整體設定")

    def _rank_proxies(self, took: dict[str, dict[str, float | None]]) -> int:
        """
        照測速的結果，每一站各自排：took 是 {網站: {代理: 幾秒或 None}}。清單裡的全部排進去，連不上的在最後。
        說了不用代理的不動；整個都連不上的（多半是網站掛了）也不動。回傳排了幾站。
        """
        everyone, n = [p.id for p in self.proxies.list], 0
        for key, got in took.items():
            mode = self.proxies.choice(key)
            if key not in self.registry.sites or (self.proxies.choice() if mode == SAME else mode) == NONE or not any(
                    got.get(p) is not None for p in everyone):
                continue
            now = self.proxies.using(key) or self.proxies.line()
            self.diary.touched[key] = time.time()
            self.proxies.arrange(key, rank([*now, *(p for p in everyone if p not in now)], got))
            n += 1
        if n:
            self.diary.save()
            self._save_proxies()
            self._log(tr("照測速的結果排好 {n} 站的代理順序", n=n))
        return n

    def _put_proxy_choices(self, saved: dict) -> None:
        """復原。"""
        self.proxies.load_choices(saved)
        self._save_proxies()

    def _on_proxy_moved(self, what: str, names: list) -> None:
        if self._closing:
            return
        text, args = _PROXY_MOVED[what], {"names": names}
        self._log(tr(text, **args))
        self._refresh_sites()
        if self._watching():
            self._tell(text, **args)
        elif self._settings.get("notify", True) and not notify.show(tr("代理"), tr(text, **args), self._show_me):
            self._log(tr("沒辦法跳出通知：{text}", text=tr(text, **args)))

    def _set_oldest_first(self, on: bool) -> None:
        self._settings["oldest_first"] = on         # 只影響之後按「下載」的，已經在清單裡的不動
        self._save_settings()

    def _set_version_check(self, on: bool) -> None:
        self._settings["version_check"] = on
        self._save_settings()
        if on:
            self._auto_check_version()

    def _set_auto_check(self, on: bool) -> None:
        self._settings["auto_check"] = on
        self._save_settings()
        if on:
            self._auto_check()

    def _set_notify(self, on: bool) -> None:
        self._settings["notify"] = on
        self._save_settings()

    # ---------- 抓完通知 ----------
    def _watching(self) -> bool:
        """使用者是不是正在看 MangaGet。沒有視窗的當然沒在看。"""
        return False

    def _on_all_ended(self, tasks: list) -> None:
        """全部抓完了。等一下下再說：接著又排進來的話，等那些也抓完，一次講完。"""
        self._done_tasks += [t for t in tasks if t not in self._done_tasks]
        self._done_timer.start()

    def _notify_done(self) -> None:
        if self._closing or any(t._submitted for t in self.dl.tasks):       # 又在抓了，下次抓完會再來
            return
        tasks, self._done_tasks = self._done_tasks, []
        text = done_text(tasks)
        if text and self._settings.get("notify", True) and not self._watching() and not notify.show(tr("抓完了"), text, self._show_me):
            self._log(tr("沒辦法跳出通知：{text}", text=text))

    def _notify_try(self) -> bool:
        """設定頁的「試一下」。"""
        return notify.show(tr("抓完了"), tr("抓完的時候，會像這樣告訴你"), self._show_me)

    def _set_theme(self, mode: str) -> None:
        self._settings["theme"] = mode
        self._save_settings()
        self._apply_theme()

    # ---------- 書架、書籤、任務 ----------
    def _folder_of(self, rec: dict) -> Path:
        """這部漫畫放在哪。書架上記的為準；記的那個磁碟或上層資料夾不見了，才照名稱放到下載根目錄。"""
        path = rec.get("path") or (self.shelf.get(rec.get("url", "")) or {}).get("path")
        if path and Path(path).parent.is_dir():
            return Path(path)
        return self.download_root / safe_name(rec.get("title", ""))

    def _count_saved(self) -> None:
        self.saved.count(self._folder_of(r) for r in self.shelf.all())

    def _bookmarked(self, url: str) -> bool:
        return any(b.get("url") == url for b in self.bookmarks.all())

    @staticmethod
    def _new_record(title: str, url: str, cfg) -> dict:
        return {"title": title, "url": url, "site": cfg.name, "site_key": cfg.key, "time": time.strftime("%Y-%m-%d %H:%M:%S")}

    def _enqueue(self, cfg, rec: dict, chapters: list, target: Path) -> DownloadTask:
        self._log(tr("加入任務：{title}（{n} 章）→ {path}", title=rec["title"], n=len(chapters), path=target))
        task = self.dl.add_task(cfg, rec["title"], chapters, target, source_url=rec["url"])
        self.dl.start_task(task)
        rec = rec | {"path": str(target)}
        self.shelf.add(rec)
        self.history.add(rec | {"chapters": len(chapters)}, dedup_key="url")
        return task

    def _on_task_move(self, task, delta: int) -> bool:
        """跟同一區的上一個或下一個對調；中間隔著別區的任務也沒關係。回傳有沒有動。"""
        same = [t for t in self.dl.tasks if group_of(t) == group_of(task)]
        i = same.index(task) + delta
        if 0 <= i < len(same):
            self.dl.swap(task, same[i])
        return 0 <= i < len(same)

    def _save_tasks(self) -> None:
        """清單或狀態有變才寫檔；下載中的進度不寫，免得一直存。"""
        data = task_store.dump(self.dl.tasks) + self._orphan_tasks
        if self._closing or data == self._saved_tasks:
            return
        try:
            safe_json.save(self._tasks_path, data)
            self._saved_tasks = data
        except Exception as exc:  # noqa: BLE001
            self._log(tr("[警告] 儲存任務清單失敗: {reason}", reason=exc))

    def _busy_titles(self, recs: list[dict]) -> list[str]:
        """正在抓或排隊中的，要先停下來才能移除或換網站。"""
        return [r["title"] for r in recs if any(
            t._submitted and (t.source_url == record_id(r) or t.out_dir == self._folder_of(r)) for t in self.dl.tasks)]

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

    # ---------- 新話 ----------
    def _check_pace(self, cfg) -> tuple[int, float]:
        """檢查新話、重掃來源時，這個網站（一次幾部, 每部隔幾秒）。網站自己有規定間隔的，多開也沒用，一次一部。"""
        sp = self.dl.speed_of(cfg.key)
        return 1 if cfg.page_interval else sp.checks, sp.check_rest * CHECK_SECOND

    def _auto_check(self) -> None:
        if not self._closing and self._settings.get("auto_check", True):
            self._start_check([r["url"] for r in self.bookmarks.all() if r.get("url") and self.updates.due(r["url"])])

    def _start_check(self, urls: list[str]) -> None:
        if not urls or self._checker is not None:
            return
        self._log(tr("檢查書籤更新: {n} 部", n=len(urls)))
        c = UpdateChecker([(u, self.registry.resolve(u)) for u in urls], self.gw.policy, logger=self._log,
                          pace=self._check_pace, gate_of=self.dl.gate_of)
        c.result.connect(self._on_check_result, Qt.QueuedConnection)
        c.progress.connect(self._refresh_bookmark_status, Qt.QueuedConnection)
        c.finished.connect(self._on_check_finished, Qt.QueuedConnection)
        self._checker = c
        self._refresh_bookmark_status()
        c.start()

    def _on_check_result(self, url: str, chapters, reason: str) -> None:
        rec = next((r for r in self.bookmarks.all() if r.get("url") == url), None)
        if rec is None:                             # 檢查途中被移除了
            return
        with self._ai_lock:
            self._ai_read.pop(("manga", url), None)     # 這次問到的比較新，AI 剛才看的不能再用
        if chapters is None:
            self.updates.fail(url, reason)
            self._log(tr("《{title}》檢查更新失敗: {reason}", title=rec.get("title", ""), reason=reason))
        else:
            before = len(self.updates.held(url))
            fresh = self.updates.record(url, chapters)
            if (held := len(self.updates.held(url))) > before:
                self._log(tr("《{title}》多出來的 {n} 話不太對勁，先不抓：{why}", title=rec.get("title", ""), n=held, why=self.updates.why(url)))
            if fresh:
                self._log(tr("《{title}》有 {n} 話新的: {names}", title=rec.get("title", ""), n=len(fresh),
                             names=[c.title for c in fresh[:10]]))
        self._mark_changed()

    def _on_check_finished(self) -> None:
        self._checker.wait()        # finished 發出時執行緒還在收尾，這時丟掉物件 Qt 會直接 abort
        offline, self._checker = self._checker.offline, None
        if offline:
            self._tell("網路斷了，書籤還沒檢查完。網路回來後會再檢查")
        self.updates.save()
        self._refresh_bookmarks()

    def _new_jobs(self) -> list[tuple]:
        """有新話的書籤：[(名稱, 還沒下載的新話, 網址, 站台設定, 資料夾)]。"""
        jobs = []
        for mark in self.bookmarks.all():
            url = mark.get("url", "")
            fresh, cfg = self.updates.new(url), self.registry.resolve(url)
            if not fresh or cfg is None:            # 網站被關掉的先不管，打開後還會在
                continue
            rec = self.shelf.get(url) or mark
            folder = self._folder_of(rec)
            index = chapter_store.FolderIndex(folder)
            left = [c for c in fresh if chapter_store.quick_status(folder, safe_name(c.title), c.url, index) != "done"]
            if left:
                jobs.append((rec["title"], left, url, cfg, folder))
            else:
                self.updates.took(url, fresh)       # 已經用別的方式抓好了，不用再提醒
        return jobs

    def _grab(self, jobs: list[tuple]) -> list[DownloadTask]:
        tasks = []
        with self.dl.batch():
            for title, chapters, url, cfg, folder in jobs:
                self.updates.took(url, self.updates.new(url))
                if self._settings.get("oldest_first", True):
                    chapters = reading_order(chapters)
                tasks.append(self._enqueue(cfg, self._new_record(title, url, cfg), chapters, folder))
        self.updates.save()
        self._refresh_lists()
        return tasks

    # ---------- 多得不對勁的新話 ----------
    def _held_books(self) -> list[tuple]:
        """要請使用者看一下的：[(名稱, 話, 網址, 為什麼)]。"""
        return [(b.get("title", ""), held, b["url"], self.updates.why(b["url"]))
                for b in self.bookmarks.all() if b.get("url") and (held := self.updates.held(b["url"]))]

    def _take_held(self, urls) -> list[DownloadTask]:
        """使用者說是新的：開始抓。"""
        for url in urls:
            self.updates.accept(url)
        return self._grab([j for j in self._new_jobs() if j[2] in set(urls)])

    def _drop_held(self, urls):
        """使用者說不是新的：以後不再提。回傳復原。"""
        before = {u: self.updates.snapshot(u) for u in urls}
        for url in urls:
            self.updates.dismiss(url)

        def undo() -> None:
            for url, book in before.items():
                if self.updates.snapshot(url) is not None:      # 這段時間被移除書籤的，不要又冒出來
                    self.updates.put_back(url, book)
            self.updates.save()
            self._refresh_bookmarks()
        self.updates.save()
        self._refresh_bookmarks()
        return undo

    def _set_followed(self, rec: dict, on: bool) -> None:
        """從書架加入或移除書籤。加入時還沒讀過章節，第一次檢查會先記住目前有哪些話。"""
        if on:
            self.bookmarks.add({k: rec.get(k, "") for k in ("title", "url", "site", "site_key")}
                               | {"time": time.strftime("%Y-%m-%d %H:%M:%S")}, dedup_key="url")
            self._start_check([rec["url"]])
        else:
            self.bookmarks.remove("url", rec["url"])
            self.updates.forget(rec["url"])
            self.updates.save()
        self._refresh_lists()

    def _task_for(self, rec: dict):
        """這部漫畫最近的一個任務（沒有就 None）。"""
        return next((t for t in reversed(self.dl.tasks) if t.source_url and t.source_url == rec.get("url")), None)

    # ---------- 健檢 ----------
    def _hosts(self) -> dict[str, str]:
        """每個網站現在的網址。書架上真的在用的最準，設定檔裡的不一定是現在的。"""
        hosts: dict[str, str] = {}
        for r in self.shelf.all():
            if r.get("url") and (cfg := self.registry.resolve(r["url"])):
                u = urlsplit(r["url"])
                hosts.setdefault(cfg.key, f"{u.scheme}://{u.netloc}")
        return {c.key: hosts.get(c.key) or c.base_url or site_domain(c) for c in self.registry.all_sites()}

    def _site_addresses(self) -> list[tuple[str, str, int]]:
        """要測速的網站（代號, 主機, 埠號）：開著的。正在喊忙、要我們等的不去吵它。"""
        hosts = self._hosts()
        return [(c.key, *address(hosts[c.key])) for c in self.registry.all_sites()
                if c.enabled and hosts[c.key] and not self.dl.gate_of(c.key).hold_left()]

    def _health_facts(self) -> Facts:
        """主執行緒用：把狀況抄一份，交給 core/health.py 在背景慢慢看。"""
        marks: dict[str, list[bool]] = {}
        hosts = self._hosts()
        for b in self.bookmarks.all():
            if cfg := self.registry.resolve(b.get("url", "")):
                marks.setdefault(cfg.key, []).append(bool(self.updates.error(b["url"])))
        ended = (TaskState.PARTIAL, TaskState.ERROR)
        return Facts(
            base=self.base_dir, root=self.download_root, cbz_root=self._cbz_root(),
            folders=[(r.get("title", ""), Path(r["path"])) for r in self.shelf.all() if r.get("path")],
            sites=[(c.name, hosts[c.key], len(marks.get(c.key, ())), sum(marks.get(c.key, ())))
                   for c in self.registry.all_sites() if c.enabled],
            routes={c.name: self.proxies.route(c.key) for c in self.registry.all_sites()},
            unfinished=sum(t._submitted for t in self.dl.tasks),
            failed=[tr("{title}（{reason}）", title=t.title, reason=t.text()) for t in self.dl.tasks if t.state in ended and not t._submitted],
            held=[title for title, *_ in self._held_books()],
            ai_on=self._ai_on(), ai_open=self.ai.is_open, waiting=len(self.desk.waiting()))

    # ---------- 換網站 ----------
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

    def _siteless(self) -> list[dict]:
        """不知道是哪個網站的；找過但沒有的、使用者說不用了的不算。"""
        skip = set(self._settings.get("match_skipped", []))
        return [r for r in self.shelf.all() if not r.get("url") and record_id(r) not in skip]

    def _skip_matching(self, recs: list[dict] | None = None) -> None:
        here = {record_id(r) for r in self.shelf.all()}
        skip = set(self._settings.get("match_skipped", [])) & here
        self._settings["match_skipped"] = sorted(skip | {record_id(r) for r in (self._siteless() if recs is None else recs)})
        self._save_settings()
        self._refresh_match_bar()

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
        self._tell("已換好 {n} 部的來源", undo, n=len(backs))
        return undo

    def _split_task(self, old, offer, moved: list, left: list) -> list:
        """還沒抓完的話：新網站有的去新網站抓，沒有的留在原本的網站。"""
        parts = [(offer.cfg, moved), (old.cfg, left)]
        if moved:
            self._log(tr("《{title}》剩下的 {n} 話改到 {site} 抓", title=old.title, n=len(moved), site=offer.cfg.name))
        return [DownloadTask(cfg=cfg, title=old.title, chapters=chapters, out_dir=old.out_dir, source_url=offer.url)
                for cfg, chapters in parts if chapters]

    # ---------- 共用 ----------
    def _log(self, msg: str):
        """
        執行緒安全的日誌入口——任何執行緒都可以呼叫（主執行緒、解析執行緒、下載 worker、plugin）。

        1. 寫檔案：Python logging 本身有鎖，可在呼叫端執行緒直接寫，當機也留得住。
        2. 畫面：絕不在這裡直接碰 log_box；一律 emit 給住在主執行緒的橋接物件，
           由 Qt 排隊交給主執行緒的 _append_log_box 去 appendPlainText。
        """
        try:
            from core.applog import get_logger
            get_logger().info(msg)
        except Exception:  # noqa: BLE001
            pass
        bridge = getattr(self, "_log_bridge", None)
        if bridge is None:
            return
        try:
            bridge.line.emit(msg)
        except RuntimeError:
            # 視窗已關閉、C++ 物件已釋放（例如關窗時 worker 還在收尾）：檔案日誌已寫，忽略即可
            pass

    def _keep_until_done(self, thread: QThread) -> None:
        """視窗已經不要結果了，但執行緒還卡在等網站：留著參考等它自己結束，中途銷毀 Qt 會直接 abort。"""
        self._leftovers = [t for t in self._leftovers if not t.isFinished()] + [thread]
