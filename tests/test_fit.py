"""給 AI 的回答太長時：從清單後面一筆一筆拿掉，不切文字，也要說少了什麼、怎麼看剩下的。"""

import io
import json
import unittest

from core import mcp
from core.ai_fit import LIMIT, fit, size
from core.ai_tools import REMIND, REMIND_KEY
from tests.helper import Case


def shelf(n: int, offset: int = 0, limit: int = 200) -> dict:
    rows = [{"id": f"https://example.com/{i}", "title": f"漫畫{i}" * 12, "site": "假站", "downloaded_chapters": i,
             "new_chapters": {"count": 3, "others": ["特別篇一", "特別篇二"]}} for i in range(n)]
    page = rows[offset:offset + limit]
    return {REMIND_KEY: REMIND, "total": n, "more": n - offset - len(page), "note": "n", "manga": page}


class FitTest(Case):
    def test_short_answers_are_untouched(self):
        for r in (shelf(20), {"status": "done"}, None, [1, 2]):
            self.assertIs(fit("list_shelf", {}, r), r)

    def test_reading_page_by_page_misses_nothing(self):
        """照它說的 offset 一直看下去，每一部都要看到，而且只看到一次。"""
        seen, offset, answers = [], 0, 0
        while True:
            r = fit("list_shelf", {"offset": offset, "limit": 200}, shelf(450, offset))
            self.assertLessEqual(size(r), LIMIT)
            self.assertEqual((next(iter(r)), r["total"], r["note"]), (REMIND_KEY, 450, "n"), "提醒和總數不能動")
            seen += [m["id"] for m in r["manga"]]
            answers += 1
            if not r["more"]:
                break
            if "left_out" in r:
                self.assertIn(f"offset={len(seen)} ", r["about_left_out"])
            offset = len(seen)
        self.assertEqual(seen, [m["id"] for m in shelf(450)["manga"]] + [m["id"] for m in shelf(450, 200)["manga"]] + [
            m["id"] for m in shelf(450, 400)["manga"]])
        self.assertGreater(answers, 3)

    def test_the_longest_list_goes_first(self):
        r = {"downloads": [{"title": "字" * 300, "task": i} for i in range(100)], "finished": [{"task": 1}, {"task": 2}], "next": "Wait."}
        got = fit("get_status", {}, r)
        self.assertEqual((got["finished"], got["next"], list(got["left_out"])), (r["finished"], "Wait.", ["downloads"]))
        self.assertEqual(len(got["downloads"]) + got["left_out"]["downloads"], 100)
        self.assertEqual(len(r["downloads"]), 100, "原本的不能改到")

    def test_task_numbers_never_disappear(self):
        tasks = [{"task": i, "title": "字" * 200, "queued": {"count": 9, "others": ["話" * 50] * 9}} for i in range(300)]
        got = fit("download_new", {}, {"status": "done", "tasks": tasks, "next": "Wait."})
        self.assertEqual([t["task"] for t in got["tasks"]], list(range(300)), "沒有編號就再也問不到進度")
        self.assertLessEqual(size(got), LIMIT)
        self.assertIn("next", got)

    def test_what_was_done_is_not_sent_again(self):
        """已經做了的事，不能叫 AI「少問一點」：它會以為沒做成，再送一次。只是看看的才可以。"""
        long = {"status": "done", "queued": ["第一話" * 20] * 900}
        for tool, args, done in (("download_new", {}, True), ("use_other_site", {}, True), ("edit_shelf", {"action": "add"}, True),
                                 ("check_request", {}, True), ("rescan_sources", {"action": "apply"}, True),
                                 ("rescan_sources", {"action": "result"}, False), ("review_new", {"action": "list"}, False),
                                 ("search_manga", {}, False)):
            got = fit(tool, args, long)
            self.assertLessEqual(size(got), LIMIT)
            self.assertEqual(("do not send it again" in got["about_left_out"], "Ask for less" in got["about_left_out"]), (done, not done), (tool, args))

    def test_failures_stay(self):
        bad = [{"title": "字" * 60, "problem": "p" * 100} for _ in range(60)]       # 比另一份短或長都一樣要留
        for n in (90, 2000):
            got = fit("download", {}, {"status": "done", "problems": bad, "queued": ["話" * 100] * n})
            self.assertEqual((got["problems"], list(got["left_out"])), (bad, ["queued"]))
            self.assertLessEqual(size(got), LIMIT)

    def test_only_ai_apps_get_the_short_one(self):
        class Window:
            def ask(self, *_a, **_k):
                return {"result": shelf(200)}
        out = io.BytesIO()
        mcp.Server(self.dir, out, Window()).line(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "list_shelf", "arguments": {"limit": 200}}}).encode()).join(5)
        text = json.loads(out.getvalue())["result"]["content"][0]["text"]
        self.assertLessEqual(len(text), LIMIT)
        self.assertIn("left_out", json.loads(text))


if __name__ == "__main__":
    unittest.main()
