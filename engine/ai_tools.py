"""
engine/ai_tools.py — AI 工具真正做事的地方，引擎的一部分

每個 _ai_xxx(args, who) 都在背景執行緒跑：先用 self.ai.ui() 從主執行緒拿資料，再慢慢連網或看硬碟。
要改東西的，最後都交給 self.desk.act()：准不准、要不要先問、記下來，都在那裡決定；
真正動手的是跟按鈕同一套的方法（_enqueue、_grab、_take_off…），兩邊才不會做出不同結果。
回給 AI 的東西要短：先給總數和重點，清單太長就截斷，並說還有幾個。
"""

from __future__ import annotations

import re
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from core import chapter_store, net, safe_json
from core.ai_args import plain
from core.ai_desk import AiDesk, rules, stricter
from core.ai_port import AiPort, ToolError, for_ai
from core.ai_tools import ASK_WAIT, SHELF_MAX
from core.cbz import natural
from core.chapter_store import safe_name
from core.chapters import holes, newest_number, spans
from core.download_manager import TaskState
from core.hanzi import fold
from core.health import check
from core.http_gateway import HttpGateway
from core.i18n import tr
from core.mcp import ALLOW_FILE
from core.parser_engine import can_search, parse_chapter_list, reading_order, typo_urls
from core.search import NOT_ALIKE, ask_site, is_searchable, rank
from core.shelf import record_id

FRESH = 180.0               # 幾秒內問過網站的，直接用上次的答案
SHORT_WAIT = 2.0            # 搜尋時，要等超過這麼久才能問的網站先跳過
TOGETHER = 4                # 一次下載好幾部時，同時問幾個網站
SOME = 40                   # 一份清單最多列幾個話名
STATES = {TaskState.QUEUED: "waiting", TaskState.RUNNING: "running", TaskState.DONE: "done", TaskState.PARTIAL: "incomplete",
          TaskState.ERROR: "failed", TaskState.STOPPED: "stopped"}
_URGENT = {TaskState.ERROR: 0, TaskState.PARTIAL: 0, TaskState.RUNNING: 1}


def _number(args: dict, key: str, default: int, low: int, high: int) -> int:
    n = args.get(key, default)
    return max(low, min(high, n)) if isinstance(n, int) and not isinstance(n, bool) else default


def _short(names: list[str], most: int = SOME) -> dict:
    out: dict = {"count": len(names), "names": names[:most]}
    return out | {"more": len(names) - most} if len(names) > most else out


def _filled(row: dict) -> dict:
    """空的欄位不要回，省字。0 要留著：「抓了 0 話」有意義。"""
    return {k: v for k, v in row.items() if v is not None and v is not False and v not in ("", [], {})}


def _speed_words(rate) -> str:
    """一個網站快不快，給 AI 看的一句話；抓得不夠多、還說不準的回空的。"""
    if rate.level == "told":
        return f"asks for {rate.seconds:g} seconds between pages"
    return "" if rate.level == "few" else f"{rate.level}, about {rate.seconds:.2f} s per picture"


GONE = ("The chapters in earlier_not_on_disk are not on this computer now, even if you downloaded them earlier: the user may have deleted "
        "them. If the user asked for a range that includes them, call download again with the whole range. Never say they are downloaded.")
ALMOST = 120                # 剩不到幾秒，就請 AI 留下來等到完


def _which(names: list[str], comic: str) -> dict | None:
    """一堆話用幾個字說完：{"count": 67, "numbers": "1-49, 51-68", "others": [...]}。"""
    if not names:
        return None
    numbers, others = spans(names, comic)
    return _filled({"count": len(names), "numbers": numbers, "others": others[:SOME], "more_others": max(0, len(others) - SOME) or None})


def _held(names: list[str], why: str, title: str) -> dict | None:
    return {**_which(names, title), "why": why} if names else None


def _texts(args: dict, key: str) -> list[str]:
    got = args.get(key)
    return [str(x).strip() for x in got if str(x).strip()] if isinstance(got, list) else []


def _clock(at: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(at)) if at else "never"


def pick(chapters: list, wanted: list[str], done: set[str], odd: set[str]) -> tuple[list, list[str]]:
    """
    AI 說的「missing、latest 5、60-68、第1卷」是哪幾話。chapters 要從第 1 話排起。
    回傳（選到的，照順序；看不懂或沒有的說法）。網站打錯號碼的，只有寫出完整話名才算。
    """
    normal = [c for c in chapters if c.url not in odd]
    number = {c.url: newest_number([c.title]) for c in normal}
    got: set[str] = set()
    lost = []
    for want in wanted:
        text = want.lower()
        if text in ("missing", "all"):
            found = [c for c in normal if c.url not in done]
        elif m := re.fullmatch(r"latest(?:\s+(\d{1,4}))?", text):
            found = normal[-int(m.group(1) or 1):] if int(m.group(1) or 1) else []
        elif same := [c for c in chapters if c.title == want]:
            found = same
        elif m := re.fullmatch(r"第?\s*(\d+(?:\.\d+)?)\s*(?:(?:-|~|–|到|至)\s*(\d+(?:\.\d+)?))?\s*[话話回]?", text):
            low = float(m.group(1))
            high = float(m.group(2) or low)
            found = [c for c in normal if low <= number[c.url] <= high]
        else:
            found = []
        got.update(c.url for c in found)
        if not found and text not in ("missing", "all"):
            lost.append(want)
    return [c for c in chapters if c.url in got], lost


class AiTools:
    def _setup_ai(self) -> None:
        self._check_step = (0, 0)
        self._ai_read, self._ai_lock = {}, threading.Lock()         # 剛問過網站的，見 _ai_fresh
        self._ai_held: dict | None = None
        kept = safe_json.load(self.base_dir / ALLOW_FILE, dict, None) if (self.base_dir / ALLOW_FILE).exists() else {}
        if kept:
            now, was = rules(self._settings.get("ai")), rules(kept)
            if (safe := stricter(now, was)) != now:         # 有人在外面放寬了：使用者說是他改的之前，照比較嚴的來
                self._ai_held, self._ai_was = safe, was
        self.desk = AiDesk(self.base_dir / "ai_log.json", self._ai_settings, logger=self._log, parent=self)
        self.ai = AiPort(self.base_dir, {
            "list_shelf": self._ai_shelf, "get_manga": self._ai_manga, "search_manga": self._ai_search, "get_status": self._ai_status,
            "check_new": self._ai_check, "download": self._ai_download, "download_new": self._ai_new,
            "review_new": self._ai_review, "check_health": self._ai_health,
            "manage_downloads": self._ai_tasks, "edit_shelf": self._ai_edit, "check_request": self._ai_request, **self._ai_more()},
            logger=self._log, parent=self)
        self.desk.context, self.ai.told = lambda: self.ai.current, self.desk.told

    def _ai_settings(self) -> dict:
        ai = self._ai_held or self._settings.get("ai")
        return ai if isinstance(ai, dict) else {}

    def _ai_keep(self) -> None:
        """
        使用者在畫面上決定的權限另外記一份。能改檔案的 AI 可以直接去改 settings.json，這樣下次打開才看得出來。
        兩份都改就看不出來了：這是提醒，不是鎖。
        """
        self._ai_held = None
        try:
            safe_json.save(self.base_dir / ALLOW_FILE, rules(self._settings.get("ai")))
        except OSError as exc:
            self._log(tr("[警告] 寫入 {file} 失敗: {reason}", file=ALLOW_FILE, reason=exc))

    def _ai_fresh(self, key: tuple, ask, good=bool, reuse: bool = True):
        """
        背景執行緒用。剛問過網站的直接用上次的答案，AI 連問十次也只敲一次門。
        只有「看」可以這樣；要下載、要換網站的一定重新問（reuse=False），不然會漏掉剛出的話。
        """
        with self._ai_lock:
            at, got = self._ai_read.get(key, (0.0, None))
            if reuse and at and time.monotonic() - at < FRESH:
                return got
        got = ask()
        if good(got):
            with self._ai_lock:
                self._ai_read = {k: v for k, v in self._ai_read.items() if time.monotonic() - v[0] < FRESH} | {key: (time.monotonic(), got)}
        return got

    def _ai_known(self, key: tuple) -> bool:
        """剛問過、答案還能用。"""
        with self._ai_lock:
            at, _got = self._ai_read.get(key, (0.0, None))
            return bool(at) and time.monotonic() - at < FRESH

    def _ai_on(self) -> bool:
        return self._ai_settings().get("on") is True

    def _ai_look(self, who: str, text: str, /, **args) -> dict | None:
        """查看類的先問准不准。要等使用者的話，回傳要給 AI 的話。"""
        return self.ai.ui(lambda: self.desk.look(who, text, **args))

    # ---------- 書架 ----------
    def _ai_shelf(self, args: dict, who: str) -> dict:
        if stop := self._ai_look(who, "看書架"):
            return stop
        show, want = args.get("show") or "all", fold(str(args.get("text") or ""))
        limit, offset = _number(args, "limit", 30, 1, SHELF_MAX), _number(args, "offset", 0, 0, 10 ** 6)

        def look() -> list[tuple]:
            rows = []
            for r in sorted(self.shelf.all(), key=lambda r: r.get("time", ""), reverse=True):
                url = r.get("url", "")
                if want in fold(r.get("title", "")) and (show != "bookmarked" or self._bookmarked(url)):
                    folder, t = self._folder_of(r), self._task_for(r)
                    rows.append((r, folder, self._bookmarked(url), [c.title for c in self.updates.new(url)], self.updates.checked(url),
                                 t if t is not None and t.state != TaskState.DONE else None, self.saved.get(folder),
                                 [c.title for c in self.updates.held(url)], self.updates.why(url)))
            return rows

        def gaps(folder, title: str) -> str:
            return holes([f.name for f in chapter_store.chapter_folders(folder)], title)
        out = []
        for r, folder, marked, fresh, checked, t, saved, held, why in self.ai.ui(look):
            done, other = saved or chapter_store.count_saved(folder)
            if (show == "new" and not fresh and not held) or (show == "unfinished" and not (t or other or not done)):
                continue
            title = r.get("title", "")
            missing = gaps(folder, title) if show == "gaps" else ""
            if show == "gaps" and not missing:
                continue
            out.append((folder, _filled({
                "id": record_id(r), "title": title, "site": r.get("site", ""), "downloaded_chapters": done,
                "unverified_chapters": other or None, "missing_in_between": missing, "bookmarked": marked,
                "new_chapters": _which(fresh, title), "held_back": _held(held, why, title), "checked_for_new": _clock(checked) if marked else "",
                "download": f"{STATES[t.state]}, {t.ok_chapters}/{t.total_chapters}" if t else "",
                "last_activity": r.get("time", "")[:10]})))
        page = out[offset:offset + limit]
        if show != "gaps":                          # 只看這一頁的，不用把整個書架的資料夾都翻一遍
            for folder, row in page:
                if missing := gaps(folder, row.get("title", "")):
                    row["missing_in_between"] = missing
        note = "" if self._settings.get("auto_check", True) else (
            "Automatic checking for new chapters is off, so new chapters may be out of date. Use check_new to look.")
        return {"total": len(out), **_filled({"more": max(0, len(out) - offset - len(page)) or None, "note": note}),
                "manga": [row for _f, row in page]}

    def _ai_find(self, rid: str) -> dict:
        """在主執行緒用。id 不對時，名稱剛好一樣的也接受；都沒有但是網站認得的網址，就當成還沒上架的。"""
        rec = self.shelf.get(rid)
        if rec is None:
            same = [r for r in self.shelf.all() if fold(r.get("title", "")) == fold(rid)] if fold(rid) else []
            if len(same) > 1:
                raise ToolError("Several manga have this title. Use one of these ids: " + ", ".join(record_id(r) for r in same))
            rec = same[0] if same else {"url": rid} if self.registry.resolve(rid) else None
        if rec is None:
            raise ToolError(f"No manga with this id: {rid[:200]}. Get an id from list_shelf or search_manga.")
        return rec

    # ---------- 一部漫畫 ----------
    def _ai_open(self, rid: str, online: bool = True, reuse: bool = False) -> tuple:
        """背景執行緒用。回傳（記錄, 站台, 資料夾, 解析結果）；沒上架的會補上名稱。不連網時解析結果是 None。"""
        def look() -> tuple:
            rec = self._ai_find(rid)
            cfg = self.registry.resolve(rec["url"]) if rec.get("url") else None
            return rec, cfg, self._folder_of(rec) if rec.get("title") else None, self.dl.gate_of(cfg.key) if cfg else None
        rec, cfg, folder, gate = self.ai.ui(look)
        if not online or cfg is None:
            return rec, cfg, folder, None

        def ask():
            gate.refuse_if_busy()
            gw = HttpGateway(replace(self.gw.policy, timeout=15.0, max_retry=2), logger=self._log, gate=gate)
            try:
                return parse_chapter_list(gw, cfg, rec["url"])
            finally:
                gw.close()
        result = self._ai_fresh(("manga", rec["url"]), ask, lambda r: bool(r.chapters), reuse)
        if not rec.get("title"):
            rec = self._new_record(result.comic_title or "untitled", rec["url"], cfg)
            folder = self.ai.ui(lambda: self._folder_of(rec))
        return rec, cfg, folder, result

    @staticmethod
    def _ai_states(folder, chapters: list) -> dict[str, str]:
        index = chapter_store.FolderIndex(folder)
        return {c.url: chapter_store.quick_status(folder, safe_name(c.title), c.url, index) for c in chapters}

    def _ai_manga(self, args: dict, who: str) -> dict:
        rid = str(args.get("id") or "").strip()
        name = self.ai.ui(lambda: self._ai_find(rid).get("title") or rid)
        if stop := self._ai_look(who, "看《{title}》", title=name[:100]):
            return stop
        rec, cfg, folder, result = self._ai_open(rid, args.get("ask_site", True) is not False, reuse=True)
        title = rec.get("title", "")
        shelved, marked, checked = self.ai.ui(lambda: (
            self.shelf.get(record_id(rec)) is not None, self._bookmarked(rec.get("url", "")), self.updates.checked(rec.get("url", ""))))
        out = {"id": record_id(rec), "title": title, "site": cfg.name if cfg else rec.get("site", ""),
               "on_shelf": shelved, "bookmarked": marked, "checked_for_new": _clock(checked) if marked else ""}
        if rec.get("url") and cfg is None:
            out["note"] = "Its site is turned off or removed in MangaGet, so only files on disk were checked."
        chapters = reading_order(result.chapters) if result else []
        if result and result.about and result.about.intro:
            out["introduction_from_site"] = result.about.intro[:400]
        if chapters:
            state, odd = self._ai_states(folder, chapters), typo_urls(chapters)
            real = [c for c in chapters if c.url not in odd]
            have = [c.title for c in real if state[c.url]]
            left = [c.title for c in real if not state[c.url]]
            top = newest_number(have)
            out |= {"chapters_on_site": len(chapters), "first": real[0].title if real else "", "latest": real[-1].title if real else "",
                    "downloaded": sum(s == "done" for s in state.values()), "not_downloaded": _which(left, title),
                    "missing_in_between": spans([t for t in left if 0 <= newest_number([t]) < top], title)[0],
                    "unverified": _which([c.title for c in chapters if state[c.url] == "some"], title),
                    "probably_mislabeled_by_site": [c.title for c in chapters if state[c.url] != "done" and c.url in odd]}
        folders = sorted(chapter_store.chapter_folders(folder), key=lambda f: natural(f.name)) if folder else []
        if result and not chapters:
            out["no_chapters_from_site"] = result.excuse_ai()
        if not chapters:
            names = [f.name for f in folders]
            out |= {"chapters_on_disk": _which(names, title) or {"count": 0}, "missing_in_between": holes(names, title)}
        if folder and (cbz := self._ai_cbz_count(folder)):
            out["cbz"] = cbz
        out["pages_missing_on_site"] = [{"chapter": f.name, "pages": gone[:10]} for f in folders
                                        if (gone := chapter_store.site_missing(f))][:SOME]
        return _filled(out)

    # ---------- 搜尋 ----------
    def _ai_search(self, args: dict, who: str) -> dict:
        text, limit = " ".join(str(args.get("text") or "").split())[:100], _number(args, "limit", 15, 1, 50)
        if not is_searchable(text):
            raise ToolError("Give a title to search for.")
        if stop := self._ai_look(who, "搜尋「{text}」", text=text):
            return stop

        def look() -> tuple:
            sites = {c.key: c for c in self.registry.all_sites() if c.enabled and can_search(c)}
            shelf = self.shelf.all()
            return (sites, {k: self.dl.gate_of(k) for k in sites}, {r.get("url") for r in shelf},
                    {fold(r.get("title", "")): r.get("site", "") for r in shelf})
        sites, gates, urls, titles = self.ai.ui(look)
        cancel = threading.Event()

        def ask(cfg) -> list:
            gw = HttpGateway(replace(self.gw.policy, timeout=15.0, max_retry=2), logger=self._log, cancel=cancel, gate=gates[cfg.key])
            try:
                gates[cfg.key].refuse_if_busy()
                return ask_site(gw, cfg, text)
            finally:
                gw.close()

        hits, failed = {}, {}

        def ask_these(keys: list) -> None:
            """同一個名稱剛問過的網站直接用上次的答案，所以再搜一次時，只會去問還沒問到的。"""
            with ThreadPoolExecutor(max(1, len(keys))) as pool:
                for key, job in {k: pool.submit(self._ai_fresh, ("search", text, k), lambda c=sites[k]: ask(c), lambda _hits: True)
                                 for k in keys}.items():
                    try:
                        hits[key] = job.result()
                    except Exception as exc:  # noqa: BLE001  一個網站失敗不影響其他的
                        failed[sites[key].name] = for_ai(exc)[:200]
        # 規定要隔很久的網站，剛讀過一頁的話要等。別的網站已經找到了就先回答，不要讓使用者乾等；都沒找到才等它
        late = {k: w for k in sites if (w := gates[k].page_wait()) > SHORT_WAIT and not self._ai_known(("search", text, k))}
        ask_these([k for k in sites if k not in late])
        if late and not any(f.level < NOT_ALIKE for f in rank(text, hits, sites)):
            ask_these(list(late))
            late = {}
        found = rank(text, hits, sites)
        good = [f for f in found if f.level < NOT_ALIKE]
        rows = [_filled({"id": f.hit.url, "title": f.hit.title, "site": f.site.name, "info": f.hit.info,
                         "on_shelf": f.hit.url in urls,
                         "same_title_on_shelf_from": titles.get(fold(f.hit.title), "") if f.hit.url not in urls else ""})
                for f in good[:limit]]
        return {"found": len(good), "results": rows} | _filled({
            "sites_that_failed": failed,
            "sites_not_asked": [sites[k].name for k in late],
            "next": f"The sites in sites_not_asked must be read slowly, so they were left out to answer sooner. Only if the user needs them too, "
                    f"search for the same text again in about {round(max(late.values())) + 1} seconds: only those sites are asked then."
                    if late else "",
            "note": "" if good else "Nothing similar was found. Try another name for it, such as the Taiwan, mainland, or Japanese title."})

    # ---------- 進度 ----------
    def _ai_wait_or_leave(self, tasks: list) -> str:
        """
        主執行緒用。MangaGet 沒辦法在對話裡主動說抓完了，所以告訴 AI 接下來怎麼做：
        快好了就等到完再回報，還久就先跟使用者說大約幾點好。都結束了回空的。
        """
        going = [t for t in tasks if t._submitted or t.state == TaskState.RUNNING]
        if not going:
            return ""
        each = [self.dl.seconds_left(t) for t in going]
        left = self.dl.all_left() if any(s is None for s in each) else max(each)       # 有排隊的，要算到輪到它、抓完為止
        tell = " MangaGet shows a notification on this computer when all downloads have ended." if self._settings.get("notify", True) else ""
        if left is None:
            return "Still running, and it is not known how long it takes. Tell the user it goes on in the background." + tell
        if left <= ALMOST:
            return (f"About {max(1, round(left))} seconds left. Do not finish your answer yet: call get_status with "
                    f"tasks={[t.task_id for t in going][:50]} and wait={ASK_WAIT}, again if needed, until they end. Then tell the user how it went.")
        at = time.strftime("%H:%M", time.localtime(time.time() + left))
        return f"It should be done around {at}, in about {round(left / 60)} minutes. Tell the user that instead of waiting here." + tell

    def _ai_status(self, args: dict, who: str) -> dict:
        if stop := self._ai_look(who, "看下載進度"):
            return stop
        only = args.get("tasks") if isinstance(args.get("tasks"), list) else None
        until = time.monotonic() + _number(args, "wait", 0, 0, ASK_WAIT)
        while time.monotonic() < until and self.ai.is_open and self.ai.ui(lambda: any(
                (t._submitted or t.state == TaskState.RUNNING) and (only is None or t.task_id in only) for t in self.dl.tasks)):
            time.sleep(0.5)

        def row(t) -> dict:
            why = list(dict(t.why).items())
            return _filled({
                "task": t.task_id, "title": t.title, "site": t.cfg.name, "state": STATES[t.state],
                "chapters": f"{t.done_chapters if t.state == TaskState.RUNNING else t.ok_chapters}/{t.total_chapters}",
                "now": t.cur_chapter_title if t.state == TaskState.RUNNING else "", "message": t.text(),
                "about_minutes_left": None if (left := self.dl.seconds_left(t)) is None else max(1, round(left / 60)),
                "failed": [{"chapter": c, "reason": r[:200]} for c, r in why[:20]], "more_failed": max(0, len(why) - 20) or None})

        def look() -> dict:
            mine = [t for t in self.dl.tasks if only is None or t.task_id in only]
            todo = sorted((t for t in mine if t.state != TaskState.DONE), key=lambda t: _URGENT.get(t.state, 2))      # 有問題的在前面，太長被切掉也看得到
            rows, many = [row(t) for t in todo[:SOME]], Counter(STATES[t.state] for t in todo)
            ended = [row(t) for t in mine if t.state == TaskState.DONE]
            held = {c.name: f"paused, {round(left)} seconds left" for c in self.registry.all_sites()
                    if (left := self.dl.gate_of(c.key).hold_left()) > 1}
            step, total = self._check_step
            return {"downloads": rows, "finished_downloads": len(ended),
                    **_filled({"downloads_by_state": dict(many), "more_downloads": max(0, len(todo) - SOME) or None,
                               "finished": ended[-(SOME if only else 10):],
                               "network": "Offline. Waiting downloads go on by themselves when the connection is back."
                               if net.down.is_set() else "",
                               "no_such_tasks": [n for n in only or () if n not in {t.task_id for t in mine}], "sites_paused": held,
                               "measured_speed": _filled({} if only else {c.name: _speed_words(self.dl.rate_of(c.key))
                                                                          for c in self.registry.all_sites() if c.enabled}),
                               "checking_bookmarks": f"{step}/{total}" if self._checker is not None else "",
                               "cbz": self._ai_cbz_now(), "checking_pages": self._ai_verify_now() if self._verifying else None,
                               "rescanning_sources": f"{sum(len(r.offers) > 0 for r in self.rescan.rows)}/{len(self.rescan.rows)}"
                               if self.rescan is not None and self.rescan.scanning else "",
                               "waiting_for_user": [r.number for r in self.desk.waiting()], "next": self._ai_wait_or_leave(mine)})}
        out, folders = self.ai.ui(look), self.ai.ui(lambda: {t.task_id: t.out_dir for t in self.dl.tasks})
        for r in out.get("finished", ()):           # 現在硬碟上真的有幾話；AI 才不會拿以前抓過的加起來報
            if folder := folders.get(r["task"]):
                r["chapters_on_disk_now"] = sum(chapter_store.count_saved(folder))
        return out

    def _ai_check(self, args: dict, who: str) -> dict:
        ids = _texts(args, "ids")
        if stop := self._ai_look(who, "檢查書籤有沒有新話"):
            return stop

        def go() -> dict:
            urls = [r["url"] for r in self.bookmarks.all() if r.get("url")]
            if ids:
                want = {self._ai_find(i).get("url") for i in ids}
                urls = [u for u in urls if u in want]
            if not urls:
                raise ToolError("None of these are bookmarked. Only bookmarked manga are checked for new chapters.")
            if self._checker is not None:
                return {"status": "already_checking"}
            due = [u for u in urls if self.updates.fails(u) or not 0 <= time.time() - self.updates.checked(u) < FRESH]
            if not due:
                return {"status": "just_checked", "manga": len(urls),
                        "next": "All of these were checked in the last few minutes. See list_shelf with show=new."}
            urls = due
            self._start_check(urls)
            return {"status": "started", "manga": len(urls)}
        return self.ai.ui(go)

    # ---------- 下載 ----------
    def _ai_download(self, args: dict, who: str) -> dict:
        asked = [(str(a.get("id") or "").strip(), _texts(a, "chapters")) for a in (args, *(args.get("also") or ()))]
        if not all(wanted for _rid, wanted in asked):
            raise ToolError("Say which chapters: \"missing\", \"latest\", numbers, ranges, or exact names.")
        if len(asked) > 1:
            return self._ai_download_many(asked, who)
        rid, wanted = asked[0]
        name = self.ai.ui(lambda: self._ai_find(rid).get("title") or rid)
        self.ai.ui(lambda: self.desk.refuse("download", who, "下載《{title}》", title=name[:100]))
        plan = self._ai_plan(rid, wanted)

        def go() -> dict:
            got = plan()
            if isinstance(got, dict):
                return got
            title, todo, run = got
            return self.desk.act("download", who, run, "下載《{title}》{n} 話", [c.title for c in todo], len(todo), title=title, n=len(todo))
        return self.ai.ui(go)

    def _ai_download_many(self, asked: list[tuple[str, list[str]]], who: str) -> dict:
        """好幾部一起：各自去問網站，最後只問使用者一次。有一部不行，其他的照抓，並說是哪一部、為什麼。"""
        self.ai.ui(lambda: self.desk.refuse("download", who, "下載 {m} 部", m=len(asked)))
        wants: dict[str, tuple[str, list[str]]] = {}
        bad: list[dict] = []
        for rid, wanted in asked:                   # 同一部說了兩次的，合成一次
            try:
                url = self.ai.ui(lambda rid=rid: self._ai_find(rid).get("url") or rid)
            except ToolError as exc:
                bad.append({"id": rid[:200], "problem": for_ai(exc)})
                continue
            first, before = wants.get(url, (rid, []))
            wants[url] = (first, before + wanted)

        def ask(want: tuple[str, list[str]]):
            try:
                return self._ai_plan(*want)
            except Exception as exc:  # noqa: BLE001  一部不行，不能連累其他部
                if not isinstance(exc, ToolError):
                    self._log(tr("AI 的 {what} 沒做：{reason}", what=f"download {plain(want[0], 100)}", reason=type(exc).__name__))
                return {"id": want[0][:200], "problem": for_ai(exc)}
        with ThreadPoolExecutor(TOGETHER) as pool:      # 每個網站的速度由各站的 gate 管，這裡只是不同網站不用互相等
            plans = list(pool.map(ask, wants.values()))

        def go() -> dict:
            got = [p() if callable(p) else p for p in plans]
            ready = [g for g in got if isinstance(g, tuple)]
            rest = _filled({"problems": bad + [g for g in got if isinstance(g, dict) and "problem" in g],
                            "not_queued": [g for g in got if isinstance(g, dict) and "problem" not in g]})
            if not ready:
                return {"status": "failed" if len(rest.get("problems", ())) == len(bad) + len(got) else "nothing_to_do", **rest}
            n = sum(len(todo) for _title, todo, _run in ready)

            def run() -> tuple:
                done, back, off = [], [], []
                for title, _todo, start in ready:
                    try:
                        row, undo = start()
                    except ToolError as exc:
                        off.append({"title": title, "problem": for_ai(exc)})
                    else:
                        done.append(row)
                        back.append(undo)
                if not done:
                    raise ToolError(off[0]["problem"])
                more = rest | ({"problems": rest.get("problems", []) + off} if off else {})
                ids = {row["task"] for row in done}
                gone = GONE if any(row.pop("next") and "earlier_not_on_disk" in row for row in done) else ""     # 每部各說一次太長
                wait = self._ai_wait_or_leave([t for t in self.dl.tasks if t.task_id in ids])
                return {"tasks": done, **more, "next": f"{gone} {wait}".strip()}, lambda: [undo() for undo in back]
            lines = [" · ".join(filter(None, (title, spans([c.title for c in todo], title)[0], tr("{n} 話", n=len(todo)))))
                     for title, todo, _run in ready]
            return self.desk.act("download", who, run, "下載 {m} 部，共 {n} 話", lines, n, m=len(ready), n=n)
        return self.ai.ui(go)

    def _ai_plan(self, rid: str, wanted: list[str]):
        """
        背景執行緒用：去問網站、看硬碟，想好一部要抓哪幾話。回傳一個要在主執行緒叫的函式，它會說：
        不用抓的話是要回答的內容；要抓的話是（名稱, 哪幾話, 真的去排隊的函式）。
        """
        rec, cfg, folder, result = self._ai_open(rid)
        if result is None:
            raise ToolError("MangaGet does not know this manga's site, or the site is turned off. The user can match a site on the shelf.")
        if not result.chapters:                     # 不能說「沒有要做的」：AI 會以為都抓好了
            return lambda: {"status": "no_chapters", "title": rec.get("title", ""), "site": cfg.name, "next": result.excuse_ai()}
        chapters = reading_order(result.chapters)
        state = self._ai_states(folder, chapters)
        done = {u for u, s in state.items() if s == "done"}
        odd = typo_urls(chapters)
        picked, lost = pick(chapters, wanted, done, odd)
        have = _which([c.title for c in chapters if state[c.url]], rec.get("title", "")) or {"count": 0}

        def look():
            queued = {c.url for t in self.dl.tasks if t.state != TaskState.DONE and t.source_url == rec["url"] for c in t.chapters}
            todo = [c for c in picked if c.url not in done and c.url not in queued]
            more = _filled({"not_found": lost, "already_downloaded": sum(c.url in done for c in picked) or None,
                            "already_queued": sum(c.url in queued for c in picked) or None})
            title = rec["title"]
            # AI 常憑對話裡的記憶，以為之前抓過的還在；使用者可能已經自己刪了。硬碟上真正有的、前面還缺的，直接講清楚
            wanted_urls = {c.url for c in picked}
            last = max((i for i, c in enumerate(chapters) if c.url in wanted_urls), default=0)
            early = _which([c.title for c in chapters[:last] if c.url not in wanted_urls and c.url not in queued and c.url not in odd
                            and not state[c.url]], title) if any(not w.lower().startswith("latest") for w in wanted) else None
            if lost and (whole := [c.title for c in chapters if newest_number([c.title]) < 0]):
                more["listed_without_chapter_numbers"] = whole[:SOME]       # 例如「第1卷」：第 1-70 話要用卷名去要
            more = {"on_disk_before_this": have, **({"earlier_not_on_disk": early} if early else {}), **more}
            warn = GONE if early else ""
            if not todo:
                return {"status": "nothing_to_do", "title": title, **more, **({"next": warn} if warn else {})}

            def run() -> tuple:
                if self.registry.resolve(rec["url"]) is None:
                    raise ToolError("The site has been turned off.")
                fresh = self.shelf.get(rec["url"]) is None
                keep = {c.url for c in todo}
                order = todo if self._settings.get("oldest_first", True) else [c for c in result.chapters if c.url in keep]
                task = self._enqueue(cfg, self._new_record(title, rec["url"], cfg), order, folder)
                self.updates.took(rec["url"], order)
                self.updates.save()
                self._refresh_lists()

                def undo() -> None:
                    self.dl.remove(task)
                    if fresh and not chapter_store.chapter_folders(folder):     # 為了這次才上架、又什麼都還沒抓到
                        self.shelf.remove({rec["url"]})
                    self._refresh_lists()
                return {"task": task.task_id, "title": title, "queued": _which([c.title for c in todo], title), **more,
                        "next": f"{warn} {self._ai_wait_or_leave([task])}".strip()}, undo
            return title, todo, run
        return look

    def _ai_new(self, args: dict, who: str) -> dict:
        ids = _texts(args, "ids")

        def go() -> dict:
            self.desk.refuse("download", who, "抓全部新話")
            jobs = self._new_jobs()
            if ids:
                want = {self._ai_find(i).get("url") for i in ids}
                jobs = [j for j in jobs if j[2] in want]
            self.updates.save()
            held = _filled({"held_back": [{"title": title, "count": len(c), "why": why} for title, c, _u, why in self._held_books()]})
            if held:
                held["note"] = "held_back chapters look wrong and were not downloaded. Tell the user, and see review_new."
            if not jobs:
                self._refresh_bookmarks()
                return {"status": "nothing_to_do", "next": "No known new chapters. check_new asks the sites again.", **held}
            n = sum(len(j[1]) for j in jobs)

            def run() -> tuple:
                tasks = self._grab(jobs)
                return {"tasks": [{"task": t.task_id, "title": t.title, "chapters": t.total_chapters} for t in tasks], **held,
                        "next": self._ai_wait_or_leave(tasks)}, \
                    lambda: [self.dl.remove(t) for t in tasks]
            return self.desk.act("download", who, run, "抓 {m} 部的新話，共 {n} 話",
                                 [f"{title} · {len(chapters)}" for title, chapters, *_ in jobs], n, m=len(jobs), n=n)
        return self.ai.ui(go)

    def _ai_review(self, args: dict, who: str) -> dict:
        action, ids = args.get("action"), _texts(args, "ids")
        if action == "list":
            if stop := self._ai_look(who, "看突然多出來的話"):
                return stop
            return self.ai.ui(lambda: {"manga": [{"id": url, "title": title, **_held([c.title for c in chapters], why, title)}
                                                 for title, chapters, url, why in self._held_books()]})
        if action not in ("accept", "dismiss") or not ids:
            raise ToolError("Give an action (list, accept, dismiss), and ids for accept and dismiss.")

        def go() -> dict:
            want = {self._ai_find(i).get("url") for i in ids}
            books = [b for b in self._held_books() if b[2] in want]
            if not books:
                return {"status": "nothing_to_do", "next": "Nothing is held back for these manga."}
            n, urls = sum(len(b[1]) for b in books), [b[2] for b in books]
            lines = [f"{title} · {len(chapters)} · {why}" for title, chapters, _u, why in books]
            if action == "accept":
                def run() -> tuple:
                    tasks = self._take_held(urls)
                    return {"tasks": [{"task": t.task_id, "title": t.title, "chapters": t.total_chapters} for t in tasks]}, \
                        lambda: [self.dl.remove(t) for t in tasks]
                return self.desk.confirm("download", who, run, "抓 {m} 部突然多出來的 {n} 話", lines, m=len(books), n=n)
            return self.desk.act("shelf", who, lambda: ({"dismissed": n}, self._drop_held(urls)),
                                 "略過 {m} 部突然多出來的 {n} 話", lines, m=len(books), n=n)
        return self.ai.ui(go)

    def _ai_health(self, _args: dict, who: str) -> dict:
        if stop := self._ai_look(who, "健檢"):
            return stop
        found = check(self.ai.ui(self._health_facts))
        return {"problems": sum(f.level != "ok" for f in found), "checks": [_filled({
            "check": f.what, "level": f.level, "detail": tr(f.text, **f.args | f.for_ai), "advice": tr(f.fix, **f.fix_args)}) for f in found]}

    # ---------- 任務 ----------
    def _ai_tasks(self, args: dict, who: str) -> dict:
        action, numbers = args.get("action"), args.get("tasks")
        words = {"pause": "暫停 {n} 個下載", "resume": "繼續 {n} 個下載", "first": "把 {n} 個下載排到最前面",
                 "up": "把 {n} 個下載往前排", "down": "把 {n} 個下載往後排", "remove": "移除 {n} 個下載"}
        if action not in words:
            raise ToolError("action must be one of: " + ", ".join(words))

        def go() -> dict:
            active = [t for t in self.dl.tasks if t.state == TaskState.RUNNING or t._submitted]
            idle = [t for t in self.dl.tasks if t.state != TaskState.DONE and t not in active]
            if isinstance(numbers, list) and numbers:
                here = {t.task_id: t for t in self.dl.tasks}
                if lost := [n for n in numbers if n not in here]:
                    raise ToolError(f"No such task: {lost}. Get task numbers from get_status.")
                chosen = [here[n] for n in dict.fromkeys(numbers)]
            elif action in ("pause", "resume"):
                chosen = list(self.dl.tasks)
            else:
                raise ToolError("Say which tasks.")
            chosen = [t for t in chosen if action not in ("pause", "resume") or t in (active if action == "pause" else idle)]
            if not chosen:
                return {"status": "nothing_to_do"}

            def start(tasks: list) -> None:
                with self.dl.batch():
                    for t in tasks:
                        if t in self.dl.tasks:
                            self.dl.start_task(t)
                self._refresh_tasks()

            def stop(tasks: list) -> None:
                for t in tasks:
                    self.dl.stop_task(t)
                self._refresh_tasks()

            def run() -> tuple:
                back = None
                if action == "pause":
                    stop(chosen)
                    back = lambda: start(chosen)  # noqa: E731
                elif action == "resume":
                    start(chosen)
                    back = lambda: stop(chosen)  # noqa: E731
                elif action == "remove":
                    places = [(self.dl.tasks.index(t), t) for t in chosen if t in self.dl.tasks]
                    for _i, t in places:
                        self.dl.remove(t)
                    back = lambda: self.dl.put_back(places)  # noqa: E731
                else:
                    before = list(self.dl.tasks)
                    for t in reversed(chosen) if action in ("first", "down") else chosen:
                        while t in self.dl.tasks and self._on_task_move(t, 1 if action == "down" else -1) and action == "first":
                            pass
                    back = lambda: self._ai_order(before)  # noqa: E731
                return {"tasks": [{"task": t.task_id, "title": t.title} for t in chosen]}, back
            return self.desk.act("tasks", who, run, words[action], [t.title for t in chosen], n=len(chosen))
        return self.ai.ui(go)

    def _ai_order(self, before: list) -> None:
        """順序放回原本的樣子；這段時間新加入的排在後面。"""
        for i, t in enumerate(b for b in before if b in self.dl.tasks):
            if self.dl.tasks[i] is not t:
                self.dl.swap(self.dl.tasks[i], t)

    # ---------- 書架與書籤 ----------
    def _ai_edit(self, args: dict, who: str) -> dict:
        action, ids = args.get("action"), list(dict.fromkeys(_texts(args, "ids")))[:50]
        words = {"add": "把 {n} 部加入書架", "follow": "把 {n} 部加入書籤", "unfollow": "移除 {n} 部的書籤", "remove": "從書架移除 {n} 部"}
        if action not in words or not ids:
            raise ToolError("Give an action (" + ", ".join(words) + ") and at least one id.")
        self.ai.ui(lambda: self.desk.refuse("shelf", who, words[action], n=len(ids)))
        on = action in ("add", "follow")
        recs, lists, failed = [], {}, {}
        for rid in ids:
            try:
                rec = self.ai.ui(lambda i=rid: self._ai_find(i))
                if on and self.ai.ui(lambda r=rec: self.shelf.get(record_id(r))) is None:      # 還沒上架的，要先知道名稱和目前有哪些話
                    rec, _cfg, folder, result = self._ai_open(rid)
                    rec = rec | {"path": str(folder)}
                    lists[rec["url"]] = result.chapters
                recs.append(rec)
            except Exception as exc:  # noqa: BLE001  一部失敗不影響其他的
                failed[rid[:200]] = for_ai(exc)[:200]

        def go() -> dict:
            here = {record_id(r) for r in self.shelf.all()}
            marked = {r.get("url") for r in self.bookmarks.all()}
            todo = [r for r in recs if {"add": record_id(r) not in here, "remove": record_id(r) in here,
                                        "follow": bool(r.get("url")) and r.get("url") not in marked, "unfollow": r.get("url") in marked}[action]]
            if not todo:
                return {"status": "nothing_to_do", **_filled({"failed": failed})}

            def run() -> tuple:
                back = self._ai_shelve(action, todo, lists)
                return {"manga": [r["title"] for r in todo], **_filled({"failed": failed})}, back
            return self.desk.act("shelf", who, run, words[action], [r["title"] for r in todo], 0,
                                 0 if on else len(todo), n=len(todo))
        return self.ai.ui(go)

    def _ai_shelve(self, action: str, recs: list[dict], lists: dict):
        """主執行緒用。真的動手，回傳復原。lists 是剛讀到的章節：{網址: 章節}，加書籤時當成已經看過的。"""
        if action == "remove":
            if busy := self._busy_titles(recs):
                raise ToolError("These are downloading. Pause them first: " + ", ".join(busy))
            return self._take_off(recs)
        if action == "unfollow":
            urls = [r["url"] for r in recs]
            marks, books = self.bookmarks.all(), {u: self.updates.snapshot(u) for u in urls}
            for r in recs:
                self._set_followed(r, False)

            def again() -> None:
                here = {b.get("url") for b in self.bookmarks.all()}
                self.bookmarks.set_all([b for b in marks if b.get("url") in here | set(urls)]
                                       + [b for b in self.bookmarks.all() if b not in marks])
                for u, book in books.items():
                    self.updates.put_back(u, book)
                self.updates.save()
                self._refresh_lists()
            return again
        fresh = {record_id(r) for r in recs if self.shelf.get(record_id(r)) is None}
        for r in recs:
            if record_id(r) in fresh:
                self.shelf.add(r)
        if action == "follow":
            now = time.strftime("%Y-%m-%d %H:%M:%S")
            for r in recs:
                self.bookmarks.add({k: r.get(k, "") for k in ("title", "url", "site", "site_key")} | {"time": now}, dedup_key="url")
                if r["url"] in lists:
                    self.updates.seen(r["url"], lists[r["url"]])
            self.updates.save()
            self._start_check([r["url"] for r in recs if r["url"] not in lists])      # 已經上架的還沒讀過章節，檢查一次先記住
        self._refresh_lists()

        def undo() -> None:
            if action == "follow":
                for r in recs:
                    self._set_followed(r, False)
            self.shelf.remove(fresh)
            self._refresh_lists()
        return undo

    # ---------- 等使用者決定的 ----------
    def _ai_request(self, args: dict, who: str) -> dict:
        r = self.ai.ui(lambda: self.desk.requests.get(args.get("request")))
        if r is None or r.who != who:
            raise ToolError("No such request. Requests are forgotten when MangaGet is closed.")
        r.wait(_number(args, "wait", 20, 0, ASK_WAIT))
        return r.answer()
