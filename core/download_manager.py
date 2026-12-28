"""
download_manager.py — 任務佇列式下載管理器

從原本「射後不理的 QThreadPool」升級為「有身分、有狀態、可觀測、可控」的
任務佇列。每個 DownloadTask 代表一整部漫畫的一批章節，有唯一 id 與狀態，
GUI 的「下載任務」分頁即讀取這個佇列。

狀態機：queued → running → done / partial / error / stopped
支援：加入、開始、停止、調序、清除、即時進度回報、章內續傳（只補缺的圖）。
章節齊不齊由 chapter_store 判斷；有任何一章沒齊，任務會停在「部分完成」，
再按一次「全部開始」就只補沒齊的部分。網站本來就缺的圖（一直回 404）會另外記下來，不算沒齊。

對網站溫和（v18）：同一個網站的任務共用一個 SiteGate（總上限、忙線時整站暫停）；
話與話之間休息幾秒由設定決定；連續 GIVE_UP_AFTER 話因為網站有狀況而失敗，任務就先停下來。
一話抓失敗時會先看是不是自己的網路斷了（net.py）；是的話原地等，回來就從這一話接著抓，不算網站的錯。
"""

from __future__ import annotations

import gc
import itertools
import math
import queue
import re
import shutil
import threading
import time
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from enum import Enum
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from . import chapter_store, net
from .chapters import chapter_key, looks_huge, match
from .http_gateway import MAX_HOLD, Cancelled, HttpGateway, SiteBusy, SiteGate
from .i18n import tr
from .parser_engine import (
    AGE,
    WHY,
    NeedsAge,
    comic_of,
    count_images,
    get_chapter_downloader,
    needs_count_first,
    needs_postprocess,
    parse_chapter_list,
    postprocess_image,
    resolve_images_with_meta,
    typo_urls,
)
from .planner import Lane, Pace, Rate, estimate, pick_next
from .proxy import FOLLOW, ProxyTrouble
from .site_registry import SiteConfig
from .trash import to_trash


class TaskState(str, Enum):
    QUEUED = "排隊中"
    RUNNING = "下載中"
    DONE = "已完成"
    PARTIAL = "部分完成"
    ERROR = "錯誤"
    STOPPED = "已停止"


_id_counter = itertools.count(1)


@dataclass(eq=False)          # 每個任務都是獨立的，內容一樣也不是同一個
class DownloadTask:
    cfg: SiteConfig
    title: str
    chapters: list
    out_dir: Path
    task_id: int = field(default_factory=lambda: next(_id_counter))
    state: TaskState = TaskState.QUEUED
    done_chapters: int = 0         # 處理過幾話（含沒抓齊的）
    ok_chapters: int = 0           # 其中確認抓齊的
    total_chapters: int = 0
    cur_chapter_title: str = ""
    cur_done: int = 0
    cur_total: int = 0
    message: str = ""              # 中文原文，顯示時才翻譯，切換語言後才會跟著變
    message_args: dict = field(default_factory=dict)
    source_url: str = ""           # 漫畫主頁網址（畫面用來找封面）
    why: dict = field(default_factory=dict)     # 沒抓齊的話 → 原因（給人看的一句話）
    todo: int = 0                  # 這一趟還有幾話真的要抓；已經抓好、會跳過的不算
    fetched: int = 0               # 這一趟抓好幾話
    had: int = 0                   # 本來就抓好的
    timed: int = 0                 # 其中整話都是這一趟抓的，才拿來算平均
    spent: float = 0.0             # 那幾話一共花幾秒，不含話與話之間的休息
    created: str = field(default_factory=lambda: time.strftime("%H:%M:%S"))
    _cancel: threading.Event = field(default_factory=threading.Event)   # 設定後，連重試等待都會中斷
    _claimed: bool = False         # 已經有執行緒在跑
    _submitted: bool = False       # 已交給執行緒池、尚未跑完（防止同一任務被重複啟動）

    def __post_init__(self):
        self.total_chapters = len(self.chapters)

    @property
    def left(self) -> int:
        """大約還有幾話要抓。"""
        if self.state == TaskState.DONE:
            return 0
        return max(0, self.total_chapters - (self.done_chapters if self.state == TaskState.RUNNING else self.ok_chapters))

    def say(self, message: str = "", /, **args) -> None:
        self.message_args, self.message = args, message

    def text(self) -> str:
        """目前語言的說明文字。"""
        return tr(self.message, **self.message_args)


def group_of(t: DownloadTask) -> str:
    """任務放哪一區："run" 正在抓／"wait" 排隊中／"end" 已結束。"""
    if t.state == TaskState.RUNNING:
        return "run"
    return "wait" if t._submitted or t.state == TaskState.QUEUED else "end"


class _Signals(QObject):
    task_updated = Signal(int)     # task_id（狀態或進度變動）
    task_list_changed = Signal()   # 佇列增刪/調序
    chapter_ready = Signal(str)    # 有一話剛抓齊（資料夾）
    all_ended = Signal(list)       # 清單上要抓的都結束了；這一批結束的任務
    log = Signal(str)


MAX_IMAGE_WORKERS = 16        # 每話同時抓圖的上限（設定頁的最大值也用這個）
MAX_LOOKUP_WORKERS = 8        # 同時查圖片網址的上限
MAX_COMICS = 4                # 一個網站同時最多抓幾部
MAX_TOTAL = 8                 # 全部網站加起來，同時最多抓幾部（可以設的最大值；0 是不限）
MAX_REST = 60                 # 每話之間最多休息幾秒
MAX_CHECKS = 5                # 檢查新話、重掃來源時，一個網站最多幾部一起
GIVE_UP_AFTER = 3             # 連續幾話因為網站有狀況而失敗，就先停下來
IMAGE_GIVE_UP = 5             # 一話裡連續幾張抓失敗（中間沒有任何一張成功），這話就先放棄
GONE_GIVE_UP = 10             # 同上，但是網站說沒有這張圖（404）
SMOOTH = 5                    # 降速之後，連續幾話都順利就加回一點
RESET_EVERY = 100             # 抓幾話換一批新的連線；每換一次，下一話就要重新連，會慢 1 秒左右


@dataclass(frozen=True)
class SiteSpeed:
    """一個站台的速度設定。"""
    comics: int = 1               # 同時抓幾部漫畫；不同網站各算各的，會一起跑
    images: int = 4               # 同時抓幾張圖（整個網站合計，不管同時下載幾部）
    lookups: int = 3              # 同時查幾個圖片網址（同上；只有支援的 plugin 會用到）
    rest: int = 2                 # 下載完一話，休息幾秒再下載下一話；0 = 不休息
    checks: int = 3               # 檢查新話、重掃來源：一次幾部
    check_rest: int = 1           # 同上：每部之間隔幾秒

    def clamped(self) -> SiteSpeed:
        return SiteSpeed(max(1, min(MAX_COMICS, int(self.comics))),
                         max(1, min(MAX_IMAGE_WORKERS, int(self.images))),
                         max(1, min(MAX_LOOKUP_WORKERS, int(self.lookups))),
                         max(0, min(MAX_REST, int(self.rest))),
                         max(1, min(MAX_CHECKS, int(self.checks))),
                         max(1, min(MAX_REST, int(self.check_rest))))

    def changed(self, saved) -> SiteSpeed:
        """換上設定檔裡寫的那幾項，沒寫的、看不懂的照原本。"""
        saved = saved if isinstance(saved, dict) else {}
        return replace(self, **{k: saved[k] for k in asdict(self) if type(saved.get(k)) in (int, float)}).clamped()


class _ImagePool:
    """
    一個任務專用的「同時抓圖」執行緒池。

    requests.Session 不能跨執行緒共用，所以每條抓圖執行緒借用一個獨立的 gateway，
    用完歸還。畫面訊號不在這裡發，一律由任務執行緒統一處理。
    """

    def __init__(self, gw: HttpGateway):
        self._executor = ThreadPoolExecutor(MAX_IMAGE_WORKERS, thread_name_prefix="抓圖")
        self._all = [HttpGateway(gw.policy, logger=gw.log, cancel=gw.cancel, gate=gw.gate) for _ in range(MAX_IMAGE_WORKERS)]
        # 後進先出：剛用完的連線馬上再用。若先進先出，同時抓 4 張也會輪流開到 16 條連線
        self._idle: queue.LifoQueue = queue.LifoQueue()
        for g in self._all:
            self._idle.put(g)

    def submit(self, fn, *args) -> Future:
        def job():
            gw = self._idle.get()
            try:
                return fn(gw, *args)
            finally:
                self._idle.put(gw)
        return self._executor.submit(job)

    def retries(self) -> int:
        return sum(g.retries() for g in self._all)

    def reset_sessions(self) -> None:
        """只在沒有圖正在下載時呼叫（章與章之間）。"""
        for g in self._all:
            g.reset_session()

    def close(self) -> None:
        self._executor.shutdown(wait=True, cancel_futures=True)
        for g in self._all:
            g.session.close()


def _is_done(chapter, folder: Path) -> bool:
    """已經抓好、這次會跳過。指定要換成別的網站重抓的不算。"""
    return chapter_store.is_complete(folder) and not (chapter.redo and not chapter_store.from_same_page(folder, chapter.url))


def _summary(t: DownloadTask, seconds: float, retries: int, paused: float) -> str:
    """任務結束時寫進日誌的一行，半夜自己抓的隔天看得懂。沒發生的不寫；平均只算整話都是這次抓的。"""
    out = [tr("抓 {n} 話", n=t.fetched)]
    if t.had:
        out.append(tr("本來就有 {n} 話", n=t.had))
    if (short := t.done_chapters - t.ok_chapters) > 0:
        out.append(tr("沒抓齊 {n} 話", n=short))
    out.append(tr("共 {n} 秒", n=f"{seconds:.0f}"))
    if t.timed:
        out.append(tr("抓一話平均 {n} 秒", n=f"{t.spent / t.timed:.1f}"))
    if retries:
        out.append(tr("重試 {n} 次", n=retries))
    if paused >= 1:
        out.append(tr("整站暫停 {n} 秒", n=f"{paused:.0f}"))
    return tr("、").join(out)


class _TaskRunner(QRunnable):
    def __init__(self, gw: HttpGateway, task: DownloadTask, signals: _Signals, speed=SiteSpeed,
                 gate: SiteGate | None = None, learn=lambda seconds, images: None):
        super().__init__()
        self._learn = learn                      # 回報抓一話花了幾秒、幾張圖，估時間和評價快慢用
        self._speed = speed                      # 函式：每章開始時讀這個站的最新設定
        self._image_limit = MAX_IMAGE_WORKERS    # 網站吃不消時會自動調低，見 _recover()
        self._smooth = 0                         # 連續幾話順利
        # 每個 task worker 用自己獨立的 HttpGateway（獨立 session）。
        # requests.Session 非執行緒安全，多個並發 worker 共用同一個會 race
        # 而導致底層無聲崩潰。用同樣的 policy 複製一份，彼此隔離。
        # 注意：gw.log 會在本 worker 執行緒被呼叫（plugin 每章都會 log），
        # 因此它必須執行緒安全（見 HttpGateway.__init__ 的 logger 契約）。
        self.gate = gate or SiteGate(lambda _kind: MAX_IMAGE_WORKERS)
        self.gw = HttpGateway(gw.policy, logger=gw.log, cancel=task._cancel, gate=self.gate)
        self.task = task
        self.signals = signals

    # ---------- 任務層 ----------
    def run(self) -> None:
        from core.applog import get_logger, memory_text
        self.log = log = get_logger()
        self._last_said = ""
        self._last_emit = 0.0
        self._memory_text = memory_text
        t = self.task
        t.state = TaskState.RUNNING
        t.say()
        t.done_chapters = t.ok_chapters = 0        # 重新開始時從頭數，否則會變成 15/10
        t.todo = t.fetched = t.had = t.timed = 0
        t.spent = 0.0
        t.why = {}
        self._progress(force=True)
        started, paused = time.monotonic(), self.gate.paused()
        log.info("任務開始: 《%s》 %d 章", t.title, t.total_chapters)

        incomplete: list[str] = []
        gaps: list[str] = []       # 網站本來就缺圖的章節
        skipped: list[str] = []    # 網站打錯號碼、其實沒有的章節
        used: set[Path] = set()    # 本次任務已分配出去的資料夾
        index = chapter_store.FolderIndex(t.out_dir)
        online = 0                 # 有連網處理的章數，用來決定何時重置 session
        self.images = _ImagePool(self.gw)
        try:
            t.todo = self._count_todo(index)
            for chapter in t.chapters:
                self._check_stop()
                t.cur_chapter_title = chapter.title
                t.cur_done = t.cur_total = 0
                folder = chapter_store.pick_folder(
                    t.out_dir, chapter_store.safe_name(chapter.title), chapter.url, used, index)

                if _is_done(chapter, folder):
                    self._say("跳過已下載: {title}", title=chapter.title)
                    t.had += 1
                    ok = True
                else:
                    if online:
                        self._rest(chapter)
                    moved, before = 0, self._signs()
                    while True:
                        route = self.gate.route()
                        troubles, limits = self.gate.troubles, (self._image_limit, self.gw.lookup_limit)
                        ok = self._try_chapter(chapter, folder)
                        if not ok and moved < 3 and not route.same(self.gate.route()):
                            moved += 1                  # 抓到一半換了代理：圖片網址可能只給原本那條路用，整話重拿
                            self._say("{title}: 中途換了代理，圖片網址重新拿一次", title=chapter.title)
                            self._fresh(limits)
                            continue
                        if ok or self.gate.troubles == troubles or self.gate.route().online():
                            break
                        self._wait_for_net(limits)
                    if ok:
                        self.signals.chapter_ready.emit(str(folder))
                    if not ok and self.gate.troubles == troubles and self._is_typo(chapter, folder):
                        skipped.append(chapter.title)
                        self._say("{title}: 網站的清單打錯號碼，沒有這一話，跳過", title=chapter.title)
                    elif not ok:
                        incomplete.append(chapter.title)
                        t.why[chapter.title] = self._last_said
                    self._judge_site(ok, troubles)
                    self._recover(ok and self._signs() == before)
                    t.todo = max(0, t.todo - 1)
                    online += 1
                    # 每章強制回收；偶爾重置 session，避免長任務記憶體累積
                    gc.collect()
                    if online % RESET_EVERY == 0:
                        self.gw.reset_session()
                        self.images.reset_sessions()
                        log.info("已重置連線 session（已連網處理 %d 章，釋放累積資源）", online)

                lost = chapter_store.site_missing(folder) if ok else []
                if lost:
                    gaps.append((chapter.title, _brief(lost)))
                t.done_chapters += 1
                t.ok_chapters += bool(ok) or chapter.title in skipped
                self._progress(force=True)

            if gaps:
                self._say("《{title}》網站本身缺圖: {gaps}", title=t.title, gaps=tr("；").join(
                    tr("{title} 第 {pages} 張", title=name, pages=pages) for name, pages in gaps))
            if incomplete:
                t.state = TaskState.PARTIAL
                t.say("{n} 章未確認齊全，按「全部開始」可再補", n=len(incomplete))
                self._say("《{title}》未確認齊全的章節: {names}", title=t.title, names=incomplete)
            else:
                t.state = TaskState.DONE
                if skipped:
                    t.say("完成；網站打錯號碼、沒有這一話，已跳過：{names}", names=_brief(skipped))
                elif gaps:
                    t.say("完成；有 {n} 話網站本身缺圖（{title} 第 {pages} 張）" if len(gaps) == 1
                          else "完成；有 {n} 話網站本身缺圖（{title} 第 {pages} 張…）",
                          n=len(gaps), title=gaps[0][0], pages=gaps[0][1])
                else:
                    t.say("完成，全部章節已確認齊全")
        except _Stopped:
            t.state = TaskState.STOPPED
            t.say("使用者停止")
        except _SiteTrouble as trouble:
            t.state = TaskState.PARTIAL
            t.say(trouble.message, **trouble.args_)
            self._say("《{title}》先停下來：{reason}", title=t.title, reason=t.text())
        except Exception as exc:        # 終極防線：任何漏網例外都寫 log，不讓程式死
            log.exception("任務崩潰: 《%s》", t.title)
            t.state = TaskState.ERROR
            t.say(str(exc))
        finally:
            self.images.close()
            self.gw.close()
            t._submitted = t._claimed = False
            t.todo = 0
            log.info("任務結束: 《%s》 狀態=%s；%s", t.title, t.state.value,
                     _summary(t, time.monotonic() - started, self.gw.retries() + self.images.retries(), self.gate.paused() - paused))
            try:
                self._progress(force=True)
            except Exception:  # noqa: BLE001
                pass

    def _count_todo(self, index) -> int:
        """真的要抓的有幾話。只看硬碟，很快；沒有先扣掉已經抓好的，剩下的時間會估得太久。"""
        t, used, n = self.task, set(), 0
        for c in t.chapters:
            self._check_stop()
            n += not _is_done(c, chapter_store.pick_folder(t.out_dir, chapter_store.safe_name(c.title), c.url, used, index))
        return n

    def _try_chapter(self, chapter, folder: Path) -> bool:
        """單章失敗不拖垮整個任務，回傳有沒有抓齊。"""
        try:
            return self._fetch_chapter(chapter, folder)
        except _Stopped:
            raise
        except Cancelled:
            raise _Stopped from None
        except NeedsAge as why:             # 整部都是，後面的話不用再試
            self._say("X {title}: 失敗 {reason}", title=chapter.title, reason=why)
            self.task.why[chapter.title] = str(why)
            raise _SiteTrouble(WHY[AGE][0]) from None
        except SiteBusy as busy:
            self._say("X {title}: 失敗 {reason}", title=chapter.title, reason=busy)
        except ProxyTrouble as trouble:
            self._say("X {title}: 失敗 {reason}", title=chapter.title, reason=trouble)
            if trouble.long:
                raise _SiteTrouble("代理「{name}」的帳號或密碼太長（最多 127 個英數字），換一組再按「全部開始」", name=trouble.name) from None
            if trouble.auth:
                raise _SiteTrouble("代理「{name}」說帳號或密碼不對，改好再按「全部開始」", name=trouble.name) from None
        except Exception as ce:
            self.log.exception("章節處理失敗: %s", chapter.title)
            self._say("X {title}: 失敗 {reason}", title=chapter.title, reason=ce)
        return False

    def _wait_for_net(self, limits: tuple[int, int]) -> None:
        """自己的網路斷了，或代理沒反應：等它回來。剛才因為連不上而調低的速度也還原。"""
        t, route = self.task, self.gate.route()
        if not route.hopeless and route.settle(t._cancel):         # 換到下一個代理了，不用等
            return self._fresh(limits)
        if route.own:                       # 不會自己改成直接連
            if route.chain and len(route.chain.routes) > 1:
                t.say("排好的 {n} 個代理都沒反應，恢復了會自己接著抓", n=len(route.chain.routes))
            else:
                t.say("代理「{name}」沒反應，恢復了會自己接著抓", name=route.proxy.name)
            self._say("《{title}》代理「{name}」沒反應，先等著", title=t.title, name=route.proxy.name)
        else:
            t.say("網路斷了，回來會自己接著抓")
            self._say("《{title}》網路斷了，先等著", title=t.title)
        self._progress(force=True)
        if not route.wait_back(t._cancel, self.gate.route):
            raise _Stopped
        self._say("《{title}》換了一條路走，接著抓" if not route.same(self.gate.route()) else
                  "《{title}》代理恢復了，接著抓" if route.own else "《{title}》網路回來了，接著抓", title=t.title)
        return self._fresh(limits)

    def _fresh(self, limits: tuple[int, int]) -> None:
        """換了路、或網路回來了：之前的失敗不算數。"""
        t = self.task
        self._image_limit, self.gw.lookup_limit = limits
        self.gate.streak = 0
        self.gw.reset_session()                     # 斷線前的連線多半已經沒用了
        self.images.reset_sessions()
        t.cur_done = t.cur_total = 0
        t.say()
        self._progress(force=True)

    def _is_typo(self, chapter, folder: Path) -> bool:
        """
        這一話抓不到，是不是因為網站的清單把號碼打錯了（例如第 329 話後面接「第12319話」）。
        號碼大得離譜、一張圖都沒有的才問，再讀一次整份清單確認；不確定就當成沒抓齊，不要亂跳過。
        """
        if not looks_huge(chapter.title) or chapter_store.local_images(folder):
            return False
        t = self.task
        try:
            page = t.source_url if t.cfg.matches(t.source_url) else comic_of(self.gw, t.cfg, chapter.url)
            return bool(page) and chapter.url in typo_urls(parse_chapter_list(self.gw, t.cfg, page).chapters)
        except Cancelled:
            raise _Stopped from None
        except Exception:  # noqa: BLE001  讀不到清單就不判斷
            return False

    # ---------- 對網站溫和 ----------
    def _rest(self, chapter) -> None:
        """話與話之間休息。秒數每次重讀，下載途中改設定也算數。"""
        seconds = max(self._speed().rest, math.ceil(self.gate.page_wait()))     # 網站規定要隔更久的，照網站的
        if seconds <= 0:
            return
        t = self.task
        t.say("休息 {n} 秒，接著下載 {title}", n=seconds, title=chapter.title)
        self._progress(force=True)
        if t._cancel.wait(seconds):
            raise _Stopped
        t.say()

    def _show_hold(self) -> None:
        """網站要求暫停時，在任務卡上說明為什麼停著不動。"""
        t, left = self.task, self.gate.hold_left()
        if left > 3 and not t.message:
            t.say("網站忙線，約 {n} 秒後繼續", n=round(left))
            self._progress(force=True)
        elif left <= 0 and t.message:
            t.say()
            self._progress(force=True)

    def _judge_site(self, ok: bool, troubles_before: int) -> None:
        """
        一話處理完後，看看網站是不是有狀況，需要就停下整個任務。
        只算「連不上、忙線、被擋」；網站少放一話這類問題不算，後面的話照常下載。
        """
        gate = self.gate
        if ok:
            gate.streak = 0
        elif gate.troubles > troubles_before:
            gate.streak += 1
        if gate.hold_left() > MAX_HOLD:
            raise _SiteTrouble("網站要求等 {n} 分鐘，時間到再繼續", n=int(gate.hold_left() // 60) + 1)
        if gate.streak >= GIVE_UP_AFTER:
            raise _SiteTrouble("連續 {n} 話失敗，網站可能忙線或擋下載，晚點再繼續", n=gate.streak)

    def _signs(self) -> tuple:
        """這些只要有一個變了，就是中間出過狀況：抓不到、網站喊忙、被降速。"""
        return self.gate.troubles, self.gate.refused, self._image_limit, self.gw.lookup_limit

    def _recover(self, smooth: bool) -> None:
        """降速之後慢慢加回來：連續 SMOOTH 話都順利才加 1，又出狀況就重新數。最多到使用者設定的數量。"""
        self._smooth = self._smooth + 1 if smooth else 0
        if self._smooth < SMOOTH:
            return
        self._smooth = 0
        if self._image_limit < (top := self._speed().images):
            self._image_limit += 1
            self._say("連續 {n} 話順利，之後每話同時抓 {images} 張（最多 {top} 張）", n=SMOOTH, images=self._image_limit, top=top)
        if self.gw.lookup_limit < self._speed().lookups:
            self.gw.lookup_limit += 1

    # ---------- 章節層 ----------
    def _fetch_chapter(self, chapter, folder: Path) -> bool:
        """資料夾裡是別的網站的圖、或都是同一張圖時，先抓到旁邊，抓齊了才換掉；沒抓齊就兩邊都留著，下次接著抓。"""
        work = chapter_store.work_folder(folder, chapter.url)
        if work == folder:
            return self._process(chapter, folder)
        if not chapter_store.is_complete(work) and not self._process(chapter, work):
            if chapter_store.repeated(work):            # 重抓的也是同一張圖：接著抓沒有用，下次從頭來
                shutil.rmtree(work, ignore_errors=True)
            return False
        same = chapter_store.repeated(folder)
        chapter_store.put_in_place(work, folder, self._discard)
        self._say("{title}: 重抓好了，舊的在資源回收筒" if same else "{title}: 已換成新網站的版本，舊的在資源回收筒", title=chapter.title)
        return True

    def _discard(self, folder: Path) -> None:
        if to_trash(folder):
            return
        n = 1                                   # 丟不進回收筒（例如隨身碟）：改名留著，不直接刪
        while (kept := folder.with_name(f"{folder.name} old{n if n > 1 else ''}")).exists():
            n += 1
        folder.rename(kept)

    def _process(self, chapter, folder: Path) -> bool:
        """處理一個還沒確認齊全的章節。回傳是否已確認齊全。"""
        t, title = self.task, chapter.title

        delegate = get_chapter_downloader(t.cfg)
        if delegate is not None:
            self._say("委派下載: {title}", title=title)
            ok = bool(delegate(self.gw, t.cfg, chapter.url, folder))
            if ok and folder.is_dir():
                have = chapter_store.local_images(folder)
                chapter_store.mark_complete(folder, max(have, default=0), chapter.url)
                t.fetched += 1
            elif not ok:
                self._say("X {title}: 委派下載失敗", title=title)
            return ok

        have, cut = chapter_store.scan(folder)       # cut：只下載到一半的壞圖，要重抓
        if (have or cut) and needs_count_first(t.cfg):
            # 較舊的 plugin：先問「應有幾張」，齊了就不必重新解析
            expected = count_images(self.gw, t.cfg, chapter.url)
            if not expected:
                self._say("! {title}: 網站沒給張數，無法核對（保留現有 {n} 張）", title=title, n=len(have | cut))
                return False
            if self._already_whole(chapter, folder, have, expected):
                return True
            self._check_stop()

        self._say("解析章節圖片: {title}", title=title)
        speed = self._speed()
        self.gw.lookup_workers = min(speed.lookups, self.gw.lookup_limit)
        started = time.monotonic()
        images = resolve_images_with_meta(self.gw, t.cfg, chapter.url, have)
        lookup_seconds = time.monotonic() - started
        self._check_stop()
        expected = images.expected or len(images)
        if not images:
            if have or cut:
                self._say("! {title}: 網站沒給張數，無法核對（保留現有 {n} 張）", title=title, n=len(have | cut))
            else:
                self._say("X {title}: 未解析到圖片", title=title)
            return False
        if have or cut:
            if self._already_whole(chapter, folder, have, expected):
                return True
            self._say("發現缺圖: {title} 應有 {total} 張，缺 {n} 張，開始補齊", title=title, total=expected,
                      n=len(chapter_store.missing_pages(have, expected)))

        t.cur_total = expected
        t.cur_done = len(have)
        chapter_store.begin(folder, chapter.url)
        need_pp = needs_postprocess(t.cfg)
        todo = [(idx, img_url, meta) for idx, (img_url, meta) in enumerate(images, 1)
                if img_url and idx not in have]
        workers = max(1, min(speed.images, self._image_limit))
        started = time.monotonic()
        failed, gone, gave_up = self._fetch_all(chapter, folder, todo, need_pp, workers)
        if (failed or gone) and workers > 1 and not gave_up:      # 整話都抓不到就別再敲門
            if failed:
                # 可能是同時抓太多被網站擋：之後減半，並把失敗的慢慢一張張補
                self._image_limit = max(1, workers // 2)
                self._say("{title}: {failed} 張失敗，改為逐張補抓；之後每話同時抓 {images} 張",
                          title=title, failed=len(failed), images=self._image_limit)
            # 404 是網站沒有這張圖，跟抓太快無關，所以只再確認一次，不降速
            failed, gone, _ = self._fetch_all(chapter, folder, failed + gone, need_pp, 1)
        lost = {item[0] for item in failed + gone}
        fetched = len(todo) - len(lost)
        seconds = time.monotonic() - started

        # 以硬碟上實際有的檔案為準，不靠計數器推算。這次剛抓到、但看起來只有一半的，
        # 下載時已確認過網站上的原檔就是那樣（見 HttpGateway.download_to_file），照樣算有
        whole, cut = chapter_store.scan(folder)
        got = whole | (cut & {item[0] for item in todo} - lost)
        missing = chapter_store.missing_pages(got, expected)
        gone_pages = {item[0] for item in gone}
        # 只缺一兩張才相信是網站缺圖；大量 404 多半是網址過期或網站改版，不能當作完成
        site_lost = missing if got and set(missing) <= gone_pages and len(missing) <= max(1, expected // 10) else []
        if missing and not site_lost:
            self._say("X {title}: 還缺 {n}/{total} 張（第 {pages} 張）", title=title, n=len(missing), total=expected,
                      pages=_brief(missing))
            return False
        if same := chapter_store.repeated(folder):
            self._say("X {title}: {total} 張裡有 {n} 張是同一張圖，不算抓齊。晚點再抓，或換一個網站", title=title, n=same, total=len(got))
            return False
        if site_lost:
            self._say("! {title}: 網站上沒有第 {pages} 張，其餘 {n} 張齊全", title=title, pages=_brief(site_lost), n=len(got))
        chapter_store.mark_complete(folder, expected, chapter.url, site_lost)
        t.fetched += 1
        if fetched == expected:                 # 只補幾張的不算，才知道抓一整話要多久
            t.timed += 1
            t.spent += lookup_seconds + seconds
            self._learn(lookup_seconds + seconds, expected)
        self.log.info("章節完成: %s（%d 張，查網址 %.1f 秒，下載 %d 張 %.1f 秒，同時 %d 張）(%d/%d) 記憶體=%s",
                      title, expected, lookup_seconds, fetched, seconds, workers, t.done_chapters + 1, t.total_chapters,
                      self._memory_text())
        return True

    def _already_whole(self, chapter, folder: Path, have: set[int], expected: int) -> bool:
        """舊資料夾的圖其實都在：補上完成標記就好，不用下載。"""
        if chapter_store.missing_pages(have, expected) or chapter_store.repeated(folder):
            return False
        chapter_store.mark_complete(folder, expected, chapter.url)
        self.task.had += 1
        self._say("核對完整: {title}（{n} 張）", title=chapter.title, n=expected)
        return True

    # ---------- 圖片 ----------
    def _fetch_all(self, chapter, folder, todo: list, need_pp: bool, workers: int) -> tuple[list, list, bool]:
        """
        同時抓 workers 張，回傳（失敗的項目, 網站上沒有的項目, 是否中途放棄）。
        按停止時不再發新的，等手上的收完就結束。連續好幾張都失敗也一樣：
        網站大概掛了，剩下的不再送出，直接算失敗。
        """
        waiting = iter(todo)
        running: dict[Future, tuple] = {}
        failed: list = []
        gone: list = []
        bad_row = gone_row = 0          # 連續幾張失敗／幾張 404，有一張成功就歸零
        gave_up = False
        try:
            while True:
                while not gave_up and len(running) < workers and (item := next(waiting, None)):
                    self._check_stop()
                    running[self.images.submit(self._fetch_image, chapter, folder, *item, need_pp)] = item
                if not running:
                    return failed + list(waiting), gone, gave_up
                done, _ = wait(running, timeout=0.3, return_when=FIRST_COMPLETED)
                self._check_stop()
                self._show_hold()
                for f in done:
                    item = running.pop(f)
                    if f.exception() is None:
                        bad_row = gone_row = 0
                        self.task.cur_done += 1
                        self._progress()
                    else:                       # 單張失敗不中斷整章
                        if isinstance(f.exception(), _ImageGone):
                            gone.append(item)
                            gone_row += 1
                        else:
                            failed.append(item)
                            bad_row += 1
                        self.log.warning("單張下載失敗 %s 第%d張: %s", chapter.title, item[0], f.exception())
                        self._say("! {title} 第{page}張失敗: {reason}", title=chapter.title, page=item[0], reason=f.exception())
                if not gave_up and (bad_row >= IMAGE_GIVE_UP or gone_row >= GONE_GIVE_UP):
                    gave_up = True
                    self._say("{title}: 連續 {n} 張都抓不到，這話先放棄", title=chapter.title, n=max(bad_row, gone_row))
        finally:
            for f in running:
                f.cancel()
            wait(running)                       # 離開前確定沒有人還在寫這個資料夾

    def _fetch_image(self, gw, chapter, folder, idx, img_url, meta, need_pp) -> None:
        """在抓圖執行緒執行：下載一張圖到 folder，失敗一律丟例外。"""
        t = self.task
        dest = folder / f"{idx:03d}{_guess_ext(img_url, '')}"
        desc = tr("{title} 第{page}張", title=chapter.title, page=idx)
        if not need_pp:
            # 無後處理（如 DM5）：串流下載直接寫檔，記憶體佔用極小
            code = gw.download_to_file(
                img_url, dest, overrides=t.cfg.http, referer=chapter.url, description=desc)
            _raise_for(code)
            return
        # 需要後處理（切片重組等）：取完整 bytes，處理後寫檔，用完即釋放
        resp = gw.get(img_url, overrides=t.cfg.http, referer=chapter.url, description=desc, kind="image")
        try:
            _raise_for(resp.status_code)
            data = resp.content
        finally:
            resp.close()  # 明確釋放連線
        try:
            data = postprocess_image(t.cfg, meta, data)
        except Exception as pe:  # noqa: BLE001
            self._say("! {what}後處理失敗，存原圖: {reason}", what=desc, reason=pe)
        tmp = Path(str(dest) + ".part")
        tmp.write_bytes(data)
        tmp.replace(dest)

    # ---------- 小工具 ----------
    def _say(self, text: str, /, **args) -> None:
        self._last_said = tr(text, **args)
        self.signals.log.emit(self._last_said)

    def _check_stop(self) -> None:
        if self.task._cancel.is_set():
            raise _Stopped

    def _progress(self, force: bool = False) -> None:
        """進度訊號節流：避免每張圖都 emit，塞爆主執行緒事件佇列。"""
        now = time.monotonic()
        if force or now - self._last_emit >= 0.25:
            self._last_emit = now
            self.signals.task_updated.emit(self.task.task_id)


class _Worker(QRunnable):
    """跑一個任務；跑完後讓下一個接上。"""

    def __init__(self, manager: DownloadManager, runner: _TaskRunner):
        super().__init__()
        self.manager, self.runner = manager, runner

    def run(self) -> None:
        try:
            self.runner.run()
        finally:
            self.manager._finished(self.runner.task)


class _Stopped(Exception):
    """使用者按了停止。"""


class _SiteTrouble(Exception):
    """網站有狀況，整個任務先停下來。message 是中文原文，顯示時才翻譯。"""

    def __init__(self, message: str, **args):
        super().__init__(message)
        self.message, self.args_ = message, args


class _ImageGone(OSError):
    """網站明確說沒有這張圖。"""


def _raise_for(code: int) -> None:
    if code in (404, 410):
        raise _ImageGone(tr("網站上沒有這張圖（HTTP {code}）", code=code))
    if code != 200:
        raise OSError(f"HTTP {code}")


def _brief(pages: list[int]) -> list:
    """最多列 10 頁；tr() 會用當時的語言接成「3、5」或「3, 5」。"""
    return pages[:10] + ["…"] * (len(pages) > 10)


def _guess_ext(url: str, content_type: str) -> str:
    path, _, rest = url.lower().partition("?")
    for part in (path, rest):               # 看最後一個：漫畫櫃的 1.jpg.webp 是 WebP
        if found := re.findall(r"\.(?:jpe?g|png|webp|gif)\b", part):
            return found[-1]
    if "png" in content_type:
        return ".png"
    if "webp" in content_type:
        return ".webp"
    if "gif" in content_type:
        return ".gif"
    return ".jpg"


def _clash(new: DownloadTask, running: DownloadTask) -> bool:
    """
    會不會寫到同一話的資料夾，要等它抓完。同一部漫畫有一部分換了網站時，兩邊抓的是不同的話，可以一起抓；
    同一個網站的、正在收尾的、有任何一話看起來一樣的，都等。
    """
    if new.out_dir != running.out_dir:
        return False
    if new.cfg.key == running.cfg.key or running._cancel.is_set():
        return True
    mine, theirs = [c.title for c in new.chapters], [c.title for c in running.chapters]
    return bool(set(map(chapter_key, mine)) & set(map(chapter_key, theirs)) or match(mine, theirs, new.title))


class DownloadManager(QObject):
    """
    排程：一個網站一條隊伍，各有各的位子（SiteSpeed.comics）、休息和閘門，互不等待。
    哪個網站慢、忙線或停下來，都不會影響別的網站；同一條隊伍裡照清單順序，使用者可以上移、下移。
    唯一會讓網站搶位子的是 total（全部加起來最多幾部），預設不限，使用者自己設了才有。
    """

    def __init__(self, gw: HttpGateway):
        super().__init__()
        self.gw = gw
        self.signals = _Signals()
        # 用獨立執行緒池，不共用 Qt 全域池（避免與其他元件搶執行緒、狀態混亂）。
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(64)                 # 幾個一起跑由 _dispatch() 決定
        self.tasks: list = []
        self._running: list = []                        # 正在跑的；從清單移除了但還在收尾的也算
        self._claim_lock = threading.Lock()             # 下載執行緒會看 tasks 決定下一部，改清單時也要拿著
        self.default_speed = SiteSpeed()                # 沒有個別設定的站用這個
        self.site_speed: dict[str, SiteSpeed] = {}      # 站台代號 → 個別設定
        self._gates: dict[str, SiteGate] = {}           # 站台代號 → 這個網站共用的閘門
        self.page_interval = lambda site_key: 0.0       # 網站規定每頁至少隔幾秒，由主視窗接到站台設定
        self.route_of = lambda site_key: FOLLOW         # 走哪條路（proxy.py），由引擎接到代理設定
        self.total = 0                                  # 全部加起來最多幾部；0 是不限
        self.pace = Pace()
        self._ended: list = []                          # 這一批已經結束的
        self._batch = 0                                 # 大於 0：先不要派，等整批都排進去再一起決定

    def speed_of(self, site_key: str) -> SiteSpeed:
        return self.site_speed.get(site_key) or self.default_speed

    def lane_of(self, site_key: str) -> Lane:
        """這個網站的快慢和位子，估時間用。"""
        speed, page = self.speed_of(site_key), self.page_interval(site_key)
        return Lane(max(self.pace.of(site_key) + speed.rest, page), speed.comics, page > 0)

    def rate_of(self, site_key: str) -> Rate:
        """這個網站快不快，給人和 AI 看的。建議用哪個網站不看這個：全部擠到最快的那個，對它不公平。"""
        return self.pace.rate(site_key, self.page_interval(site_key))

    def all_left(self) -> float | None:
        """清單上正在抓和排隊的，全部抓完大約還要幾秒；說不準的時候回 None。"""
        going = [t for t in self.tasks if t._submitted or t.state == TaskState.RUNNING]
        if net.down.is_set() or any(self.gate_of(t.cfg.key).hold_left() > 3 or not self.pace.known(t.cfg.key) for t in going):
            return None
        return estimate([(t.cfg.key, t.todo or t.left) for t in going], {t.cfg.key: self.lane_of(t.cfg.key) for t in going}, self.total)

    def seconds_left(self, t: DownloadTask) -> float | None:
        """正在抓的這一部大約還要幾秒。說不準的時候回 None，不要亂猜：斷網、網站要我們等、從來沒抓過這個網站。"""
        key = t.cfg.key
        if t.state != TaskState.RUNNING or t.todo <= 0 or net.down.is_set() or self.gate_of(key).hold_left() > 3:
            return None
        if t.timed >= 3:                    # 這一部自己的速度最準：每部一話的張數差很多
            each = t.spent / t.timed
        elif self.pace.known(key):
            each = self.pace.of(key)
        else:
            return None
        part = min(1.0, t.cur_done / t.cur_total) if t.cur_total else 0.0
        return (t.todo - part) * max(each + self.speed_of(key).rest, self.page_interval(key))

    def gate_of(self, site_key: str) -> SiteGate:
        """這個網站的閘門。讀章節、檢查書籤、抓封面也用同一個；會從背景執行緒呼叫，所以用 setdefault。"""
        if site_key not in self._gates:
            def limit(kind: str) -> int:
                speed = self.speed_of(site_key)
                return speed.images if kind == "image" else max(speed.lookups, speed.checks)
            self._gates.setdefault(site_key, SiteGate(limit, lambda: self.page_interval(site_key), lambda: self.route_of(site_key)))
        return self._gates[site_key]

    def add_task(self, cfg: SiteConfig, title: str, chapters: list, out_dir: Path,
                 source_url: str = "") -> DownloadTask:
        task = DownloadTask(cfg=cfg, title=title, chapters=list(chapters), out_dir=out_dir,
                            source_url=source_url)
        with self._claim_lock:
            self.tasks.append(task)
        self.signals.task_list_changed.emit()
        return task

    def start_task(self, task: DownloadTask) -> None:
        if task.state in (TaskState.QUEUED, TaskState.STOPPED, TaskState.ERROR, TaskState.PARTIAL):
            if task._submitted:     # 已在執行緒池排隊，再丟一次會變成兩條執行緒寫同一個資料夾
                return
            gate = self.gate_of(task.cfg.key)
            if not any(t._submitted and t.cfg.key == task.cfg.key for t in self.tasks):
                gate.fresh_start()      # 這個網站目前沒有別的任務在跑
            task._cancel.clear()
            task._submitted = True
            self._dispatch()

    @contextmanager
    def batch(self):
        """一次開始好幾個任務時用。一個一個派的話，前面幾個會先把位子占滿，輪不到其他網站。"""
        with self._claim_lock:
            self._batch += 1
        try:
            yield
        finally:
            with self._claim_lock:
                self._batch -= 1
            self._dispatch()

    def _dispatch(self) -> None:
        """有位子的就開始。加入任務、有任務跑完、改了設定時呼叫；主執行緒和下載執行緒都會用到。"""
        ready = []
        with self._claim_lock:
            if self._batch:
                return
            while not self.total or len(self._running) < self.total:
                waiting = [t for t in self.tasks if t._submitted and not t._claimed
                           and not any(_clash(t, r) for r in self._running)]
                i = pick_next([t.cfg.key for t in waiting], Counter(r.cfg.key for r in self._running),
                              {t.cfg.key: self.lane_of(t.cfg.key) for t in waiting})
                if i is None:
                    break
                waiting[i]._claimed = True
                self._running.append(waiting[i])
                ready.append(waiting[i])
        for t in ready:
            self.pool.start(_Worker(self, _TaskRunner(
                self.gw, t, self.signals, lambda k=t.cfg.key: self.speed_of(k), self.gate_of(t.cfg.key),
                lambda s, n, k=t.cfg.key: self.pace.learn(k, s, n))))

    def _finished(self, task: DownloadTask) -> None:
        with self._claim_lock:
            self._running = [r for r in self._running if r is not task]
            self._ended.append(task)
        self.pace.save()
        self._dispatch()
        self._look_ended()

    def _look_ended(self) -> None:
        """沒有在抓、也沒有在排隊的了，就說一聲。任務抓完、或排隊中的被按停時呼叫。"""
        with self._claim_lock:
            ended = [] if self._running or self._batch or any(t._submitted for t in self.tasks) else self._ended
            if ended:
                self._ended = []
        if ended:
            self.signals.all_ended.emit(ended)

    def set_speed(self, site_key: str, speed: SiteSpeed) -> None:
        self.site_speed[site_key] = speed       # 下一話開始生效
        self._dispatch()                        # 位子變多的話，馬上多跑一部

    def set_total(self, total: int) -> None:
        """0 是不限。調小的話，正在抓的會抓完，之後才照新的數字。"""
        self.total = max(0, min(MAX_TOTAL, int(total)))
        self._dispatch()

    def start_all(self) -> None:
        with self.batch():
            for task in self.tasks:
                self.start_task(task)

    def stop_task(self, task: DownloadTask) -> None:
        task._cancel.set()
        if self._give_up_waiting(task):
            task.state = TaskState.STOPPED
            task.say("使用者停止")
            self.signals.task_updated.emit(task.task_id)
            self._look_ended()

    def _give_up_waiting(self, task: DownloadTask) -> bool:
        """還在排隊的，直接不排了。已經在跑的回 False，讓它自己收尾。"""
        with self._claim_lock:
            if not task._submitted or task._claimed:
                return False
            task._submitted = False
            return True

    def swap_in(self, old: DownloadTask, new: list[DownloadTask], go: bool) -> None:
        """把清單裡的一個任務換成別的，位置不變（換網站時用）。go：換好就開始。"""
        with self._claim_lock:
            if old not in self.tasks:
                return
            i = self.tasks.index(old)
            self.tasks[i:i + 1] = new
        old._cancel.set()
        self._give_up_waiting(old)
        for t in new:
            if go:
                self.start_task(t)
        self.signals.task_list_changed.emit()

    def swap_back(self, old: DownloadTask, new: list[DownloadTask], go: bool) -> None:
        """復原 swap_in()。已經用新網站抓好的話不會再抓。"""
        here = [t for t in new if t in self.tasks]
        if here:
            for t in here[1:]:
                self.remove(t)
            self.swap_in(here[0], [old], go)

    def swap(self, a: DownloadTask, b: DownloadTask) -> None:
        """對調兩個任務的順序；排隊中的話，也就是對調先下載誰。"""
        with self._claim_lock:
            i, j = self.tasks.index(a), self.tasks.index(b)
            self.tasks[i], self.tasks[j] = self.tasks[j], self.tasks[i]
        self.signals.task_list_changed.emit()

    def remove(self, task: DownloadTask) -> None:
        task._cancel.set()
        self._give_up_waiting(task)
        with self._claim_lock:
            here = task in self.tasks
            if here:
                self.tasks.remove(task)
        if here:
            self.signals.task_list_changed.emit()

    def put_back(self, places: list[tuple[int, DownloadTask]]) -> None:
        """復原 remove()：放回原本的位置，先停著，要不要接著抓由使用者決定。"""
        with self._claim_lock:
            for i, task in sorted(places, key=lambda p: p[0]):
                if task not in self.tasks:
                    if task.state in (TaskState.QUEUED, TaskState.RUNNING):
                        task.state = TaskState.STOPPED
                        task.say("使用者停止")
                    self.tasks.insert(i, task)
        self.signals.task_list_changed.emit()

    def clear_finished(self) -> None:
        with self._claim_lock:
            self.tasks = [t for t in self.tasks
                          if t.state not in (TaskState.DONE, TaskState.PARTIAL,
                                             TaskState.STOPPED, TaskState.ERROR)]
        self.signals.task_list_changed.emit()
