"""
guard_check.py — 測試真的看得住防護嗎？一次拿掉一道，測試就該失敗

    python tools/guard_check.py          全部
    python tools/guard_check.py --list   只列出有哪些

測試都通過，只能說「現在沒壞」；拿掉防護測試還是通過的話，那個測試就是擺好看的。
每一道都在暫存的副本裡做：先跑原本的（要通過），再改掉一行跑同一個測試（要失敗）。這個資料夾裡的檔案不會動到。
編號跟 docs/AI-SECURITY.md 的對照表一樣。改了防護的程式，這裡的原文也要跟著改，tests/test_docs.py 會檢查。
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent.parent
NEEDED = ("core", "engine", "gui", "plugins", "sites", "assets", "tests")       # 跑測試要用到的


class Guard(NamedTuple):
    id: str
    what: str           # 拿掉的是什麼
    file: str
    old: str            # 原本的程式，整個檔案只能有一個地方一樣
    new: str            # 換成這樣，防護就沒了
    test: str           # 這個測試要失敗


DESK, PORT, ARGS, MCP = "core/ai_desk.py", "core/ai_port.py", "core/ai_args.py", "core/mcp.py"
TOOLS, MANAGE = "engine/ai_tools.py", "engine/ai_manage.py"
GUARDS = (
    Guard("A1", "AI access is off until the user turns it on", TOOLS, 'self._ai_settings().get("on") is True',
          'self._ai_settings().get("on") is not False', "tests.test_ai.ToolTest.test_door"),
    Guard("A2", "Only this computer can connect", PORT, '_Http(("127.0.0.1", 0)', '_Http(("0.0.0.0", 0)', "tests.test_ai.ToolTest.test_door"),
    Guard("A3", "A caller needs the secret token", PORT,
          'known = hmac.compare_digest(self.headers.get("Authorization", "").encode("utf-8", "replace"), want)', "known = True",
          "tests.test_ai.ToolTest.test_door"),
    Guard("A4", "Requests from web pages are refused", PORT,
          'web = self.headers.get("Origin") is not None or self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}"', "web = False",
          "tests.test_ai.ToolTest.test_web_pages_are_blocked"),
    Guard("B1", "Ask me: nothing happens before the user allows it", DESK, 'ask = self.level(permit) == "ask" and not', "ask = False and not",
          "tests.test_ai.DeskTest.test_ask"),
    Guard("B2", "An unreadable permission counts as off", DESK, 'how if how in LEVELS else "off"', 'how if how in LEVELS else "do"',
          "tests.test_ai.DeskTest.test_off"),
    Guard("B3", "Risky permissions start as Ask me", DESK, '"source": "ask", "delete": "ask", "settings": "ask", "sites": "ask"',
          '"source": "do", "delete": "do", "settings": "do", "sites": "do"', "tests.test_verify.ManageTest.test_delete"),
    Guard("B4", "Permissions loosened from outside are held back", TOOLS, "if (safe := stricter(now, was)) != now:", "if (safe := now) != now:",
          "tests.test_ai.GuardTest.test_changed_outside"),
    Guard("B5", "AI access switched on from outside is held back", DESK, '"on": ai.get("on") is True', '"on": ai.get("on") is not False',
          "tests.test_ai.GuardTest.test_switched_on_outside"),
    Guard("B6", "Age is confirmed only after the user turned it on", "plugins/manhuagui.py", "if cfg._adult:", "if True:",
          "tests.test_sites.ManhuaguiTest.test_age_is_confirmed_only_when_the_user_turned_it_on"),
    Guard("B7", "DM5: age is confirmed only after the user turned it on", "plugins/dm5.py", "if not cfg._adult and _GATE.search(html):", "if False:",
          "tests.test_dm5.Dm5Test.test_age_is_confirmed_only_when_the_user_turned_it_on"),
    Guard("C1", "Many small requests add up", DESK, "heap = many > 0 and did + many > limit", "heap = many > limit",
          "tests.test_ai.GuardTest.test_shelf_cannot_be_emptied_in_pieces"),
    Guard("C2", "Large deletions always ask", DESK, "if ask or big or heap:", "if ask or big:", "tests.test_ai.DeskTest.test_deleting_many_always_asks"),
    Guard("C3", "A refused request cannot be repeated at once", DESK, "NAG = 600.0", "NAG = 0.0", "tests.test_ai.DeskTest.test_no_means_no"),
    Guard("C4", "Clearing the log does not reset the hourly count", DESK, "if (rest := n - self.alone(p)) > 0:", "if (rest := 0) > 0:",
          "tests.test_ai.DeskTest.test_count_survives_clearing_and_crowding_out"),
    Guard("C5", "A setting the user just changed is not overwritten", MANAGE,
          "if [s[3] for s in self._ai_steps(args)] != [s[3] for s in steps]:", "if False:",
          "tests.test_verify.ManageTest.test_your_own_change_is_not_overwritten"),
    Guard("C6", "A site the user just changed is not overwritten", MANAGE, "if (was := self._ai_site_text(key)) != seen:",
          "if (was := self._ai_site_text(key)) and False:", "tests.test_verify.ManageTest.test_your_own_site_change_is_not_overwritten"),
    Guard("D1", "Deleting files and managing sites are asked only in MangaGet's window", DESK, 'WINDOW_ONLY = ("delete", "sites")', "WINDOW_ONLY = ()",
          "tests.test_ai.DeskTest.test_what_is_never_asked_there"),
    Guard("D2", "An answer from an AI app needs its one-time key", DESK,
          "(r.key and not hmac.compare_digest(r.key.encode(), key.encode()))", "False", "tests.test_ai.DeskTest.test_asked_inside_the_ai_app"),
    Guard("D3", "An answer counts only for the exact request", DESK, "r.call != (tool, args) or ", "", "tests.test_ai.DeskTest.test_asked_inside_the_ai_app"),
    Guard("E1", "Website text cannot add lines to a question", DESK,
          'c if c.isprintable() else " " for c in _BLANK.sub("", value)).split())', "c for c in value).split(' '))",
          "tests.test_words.OneLineTest"),
    Guard("E2", "Website text reaches the AI with a reminder", PORT, "if name in SITE_WORDS and", "if False and",
          "tests.test_words.SiteWordsTest.test_reminder_comes_first"),
    Guard("E3", "Chapters held back as suspicious always ask", TOOLS,
          'return self.desk.confirm("download", who, run, "抓 {m} 部突然多出來的 {n} 話", lines, m=',
          'return self.desk.act("download", who, run, "抓 {m} 部突然多出來的 {n} 話", lines, m=',
          "tests.test_care.CareWindowTest.test_ai_is_told_and_the_user_is_always_asked"),
    Guard("E4", "A title cannot end its own quotation marks", DESK, 'one_name(v) if k == "title" else one_line(v)', "one_line(v)",
          "tests.test_words.OneLineTest.test_a_name_cannot_close_its_own_quotes"),
    Guard("F1", "Protected folders cannot be deleted", "core/trash.py", "return any(real == g or real in g.parents for g in (p.resolve() for p in guarded))",
          "return False", "tests.test_manage.TrashTest"),
    Guard("F2", "Network and relative paths are refused", MANAGE,
          'if text.startswith(("\\\\\\\\", "//")) or not Path(text).is_absolute() or ".." in Path(text).parts:', "if False:",
          "tests.test_verify.ManageTest.test_settings"),
    Guard("F3", "System folders and MangaGet's own folders are refused", MANAGE,
          "if here == home or aside or any(here[:len(p)] == p for p in map(parts, [*own, *system])):", "if False:",
          "tests.test_ai.GuardTest.test_folders"),
    Guard("F4", "A new site cannot take over other sites' addresses", MANAGE,
          'if cfg.matches("https://nothing.invalid/a/1") or any(cfg.matches(c.base_url + p) for c in others for p in ("/", "/a/1")):', "if False:",
          "tests.test_verify.ManageTest.test_sites"),
    Guard("F5", "Addresses from a website cannot point to the user's own network", "core/http_gateway.py",
          "if host := points_inside(request.url, self.home, look_up=direct):", 'if host := "":',
          "tests.test_hostile.GatewayTest.test_images_cannot_point_to_the_users_network"),
    Guard("F6", "Pages and images have a size limit", "core/http_gateway.py", "    if size > limit:\n", "    if False:\n",
          "tests.test_hostile.GatewayTest.test_pages_have_a_limit"),
    Guard("F7", "An address must start with the site's own domain", "core/site_registry.py", "return any(m.start() <= start or", "return any(True or",
          "tests.test_hostile.AddressTest.test_an_address_must_start_with_the_site"),
    Guard("F8", "Qt opens only ordinary pictures, never SVG from a website", "gui/covers.py", "reader.setAutoDetectImageFormat(False)",
          "reader.setDecideFormatFromContent(True)", "tests.test_images.CoverTest.test_only_ordinary_pictures_are_opened"),
    Guard("G1", "AI cannot see proxy addresses or passwords", MANAGE, '"uses_proxy": self.proxies.route(c.key).own',
          '"uses_proxy": self.proxies.route(c.key).own and self.proxies.route(c.key).proxy.url()', "tests.test_proxy.PageTest.test_ai_only_sees_whether"),
    Guard("G2", "An update that does not match its SHA-256 is not installed", "core/updater.py", "if digest.hexdigest() != new.sha256:", "if False:",
          "tests.test_updater.PrepareTest.test_nothing_is_left_when_it_fails"),
    Guard("G3", "Error messages never show the proxy address", "core/http_gateway.py", "last_exc = exc = trouble or route.safe(exc)",
          "last_exc = exc = trouble or exc", "tests.test_proxy.WayTest.test_errors_never_show_the_address"),
    Guard("G4", "AI does not get the raw text of unexpected errors", PORT, "if isinstance(exc, FOR_AI):", "if True:",
          "tests.test_ai.GuardTest.test_raw_errors_never_reach_ai"),
    Guard("H1", "The log says who allowed an action and why it failed", DESK,
          'r.row.update({"state": state, **({"by": r.by} if r.by else {}), **({"error": why} if why else {})})', 'r.row.update({"state": state})',
          "tests.test_ai.DeskTest.test_log_says_which_ones_who_and_why"),
    Guard("H2", "The log says which manga were affected", DESK, 'row |= {"lines": list(lines[:KEEP_LINES])', 'row |= {"lines": []',
          "tests.test_ai.DeskTest.test_log_says_which_ones_who_and_why"),
    Guard("H3", "Requests that were turned away are logged", PORT, "if not call.logged:", "if False:",
          "tests.test_ai.GuardTest.test_what_was_not_done_is_logged_too"),
    Guard("H4", "Attempts with a wrong token are logged", PORT, "port._knock()", "pass", "tests.test_ai.ToolTest.test_door"),
    Guard("H5", "Every request has a number in both records", DESK, 'return call.ref if (call := self.context()) else ""', 'return ""',
          "tests.test_ai.GuardTest.test_every_request_has_a_number"),
    Guard("H6", "The log says which AI app connected", PORT, "if spec and (mark, app, spec) not in self._known:", "if False:",
          "tests.test_ai.GuardTest.test_log_says_which_app"),
    Guard("I1", "Arguments a tool does not have are refused", ARGS, "        if key not in props:\n", "        if False:\n",
          "tests.test_ai.GuardTest.test_unknown_arguments_are_refused"),
    Guard("I2", "A mistyped or empty list never means the whole shelf", PORT, "if bad := wrong(name, args):", "if bad := None:",
          "tests.test_ai.GuardTest.test_wrong_arguments_never_mean_everything"),
    Guard("I3", "Oversized messages are refused", MCP, "while raw := stream.readline(LINE + 1):", "while raw := stream.readline():",
          "tests.test_ai.TalkTest.test_too_long"),
    Guard("I4", "A request number still in use is refused", MCP, "if busy in self._busy:", "if False:", "tests.test_ai.TalkTest.test_same_id_twice"),
)


def run(at: Path, test: str) -> tuple[bool, str]:
    """回傳（有沒有通過, 最後一行說什麼）。"""
    env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1", QT_QPA_PLATFORM="offscreen")
    try:
        p = subprocess.run([sys.executable, "-m", "unittest", test], cwd=at, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           encoding="utf-8", errors="replace", timeout=180, check=False)
    except subprocess.TimeoutExpired:
        return False, "timed out"
    last = next((x for x in reversed(p.stdout.splitlines()) if re.match(r"(OK|FAILED)\b", x)), "")
    return p.returncode == 0 and last.startswith("OK"), last or "no result"


def check(g: Guard) -> tuple[Guard, bool, str]:
    with tempfile.TemporaryDirectory(prefix="guard-", ignore_cleanup_errors=True) as tmp:
        at = Path(tmp)
        for name in NEEDED:
            shutil.copytree(ROOT / name, at / name, ignore=shutil.ignore_patterns("__pycache__"))
        for f in ROOT.glob("*.*"):
            if f.is_file() and f.suffix in (".py", ".md", ".txt", ".toml", ".spec"):
                shutil.copy2(f, at)
        ok, said = run(at, g.test)
        if not ok:
            return g, False, f"the test does not pass to begin with ({said})"
        text = (at / g.file).read_text(encoding="utf-8")
        if text.count(g.old) != 1:
            return g, False, f"cannot find the guard in {g.file}"
        broken = text.replace(g.old, g.new)
        compile(broken, g.file, "exec")                 # 改到不能跑的話，測試失敗不算數
        (at / g.file).write_text(broken, encoding="utf-8")
        ok, said = run(at, g.test)
        good = not ok and said.startswith("FAILED")
        return g, good, f"caught: {said}" if good else f"NOT CAUGHT ({said})"


def main() -> int:
    if "--list" in sys.argv:
        for g in GUARDS:
            print(f"{g.id}  {g.what}\n    {g.file}  {g.test}")
        return 0
    start, bad = time.monotonic(), 0
    print(f"Removing {len(GUARDS)} safeguards, one at a time, in a temporary copy\n")
    with ThreadPoolExecutor(max(2, (os.cpu_count() or 2) // 2)) as pool:
        for g, good, said in pool.map(check, GUARDS):
            bad += not good
            print(f"{'ok  ' if good else 'FAIL'}  {g.id}  {g.what}\n            {said}", flush=True)
    print(f"\n{len(GUARDS) - bad} of {len(GUARDS)} removals were caught by the tests, {time.monotonic() - start:.0f} seconds")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
