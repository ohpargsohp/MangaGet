"""
engine/ai_manage.py — AI 工具的後半：核對、換網站、轉 CBZ、刪檔案、改設定、管理網站

規矩跟 engine/ai_tools.py 一樣：背景執行緒跑，主執行緒的事用 self.ai.ui()，要改東西的都交給 self.desk.act()。
會換掉、刪掉東西或改到設定的，權限預設是「先問我」，所以申請裡要讓人一眼看懂會變成怎樣。
AI 給的路徑，在使用者答應之前不碰硬碟：光是去看一個網路位置，Windows 就會把登入資訊送過去。
"""

from __future__ import annotations

import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path

from core import chapter_store
from core.ai_desk import one_name
from core.ai_port import ToolError, for_ai
from core.ai_tools import SITE_TEXT
from core.by_name import same_title
from core.cbz import Files, look_all, place
from core.chapters import match, spans
from core.download_manager import MAX_CHECKS, MAX_COMICS, MAX_IMAGE_WORKERS, MAX_LOOKUP_WORKERS, MAX_REST, MAX_TOTAL, TaskState
from core.hanzi import fold
from core.http_gateway import HttpGateway
from core.i18n import tr
from core.parser_engine import can_search, has_parallel_lookup, is_simplified, parse_chapter_list, reading_order, typo_urls
from core.shelf import record_id
from core.site_registry import SiteConfig, short_name, site_domain
from core.sources import Offer, compare
from core.trash import to_trash, why_not
from engine.ai_tools import _speed_words, _texts, pick
from engine.cbz_work import Comic
from engine.rescan import SILENT, LinkThread

SCANS = 30                  # 重掃來源，一小時加起來最多幾部不用問；書架比較大的，整個掃一次也不用問
CHANGED = ("Nothing was changed: this was changed in MangaGet after the question was asked, so the answer no longer fits. "
           "Look at get_settings, tell the user, and ask again only if they still want it.")
_OWN = ("_internal", "_update", "assets", "backups", "cache", "core", "docs", "engine", "gui", "licenses", "plugins", "sites", "tests", "tools", ".git")
_SYSTEM = ("/bin", "/boot", "/dev", "/etc", "/lib", "/lib64", "/proc", "/sbin", "/sys", "/usr", "/private/etc", "/System", "/Library", "/Applications")
_KEY = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
_RESERVED = re.compile(r"(con|nul|aux|prn|com\d|lpt\d)")        # Windows 不能拿來當檔名的
_SPEED = {"manga_at_once": ("comics", 1, MAX_COMICS), "images_at_once": ("images", 1, MAX_IMAGE_WORKERS),
          "lookups_at_once": ("lookups", 1, MAX_LOOKUP_WORKERS), "rest_seconds": ("rest", 0, MAX_REST),
          "checks_at_once": ("checks", 1, MAX_CHECKS), "check_gap_seconds": ("check_rest", 1, MAX_REST)}
_ONOFF = {True: "開", False: "關"}
_THEMES = {"system": "跟隨系統", "light": "淺色", "dark": "深色"}


def _whole(n) -> bool:
    return isinstance(n, int) and not isinstance(n, bool)


class AiManage:
    """引擎的一部分，只是分檔寫。"""

    def _ai_more(self) -> dict:
        return {"verify_chapters": self._ai_verify, "find_other_sites": self._ai_sources, "use_other_site": self._ai_other,
                "rescan_sources": self._ai_rescan,
                "convert_cbz": self._ai_cbz, "delete_files": self._ai_delete, "get_settings": self._ai_get_settings,
                "change_settings": self._ai_set, "manage_sites": self._ai_sites, "show_window": self._ai_show}

    def _ai_show(self, _args: dict, who: str) -> dict:
        return self._ai_look(who, "打開 MangaGet 視窗") or self.ai.ui(self._show_me)

    def _ai_recs(self, ids) -> list[dict]:
        """主執行緒用。一定要在書架上的，才能動它的檔案。"""
        out = {}
        for i in ids if isinstance(ids, list) else ():
            rec = self._ai_find(str(i).strip())
            if self.shelf.get(record_id(rec)) is None:
                raise ToolError(f"This manga is not on the shelf: {str(i)[:200]}")
            out[record_id(rec)] = rec
        return list(out.values())

    # ---------- 核對 ----------
    def _ai_verify_now(self) -> dict:
        """主執行緒用。"""
        rows, names = {}, {record_id(r): r["title"] for r in self.shelf.all()}
        for f in self._verify_with("short"):
            rows.setdefault(f.rid, []).append({"chapter": f.folder.name, "pages_on_disk": f.have, "pages_on_site": f.site})
        same = [{"id": f.rid, "title": names.get(f.rid, ""), "chapter": f.folder.name, "pages": f.have, "same_picture": f.same}
                for f in self._verify_with("same")]
        n = {k: len(self._verify_with(k)) for k in ("ok", "more", "lost")}
        return {"status": "running" if self._verifying else "finished", "checked": len(self._verify_found), "to_check": self._verify_total,
                "confirmed_complete": n["ok"], "more_pages_than_site": n["more"], "not_on_site": n["lost"],
                **({"repeated_picture": {"count": len(same), "chapters": same[:20], "note": "Most pages are one and the same picture, so these "
                    "are not complete. repair does not touch them. If the user wants them again, download those chapters: the new ones "
                    "replace the old ones, which go to the Recycle Bin."}} if same else {}),
                "pages_missing": [{"id": i, "title": names.get(i, ""), "count": len(c), "chapters": c[:20]} for i, c in list(rows.items())[:30]]}

    def _ai_verify(self, args: dict, who: str) -> dict:
        action = args.get("action")
        if action not in ("start", "stop", "result", "repair"):
            raise ToolError("action must be one of: start, stop, result, repair")
        if action == "result":
            return self._ai_look(who, "看核對的結果") or self.ai.ui(self._ai_verify_now)

        def go() -> dict:
            if action == "stop":
                self.desk.refuse("download", who, "停止核對頁數")
                if not self._verifying:
                    return {"status": "nothing_to_do"}
                return self.desk.act("download", who, lambda: (self._verify_stop() or {}, None), "停止核對頁數")
            recs = self._ai_recs(args.get("ids")) if args.get("ids") else self.shelf.all()
            if action == "start":
                self.desk.refuse("download", who, "核對 {n} 部的頁數", n=len(recs))
                if self._verifying:
                    return {"status": "already_checking", **self._ai_verify_now()}

                def start() -> tuple:
                    if not (n := self._verify(recs)):
                        raise ToolError("None of these can be checked: they are downloading, or their site is unknown or turned off.")
                    return {"manga": n, "skipped": len(recs) - n, "next": "Use action=result later to see how it went."}, self._verify_stop
                return self.desk.act("download", who, start, "核對 {n} 部的頁數", [r["title"] for r in recs], n=len(recs))
            want = {record_id(r) for r in recs}
            short = [f for f in self._verify_with("short") if f.rid in want]
            self.desk.refuse("download", who, "補下載 {n} 話缺的頁", n=len(short))
            if self._verifying:
                raise ToolError("Still checking. Wait until it is finished, or stop it first.")
            if not short:
                return {"status": "nothing_to_do", "next": "No chapters with missing pages are known. Use action=start first."}

            def fix() -> tuple:
                tasks = self._verify_fix(short)
                return {"tasks": [{"task": t.task_id, "title": t.title, "chapters": t.total_chapters} for t in tasks]}, \
                    lambda: [self.dl.remove(t) for t in tasks]
            return self.desk.act("download", who, fix, "補下載 {n} 話缺的頁",
                                 [f"{f.folder.parent.name} · {f.folder.name}" for f in short], len(short), n=len(short))
        return self.ai.ui(go)

    # ---------- 換網站 ----------
    def _ai_ask(self, cfg, how):
        """背景執行緒用。how(gw) 去問一個網站。"""
        gate = self.ai.ui(lambda: self.dl.gate_of(cfg.key))
        gate.refuse_if_busy()
        gw = HttpGateway(replace(self.gw.policy, timeout=15.0, max_retry=2), logger=self._log, gate=gate)
        try:
            return how(gw)
        finally:
            gw.close()

    def _ai_sources(self, args: dict, who: str) -> dict:
        rid = str(args.get("id") or "").strip()
        rec = self.ai.ui(lambda: self._ai_find(rid))
        if stop := self._ai_look(who, "找《{title}》在哪些網站也有", title=(rec.get("title") or rid)[:100]):
            return stop
        rec, own, folder, _r = self._ai_open(rid, online=not rec.get("title"))
        title = str(args.get("other_title") or "").strip()[:100] or rec["title"]
        sites = self.ai.ui(lambda: [c for c in self.registry.all_sites() if c.enabled and can_search(c) and (own is None or c.key != own.key)])

        def ask(cfg) -> list[dict]:
            def how(gw) -> list[dict]:
                rows = []
                for hit in same_title(gw, cfg, title)[:3]:
                    got = parse_chapter_list(gw, cfg, hit.url)
                    if not got.chapters:
                        rows.append({"source": hit.url, "site": cfg.name, "title_there": hit.title, "chapters": 0, "note": got.excuse_ai()})
                        continue
                    chapters = reading_order(got.chapters)
                    offer = compare(cfg, hit.url, chapters, rec["title"], folder)
                    paired = {c.url for _f, c in offer.pairs}
                    odd = typo_urls(chapters)           # 網站打錯號碼的不算，不然最新會變成第12319話
                    real = [c for c in chapters if c.url not in odd]
                    numbers, others = spans([c.title for c in real if c.url not in paired], rec["title"])
                    rows.append({"source": hit.url, "site": cfg.name, "title_there": hit.title, "chapters": len(chapters),
                                 "latest": real[-1].title if real else "", "simplified_chinese": is_simplified(cfg),
                                 "lines_up_with_disk": f"{len(offer.pairs)} of {max(0, offer.have)} chapters", "can_move_whole_manga": offer.sure,
                                 "has_chapters_not_on_disk": {"numbers": numbers, "others": others[:20]}})
                return rows
            return self._ai_ask(cfg, how)
        found, failed = [], {}
        with ThreadPoolExecutor(max(1, len(sites))) as pool:
            for cfg, job in [(c, pool.submit(ask, c)) for c in sites]:
                try:
                    found += job.result()
                except Exception as exc:  # noqa: BLE001  一個網站失敗不影響其他的
                    failed[cfg.name] = for_ai(exc)[:200]
        out = {"id": record_id(rec), "title": rec["title"], "site_now": own.name if own else rec.get("site", ""),
               "simplified_chinese_now": bool(own and is_simplified(own)), "found": found}
        if failed:
            out["sites_that_failed"] = failed
        if not found:
            out["note"] = "Only exact titles count. Try other_title with another name for it, such as the mainland title."
        return out

    def _ai_other(self, args: dict, who: str) -> dict:
        rid, source, wanted = str(args.get("id") or "").strip(), str(args.get("source") or "").strip(), _texts(args, "chapters")
        if "chapters" in args and not wanted:
            raise ToolError("Say which chapters, or leave chapters out to move the whole manga.")
        name = self.ai.ui(lambda: self._ai_find(rid).get("title") or rid)
        self.ai.ui(lambda: self.desk.refuse("source", who, "《{title}》換一個網站", title=name[:100]))
        cfg = self.ai.ui(lambda: self.registry.resolve(source))
        if cfg is None:
            raise ToolError("No enabled site has this address. Use a source value from find_other_sites.")
        try:
            rec, own, folder, result = self._ai_open(rid)
        except ToolError:
            raise
        except Exception:  # noqa: BLE001  原本的網站打不開，正是要換的時候
            rec, own, folder, result = self._ai_open(rid, online=False)
        if not rec.get("title"):
            raise ToolError("Cannot read this manga. Get an id from list_shelf.")
        if source == rec.get("url"):
            raise ToolError("That is the site it already uses.")
        got = self._ai_ask(cfg, lambda gw: parse_chapter_list(gw, cfg, source))
        if not got.chapters:
            raise ToolError(got.excuse_ai())
        title, theirs = rec["title"], reading_order(got.chapters)
        offer = compare(cfg, source, theirs, title, folder)
        same = fold(got.comic_title or "") == fold(title)
        # 名稱不一樣的，可能是另一種譯名，也可能根本是別部：一定讓使用者看過
        first = [] if same else [tr("那邊的名稱：{title}", title=got.comic_title or source)]
        size = 0 if same else float("inf")
        turns = is_simplified(cfg) and not (own and is_simplified(own))
        if not wanted:
            return self.ai.ui(lambda: self._ai_move(who, rec, cfg, source, got.chapters, offer, first, size, turns))

        folders = {c.url: f for f, c in offer.pairs}
        done = {u for u, f in folders.items() if chapter_store.read_marker(f)}
        picked, lost = pick(theirs, wanted, set(folders), typo_urls(theirs))
        mine = result.chapters if result else []
        same_as = {picked[i].url: mine[j] for i, j in match([c.title for c in picked], [c.title for c in mine], title).items()}
        again = args.get("replace") is True

        def go() -> dict:
            queued = {c.url for t in self.dl.tasks if t.state != TaskState.DONE for c in t.chapters}
            going = {c.url for t in self.dl.tasks if t._submitted for c in t.chapters}     # 在原本網站抓失敗、停在那裡的不算
            todo = [c for c in picked if (again or c.url not in done) and c.url not in queued
                    and not (c.url in same_as and same_as[c.url].url in going)]
            more = {k: v for k, v in {"not_found": lost, "already_downloaded": 0 if again else sum(c.url in done for c in picked)}.items() if v}
            if not todo:
                return {"status": "nothing_to_do", **more}
            jobs = [(folders[c.url].name if c.url in folders else same_as[c.url].title if c.url in same_as else c.title, c.url,
                     same_as[c.url].url if c.url in same_as else "", folders.get(c.url)) for c in todo]

            def run() -> tuple:
                if self.registry.resolve(source) is None:
                    raise ToolError("The site has been turned off.")
                here = self.shelf.get(record_id(rec))
                task, new = self._borrow_from(cfg, here or rec, jobs, folder)

                def undo() -> None:
                    self.dl.remove(task)
                    for f in new:                       # 為了這次才開的、還沒抓到圖的資料夾
                        if f.is_dir() and not chapter_store.local_images(f):
                            (f / chapter_store.ORIGIN).unlink(missing_ok=True)
                            try:
                                f.rmdir()
                            except OSError:
                                pass
                    self._refresh_lists()
                return {"task": task.task_id, "title": title, "from": cfg.name, "queued": [c.title for c in todo][:40],
                        "simplified_chinese": is_simplified(cfg), **more}, undo
            return self.desk.act("source", who, run,
                                 "《{title}》{n} 話改從 {site} 抓，文字會變成簡體" if turns else "《{title}》{n} 話改從 {site} 抓",
                                 first + [f"{j[0]} ← {c.title}" for j, c in zip(jobs, todo, strict=False)], max(size, len(todo)),
                                 title=title, n=len(todo), site=cfg.name)
        return self.ai.ui(go)

    def _ai_move(self, who, rec, cfg, source, chapters, offer, first, size, turns) -> dict:
        """主執行緒用。整部改從另一個網站追。"""
        if self.shelf.get(record_id(rec)) is None:
            raise ToolError("This manga is not on the shelf.")
        if self.shelf.get(source):
            raise ToolError("That manga is already on the shelf from that site. Remove one of them first.")
        if not offer.sure:
            raise ToolError(f"Only {len(offer.pairs)} of {max(0, offer.have)} chapters on disk line up with that site, so it was not moved. "
                            "The user can do it by hand: right-click the cover.")

        def run() -> tuple:
            if self._busy_titles([rec]):
                raise ToolError("It is downloading. Pause it first.")
            undo = self._move_source(rec, {"url": source, "cfg": cfg, "chapters": chapters, "pairs": offer.pairs})
            t = LinkThread([(f, c.url) for f, c in offer.pairs])       # 好幾百話，慢慢寫
            t.finished.connect(self._refresh_lists)
            self._keep_until_done(t)
            t.start()
            return {"title": rec["title"], "id": source, "now_from": cfg.name}, undo
        return self.desk.act("source", who, run,
                             "《{title}》整部改從 {site} 追，之後抓的會是簡體" if turns else "《{title}》整部改從 {site} 追",
                             [*first, tr("硬碟上 {have} 話，對得上 {n} 話", have=max(0, offer.have), n=len(offer.pairs))], size,
                             title=rec["title"], site=cfg.name)

    # ---------- 整批重掃 ----------
    def _ai_rescan_now(self) -> dict:
        """主執行緒用。掃到哪了；掃完的話建議怎麼換。"""
        job = self.rescan
        if job is None:
            return {"status": "not_started", "next": "Use action=start."}
        fast = [c.key for c in job.sites if not c.page_interval]
        out = {"status": "applied" if job.done else "applying" if job.applying else "scanning" if job.scanning else "ready",
               "manga": len(job.rows), "scanned": sum(all(k in r.offers for k in fast) for r in job.rows)}
        if job.done:
            return out | {"moved": len(job.picked)}
        names = {c.key: c for c in self.registry.all_sites()}

        def latest(row, key: str) -> int | None:
            o = row.offers.get(key)
            return o.latest if isinstance(o, Offer) and o.latest >= 0 else None
        rows = []
        for r in job._changes():
            now, new = names.get(r.key), names.get(r.pick)
            rows.append({k: v for k, v in {
                "id": record_id(r.rec), "title": r.title, "from": now.name if now else "unknown", "to": new.name if new else r.pick,
                "latest_there": latest(r, r.pick), "latest_now": latest(r, r.key),
                "becomes_simplified_chinese": bool(new and is_simplified(new) and not (now and is_simplified(now))),
                "unfinished_chapters": sum(t.left for t in job._tasks_of(r))}.items() if v not in (None, False, 0)})
        sites, minutes, before = job._loads()
        out |= {"plan": "balanced" if job.plan == "spread" else "best", "suggested_moves": len(rows), "moves": rows[:60]}
        if sites:
            out["unfinished_downloads"] = {"chapters_per_site_after": {names[k].name if k in names else k: n for k, n in sites},
                                           "minutes_after": minutes, "minutes_if_nothing_moves": before}
        if kept := sum(r.pinned for r in job.rows):
            out["picked_by_user_and_left_alone"] = kept
        if silent := {names[k].name for r in job.rows for k, o in r.offers.items() if o == SILENT and k in names}:
            out["sites_that_did_not_answer"] = sorted(silent)
        return out

    def _ai_rescan(self, args: dict, who: str) -> dict:
        action = args.get("action")
        if action not in ("start", "result", "apply", "stop"):
            raise ToolError("action must be one of: start, result, apply, stop")
        if action == "start":
            recs = self.ai.ui(lambda: self._ai_recs(args.get("ids")) if args.get("ids") else self.shelf.all())
            if stop := self.ai.ui(lambda: self.desk.gate(who, "重掃 {n} 部的來源", n=len(recs))):
                return stop

            def busy() -> dict | None:
                if self.rescan is not None and (self.rescan.applying or self.rescan.scanning):
                    return {**self._ai_rescan_now(), "next": "One is already running. Use action=result, or stop it first."}
                return None

            def start() -> tuple:
                if now := busy():
                    return now, None
                self._rescan_start(recs, "spread" if args.get("plan") == "balanced" else "best", args.get("include_slow") is True)
                return {"status": "started", "manga": len(recs), "next": "It can take minutes. Use action=result to see how it goes."}, None
            return self.ai.ui(lambda: busy() or self.desk.act(          # 每一部都要去問好幾個網站，掃太多次先問
                "view", who, start, "重掃 {n} 部的來源", [r["title"] for r in recs], 0, len(recs), max(SCANS, len(self.shelf.all())), n=len(recs)))
        if action == "stop" and (stop := self._ai_look(who, "停止重掃來源")):
            return stop
        if action == "result":
            return self._ai_look(who, "看重掃的結果") or self.ai.ui(self._ai_rescan_now)

        def go() -> dict:
            job = self.rescan
            if action == "stop":
                if job is None or not job.scanning:
                    return {"status": "nothing_to_do"}
                job.stop()
                return {"status": "stopped", "next": "What was found so far can still be used: action=result."}
            self.desk.refuse("source", who, "整批換網站")
            if job is None or job.scanning or job.applying or job.done:
                raise ToolError("There is nothing ready to apply. Start a scan, and wait until its status is ready.")
            want = {record_id(r) for r in self._ai_recs(args.get("ids"))} if args.get("ids") else None
            moves = [r for r in job._changes() if want is None or record_id(r.rec) in want]
            if not moves:
                return {"status": "nothing_to_do"}
            names = {c.key: c for c in self.registry.all_sites()}
            plan, lines = {id(r): r.pick for r in moves}, []
            for r in moves:
                now, new = names.get(r.key), names[r.pick]
                turns = is_simplified(new) and not (now and is_simplified(now))
                lines.append(tr("{title}：{old} → {new}（變成簡體）" if turns else "{title}：{old} → {new}",
                                title=r.title, old=short_name(now) if now else "?", new=short_name(new)))

            def run() -> tuple:
                if self.rescan is not job or job.applying or job.done:
                    raise ToolError("This scan is no longer the latest one. Look at the result again.")
                for r in job.rows:              # 就是剛才列給人看的那幾部；這段時間被移除或換過的不動
                    here = self.shelf.get(record_id(r.rec))
                    r.pick, r.touched = plan[id(r)] if id(r) in plan and here is not None else r.key, True
                    if r.pick != r.key:
                        r.best = r.pick         # 是建議的，不算使用者指定
                n = len(job._changes())
                if not job._apply():
                    raise ToolError("Nothing was changed: those manga are no longer on the shelf.")
                return {"moving": n, "next": "Unfinished downloads continue on the new sites. action=result shows when it is done."}, job.undo
            return self.desk.act("source", who, run, "把 {n} 部換到建議的網站", lines, len(moves), n=len(moves))
        return self.ai.ui(go)

    # ---------- CBZ ----------
    def _ai_cbz_now(self) -> dict | None:
        """主執行緒用。轉到哪了；什麼都沒在轉、也沒轉過就不提。"""
        m, left = self.maker, self.maker.left()
        if not (left or m.made or m.failed):
            return None
        out = {"waiting": left, "converted": m.made}
        if m.why:
            out["failed"] = [{"manga": t, "chapter": n, "reason": r[:200]} for t, n, r in m.why[:20]]
        if m.waiting:
            out["note"] = "Waiting for the drive that holds the CBZ files."
        return out

    def _ai_cbz_count(self, folder) -> dict | None:
        """背景執行緒用。這部轉了幾話。"""
        if self.ai.ui(self._cbz_root) is None:
            return None
        key, files = place(folder), Files()
        states = {s.name: self.cbz.state(key, s, files) for s in look_all(folder) or ()}
        n = {k: sum(v in how for v in states.values()) for k, how in
             (("converted", ("done",)), ("not_converted", ("new", "redo", "gone")), ("pages_missing", ("holes",)))}
        return {k: v for k, v in n.items() if v or k == "converted"} if states else None

    def _ai_cbz(self, args: dict, who: str) -> dict:
        action = args.get("action")
        words = {"convert": "把 {n} 話轉成 CBZ", "stop": "停止轉 CBZ", "auto_on": "打開 {n} 部的自動轉 CBZ", "auto_off": "關掉 {n} 部的自動轉 CBZ"}
        if action not in words:
            raise ToolError("action must be one of: " + ", ".join(words))
        self.ai.ui(lambda: self.desk.refuse("cbz", who, "轉 CBZ"))
        if action == "stop":
            return self.ai.ui(lambda: self.desk.act("cbz", who, lambda: (self._cbz_stop() or {}, None), words[action])
                              if self.maker.left() else {"status": "nothing_to_do"})

        def look() -> list[Comic]:
            recs = self._ai_recs(args.get("ids"))
            if not recs:
                raise ToolError("Say which manga.")
            if self._cbz_root() is None:
                raise ToolError("No folder for CBZ files has been chosen. The user can choose one on the CBZ page, "
                                "or tell you a folder for change_settings.")
            return [Comic(r, f := self._folder_of(r), place(f)) for r in recs]
        comics = self.ai.ui(look)
        if action != "convert":
            on = action == "auto_on"

            def switch() -> dict:
                change = [c for c in comics if self._cbz_auto_on(c) != on]
                if not change:
                    return {"status": "nothing_to_do"}

                def put(how: bool) -> None:
                    for c in change:
                        self.cbz.set_auto(c.key, how)
                    self.cbz.save()
                    self._cbz_show()

                def run() -> tuple:
                    put(on)
                    note = {} if not on or self._settings.get("cbz_auto") else {
                        "note": "The main switch is off, so nothing converts by itself yet. change_settings: convert_automatically."}
                    return {"manga": [c.rec["title"] for c in change], **note}, lambda: put(not on)
                return self.desk.act("cbz", who, run, words[action], [c.rec["title"] for c in change], n=len(change))
            return self.ai.ui(switch)
        files = Files()
        for c in comics:
            c.sources = look_all(c.folder)
            c.states = {s.name: self.cbz.state(c.key, s, files) for s in c.sources or ()}

        def convert() -> dict:
            jobs = [self._cbz_job(c, s.folder) for c in comics for s in c.todo()]
            more = {}
            if holes := [f"{c.rec['title']} · {n}" for c in comics for n, s in c.states.items() if s == "holes"]:
                more["skipped_pages_missing"] = holes[:40]
            if loose := sum(not s.sure for c in comics for s in c.todo()):
                more["unverified_chapters_included"] = loose
            if not jobs:
                return {"status": "nothing_to_do", **more}

            def run() -> tuple:
                self._cbz_add(jobs)
                return {"chapters": len(jobs), **more, "next": "Progress and failures are in get_status."}, None
            return self.desk.act("cbz", who, run, words[action], [f"{c.rec['title']} · {len(c.todo())}" for c in comics if c.todo()],
                                 len(jobs), n=len(jobs))
        return self.ai.ui(convert)

    # ---------- 刪檔案 ----------
    def _ai_delete(self, args: dict, who: str) -> dict:
        self.ai.ui(lambda: self.desk.refuse("delete", who, "刪除漫畫檔案"))
        recs, keep = self.ai.ui(lambda: self._ai_recs(args.get("ids"))), args.get("keep_on_shelf") is True
        if not recs:
            raise ToolError("Say which manga.")

        def look() -> tuple:
            guard = [self.download_root, self.base_dir, *([root] if (root := self._cbz_root()) else [])]
            return [(r, self._folder_of(r)) for r in recs], guard, [(record_id(r), r["title"], self._folder_of(r)) for r in self.shelf.all()]
        pairs, guard, shelf = self.ai.ui(look)
        have = [(r, f) for r, f in pairs if not why_not(f, guard)]
        if not have:
            return {"status": "nothing_to_do", "next": "These manga have no folder on disk."}
        lines = [tr("{title}　{n} 話", title=r["title"], n=sum(chapter_store.count_saved(f))) for r, f in have]
        chosen = {f for _r, f in have}
        # 書架上可能有兩筆共用一個資料夾，刪了另一筆也會空掉
        ids = {record_id(r) for r, _f in have}
        shared = [t for i, t, f in shelf if f in chosen and i not in ids]

        def go() -> dict:
            def run() -> tuple:
                now = [r for r in (self.shelf.get(i) for i in ids) if r is not None]
                if busy := self._busy_titles(now):
                    raise ToolError("These are downloading. Pause them first: " + ", ".join(busy))
                if self._verifying:
                    raise ToolError("Pages are being checked. Stop that first with verify_chapters.")
                now = [r for r in now if not why_not(self._folder_of(r), guard)]
                gone, stuck = self._trash_now(now, not keep)
                if not gone:
                    raise ToolError("Nothing was deleted: the files are in use, or cannot go to the Recycle Bin.")
                out = {"moved_to_recycle_bin": gone, "next": "The user can restore them from the Recycle Bin."}
                return out | ({"not_deleted": stuck} if stuck else {}), None
            return self.desk.act("delete", who, run, "把 {n} 部的檔案丟到資源回收筒",
                                 lines + [tr("書架上另一筆《{title}》也用同一個資料夾", title=one_name(t)) for t in shared],
                                 0, len(have), n=len(have))
        return self.ai.ui(go)

    # ---------- 設定 ----------
    def _ai_get_settings(self, args: dict, who: str) -> dict:
        if stop := self._ai_look(who, "看設定"):
            return stop

        def look() -> dict:
            s = self._settings
            sites = []
            for c in self.registry.all_sites():
                speed = asdict(self.dl.speed_of(c.key))
                sites.append({"key": c.key, "name": c.name, "address": site_domain(c), "enabled": c.enabled,
                              "uses_proxy": self.proxies.route(c.key).own,
                              **({"measured_speed": fast} if (fast := _speed_words(self.dl.rate_of(c.key))) else {}),
                              "speed": {k: speed[f] for k, (f, _low, _high) in _SPEED.items() if f != "lookups" or has_parallel_lookup(c)}})
            out = {"settings": {
                       "download_order": "oldest_first" if s.get("oldest_first", True) else "newest_first",
                       "check_bookmarks_automatically": bool(s.get("auto_check", True)), "check_for_new_version": bool(s.get("version_check", True)),
                       "notify_when_all_done": bool(s.get("notify", True)),
                       "theme": s.get("theme", "system"), "downloads_at_once": self.dl.total, "download_folder": str(self.download_root),
                       "cbz_folder": str(self._cbz_root() or ""), "convert_automatically": bool(s.get("cbz_auto"))},
                   "limits": {"downloads_at_once": [0, MAX_TOTAL], **{k: [low, high] for k, (_f, low, high) in _SPEED.items()}},
                   "sites_in_order": sites}
            if key := args.get("site"):
                if key not in self.registry.sites:
                    raise ToolError("No such site. Keys: " + ", ".join(self.registry.sites))
                cfg = self.registry.sites[key]
                out["site"] = {k: v for k in (*SITE_TEXT, "url_patterns", "page_interval") if (v := getattr(cfg, k))}
            return out
        return self.ai.ui(look)

    def _ai_keep_out(self, path: Path) -> None:
        """系統的資料夾，和 MangaGet 自己的程式，不能拿來放漫畫。只看字面，不碰硬碟。"""
        def parts(p) -> tuple:
            return Path(os.path.normcase(str(p))).parts
        own = [self.base_dir / n for n in _OWN]
        system = [v for k in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData") if (v := os.environ.get(k))] \
            if sys.platform == "win32" else _SYSTEM
        here, home = parts(path), parts(self.base_dir)
        aside = len(here) > len(home) and here[:len(home)] == home and here[len(home)].startswith("_update-")       # 更新時搬到旁邊的，之後會刪掉
        if here == home or aside or any(here[:len(p)] == p for p in map(parts, [*own, *system])):
            raise ToolError("That folder belongs to the system or to MangaGet itself. Choose another one.")

    def _ai_path(self, text) -> str:
        """只看字面，不碰硬碟（見檔頭）。"""
        text = str(text or "").strip()
        if text.startswith(("\\\\", "//")) or not Path(text).is_absolute() or ".." in Path(text).parts:
            raise ToolError("Give a full path on a drive of this computer. The user can choose network folders in MangaGet.")
        self._ai_keep_out(Path(text))
        return text

    def _ai_steps(self, args: dict) -> list[tuple]:
        """主執行緒用。要改的每一項：(給人看的一行, 動手, 改回去, 從什麼變成什麼)。跟現在一樣的不列。"""
        s, steps = self._settings, []

        def add(what: str, old, new, put, show=lambda v: str(v)) -> None:
            if old != new:
                steps.append((tr("{what}：{old} → {new}", what=tr(what), old=show(old), new=show(new)), lambda: put(new), lambda: put(old),
                              (what, old, new)))

        def onoff(v) -> str:
            return tr(_ONOFF[bool(v)])
        for key, what, name, put in (("check_bookmarks_automatically", "自動檢查書籤更新", "auto_check", self._set_auto_check),
                                     ("check_for_new_version", "自動檢查 MangaGet 新版", "version_check", self._set_version_check),
                                     ("notify_when_all_done", "抓完通知我", "notify", self._set_notify)):
            if isinstance(args.get(key), bool):
                add(what, bool(s.get(name, True)), args[key], put, onoff)
        if args.get("download_order") in ("oldest_first", "newest_first"):
            add("下載順序", bool(s.get("oldest_first", True)), args["download_order"] == "oldest_first", self._set_oldest_first,
                lambda v: tr("從第 1 話" if v else "從最新的"))
        if args.get("theme") in _THEMES:
            add("外觀", s.get("theme", "system"), args["theme"], self._set_theme, lambda v: tr(_THEMES.get(v, v)))
        if _whole(args.get("downloads_at_once")):
            add("全部網站加起來，一次幾部", self.dl.total, max(0, min(MAX_TOTAL, args["downloads_at_once"])), self._set_total,
                lambda v: str(v or tr("不限")))
        if "download_folder" in args:
            add("下載位置", str(self.download_root), self._ai_path(args["download_folder"]), self._ai_put_root)
        if "cbz_folder" in args:
            add("CBZ 存放位置", str(self._cbz_root() or ""), self._ai_path(args["cbz_folder"]), self._ai_put_cbz_root, lambda v: v or "—")
        if isinstance(args.get("convert_automatically"), bool):
            if args["convert_automatically"] and self._cbz_root() is None and "cbz_folder" not in args:
                raise ToolError("Choose cbz_folder first.")
            add("抓齊一話就自動轉", bool(s.get("cbz_auto")), args["convert_automatically"], self._cbz_put_auto, onoff)
        if isinstance(args.get("site_order"), list):
            now = [c.key for c in self.registry.all_sites()]
            first = list(dict.fromkeys(str(k) for k in args["site_order"]))
            if odd := [k for k in first if k not in now]:
                raise ToolError(f"No such site: {', '.join(odd)[:200]}. Keys: {', '.join(now)}")
            add("網站順序", now, first + [k for k in now if k not in first], self._put_order,
                lambda v: ", ".join(self.registry.sites[k].name for k in v if k in self.registry.sites))
        if isinstance(sp := args.get("site_speed"), dict):
            key = str(sp.get("site") or "")
            if key not in self.registry.sites:
                raise ToolError("No such site. Keys: " + ", ".join(self.registry.sites))
            old = self.dl.speed_of(key)
            new = replace(old, **{f: sp[k] for k, (f, _low, _high) in _SPEED.items() if _whole(sp.get(k))}).clamped()     # 上限在這裡擋
            add(self.registry.sites[key].name, old, new, lambda v, k=key: self._set_speed(k, **asdict(v)),
                lambda v: tr("{comics} 部、{images} 張圖、查網址 {lookups} 個、休息 {rest} 秒、檢查新話 {checks} 部隔 {check_rest} 秒", **asdict(v)))
        return steps

    def _ai_set(self, args: dict, who: str) -> dict:
        def go() -> dict:
            self.desk.refuse("settings", who, "改設定")
            if not (steps := self._ai_steps(args)):
                return {"status": "nothing_to_do", "next": "These settings already have those values, or a name or value was not understood."}

            def run() -> tuple:
                if [s[3] for s in self._ai_steps(args)] != [s[3] for s in steps]:       # 問的時候到現在，使用者自己改過了：不能蓋掉
                    raise ToolError(CHANGED)
                did = []

                def undo() -> None:
                    for back in reversed(did):
                        back()
                    self._rebuild_settings()
                try:
                    for _line, do, back, _what in steps:
                        do()
                        did.append(back)
                except Exception:
                    undo()                      # 一項不成就全部改回去，不要改一半
                    raise
                self._rebuild_settings()
                return {"changed": [s[0] for s in steps]}, undo
            lines = [s[0] for s in steps]
            now = str(self.download_root), str(self._cbz_root() or "")
            if any(k in args and self._ai_path(args[k]) != old for k, old in zip(("download_folder", "cbz_folder"), now, strict=False)):
                return self.desk.confirm("settings", who, run, "改 {n} 項設定", lines, True, n=len(steps))     # 會改檔案放哪裡，一定親眼看過
            return self.desk.act("settings", who, run, "改 {n} 項設定", lines, n=len(steps))
        return self.ai.ui(go)

    def _ai_put_root(self, path: str) -> None:
        self._ai_folder(path)
        self._set_root(Path(path))

    def _ai_put_cbz_root(self, path: str) -> None:
        if path:
            self._ai_folder(path)
        self._settings["cbz_root"] = path
        self._save_settings()
        self.maker.root = self._cbz_root()
        self._cbz_show()

    def _ai_folder(self, path: str) -> None:
        self._ai_keep_out(Path(path).resolve())         # 答應之後才碰硬碟：捷徑或短檔名可能繞到別的地方
        try:
            Path(path).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise ToolError(f"Cannot use this folder: {for_ai(exc)}") from None

    # ---------- 網站 ----------
    def _ai_site_fields(self, key: str, fields: dict, old: SiteConfig | None) -> SiteConfig:
        """檢查過才會變成設定。"""
        bad = [k for k in fields if k not in SITE_TEXT and k not in ("url_patterns", "page_interval")]
        if bad:
            raise ToolError("Unknown fields: " + ", ".join(bad)[:200])
        texts = {k: str(v).strip()[:500] for k, v in fields.items() if k in SITE_TEXT}
        data = {**({k: v for k, v in vars(old).items() if k != "key" and not k.startswith("_")} if old else {}),
                **{k: v or (None if k != "base_url" else "") for k, v in texts.items()}}
        if "url_patterns" in fields:
            data["url_patterns"] = [str(p).strip() for p in fields["url_patterns"] if str(p).strip()] if isinstance(fields["url_patterns"], list) else []
        if "page_interval" in fields:
            n = fields["page_interval"]
            if isinstance(n, bool) or not isinstance(n, (int, float)) or not 0 <= n <= 600:
                raise ToolError("page_interval must be 0 to 600 seconds.")
            data["page_interval"] = float(n) or None
        data["list_mode"], data["image_selector"] = data.get("list_mode") or "html", data.get("image_selector") or "img"
        if not data.get("name") or not data.get("url_patterns"):
            raise ToolError("name and url_patterns are required.")
        if data["list_mode"] not in ("html", "rss"):
            raise ToolError("list_mode must be html or rss.")
        if data.get("base_url") and not re.match(r"https?://[\w.-]+\.\w+", data["base_url"]):
            raise ToolError("base_url must start with http:// or https://.")
        plugin = data.get("image_plugin")
        if plugin and plugin not in {c.image_plugin for c in self.registry.sites.values()} and not (
                re.fullmatch(r"[a-z][a-z0-9_]*", plugin) and (self.base_dir / "plugins" / f"{plugin}.py").is_file()):
            raise ToolError("No such plugin is installed.")
        try:
            cfg = SiteConfig.from_dict(key, data)
        except re.error as exc:
            raise ToolError(f"A pattern is not a valid regular expression: {for_ai(exc)}") from None
        others = [c for c in self.registry.sites.values() if c.key != key and c.base_url]
        if cfg.matches("https://nothing.invalid/a/1") or any(cfg.matches(c.base_url + p) for c in others for p in ("/", "/a/1")):
            raise ToolError("url_patterns are too broad: they also match other sites. Include the site's domain.")
        return cfg

    def _ai_site_text(self, key: str) -> str | None:
        """設定檔現在的內容；沒有這個網站是 None。"""
        try:
            return self.registry.text(key) if key in self.registry.sites else None
        except OSError:
            return None

    def _ai_sites(self, args: dict, who: str) -> dict:
        action, key = args.get("action"), str(args.get("site") or "").strip()
        fields = args.get("fields") if isinstance(args.get("fields"), dict) else {}
        words = {"enable": "打開網站 {site}", "disable": "關掉網站 {site}", "add": "新增網站 {site}", "edit": "修改網站 {site} 的設定",
                 "delete": "刪除網站 {site}"}
        if action not in words:
            raise ToolError("action must be one of: " + ", ".join(words))

        def go() -> dict:
            self.desk.refuse("sites", who, words[action], site=key[:60])
            old = self.registry.sites.get(key)
            if action == "add":
                if not _KEY.fullmatch(key) or _RESERVED.fullmatch(key):
                    raise ToolError("The site key must be 1 to 32 lowercase letters, digits, - or _.")
                if old or (self.registry.sites_dir / f"{key}.yaml").exists():
                    raise ToolError("There is already a site with this key.")
            elif old is None:
                raise ToolError("No such site. Keys: " + ", ".join(self.registry.sites))
            if action in ("enable", "disable") and old.enabled == (action == "enable"):
                return {"status": "nothing_to_do"}
            cfg, lines = None, []
            if action in ("add", "edit"):
                cfg = self._ai_site_fields(key, fields, old)
                lines = [f"{k}: {getattr(old, k) if old else '—'} → {getattr(cfg, k)}" if old else f"{k}: {getattr(cfg, k)}"
                         for k in (*SITE_TEXT, "url_patterns", "page_interval")
                         if getattr(cfg, k) != (getattr(old, k) if old else None) and (old or getattr(cfg, k))]
                if not lines:
                    return {"status": "nothing_to_do"}

            seen = self._ai_site_text(key)

            def run() -> tuple:
                if (was := self._ai_site_text(key)) != seen:        # 問的時候到現在，使用者自己改過了：不能蓋掉
                    raise ToolError(CHANGED)
                if action in ("enable", "disable"):
                    self.registry.set_enabled(key, action == "enable")
                elif action == "delete":
                    if not to_trash(self.registry.sites_dir / f"{key}.yaml"):
                        raise ToolError("It could not go to the Recycle Bin, so it was not deleted.")
                    self.registry.delete(key)
                else:
                    self.registry.save(cfg)
                    self.registry.sites[key] = cfg
                self._refresh_sites()

                def undo() -> None:
                    self.registry.put_back(key, was)
                    self._refresh_sites()
                return {"site": key, **({"next": "Try it with get_manga and a manga address from this site."} if cfg else {})}, undo
            return self.desk.act("sites", who, run, words[action], lines, site=old.name if old else cfg.name)
        return self.ai.ui(go)
