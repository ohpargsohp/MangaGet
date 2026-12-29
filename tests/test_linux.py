"""Linux 桌面的幾件事：設定檔只有自己讀得到、找到螢幕、應用程式選單、通知。Windows 上不跑。"""

import os
import stat
import subprocess
import sys
import unittest
from unittest import mock

from core import desktop, safe_json
from tests.helper import REAL_NOTIFY, Case


def mode(path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


@unittest.skipIf(sys.platform == "win32", "Windows 的資料夾本來就分帳號")
class PrivateTest(Case):
    def test_settings_are_never_readable_by_others(self):
        """代理的密碼在裡面。連寫到一半的 .tmp 都不行，所以看的是建檔那一刻。"""
        self.addCleanup(os.umask, os.umask(0o022))
        path, seen, real = self.dir / "settings.json", [], os.fsync

        def look(fd):
            seen.append(stat.S_IMODE(os.fstat(fd).st_mode))
            real(fd)
        with mock.patch("core.safe_json.os.fsync", look):
            safe_json.save(path, {"a": 1})
            safe_json.save(path, {"a": 2})
        self.assertEqual(set(seen), {0o600})
        self.assertEqual({p.name: mode(p) for p in self.dir.iterdir()}, {"settings.json": 0o600, "settings.json.bak": 0o600})
        safe_json.save(self.dir / "shelf.json", [])
        self.assertEqual(mode(self.dir / "shelf.json"), 0o644, "其他的照平常")

    def test_old_files_are_fixed_when_opened(self):
        for name in ("settings.json", "settings.json.bak", "settings.json.broken", "shelf.json"):
            (self.dir / name).write_text("{}")
            (self.dir / name).chmod(0o644)
        safe_json.keep_private(self.dir / "settings.json")
        self.assertEqual({p.name: mode(p) for p in self.dir.iterdir()},
                         {"settings.json": 0o600, "settings.json.bak": 0o600, "settings.json.broken": 0o600, "shelf.json": 0o644})


@unittest.skipUnless(desktop.LINUX, "只有 Linux 要這樣找")
class DesktopTest(Case):
    def join(self, said: str, **env) -> dict:
        env = {"XDG_RUNTIME_DIR": str(self.dir), "PATH": os.environ["PATH"]} | env
        with mock.patch.dict(os.environ, env, clear=True), mock.patch("core.desktop.subprocess.run") as run:
            run.return_value.stdout = said
            desktop.join()
            return dict(os.environ) | {"asked": run.called, "screen": desktop.has_screen()}

    def test_finds_the_screen_when_started_without_one(self):
        """MCP 官方套件在 Linux 上只傳 HOME、PATH 那幾個。"""
        said = "DISPLAY=:1\nXAUTHORITY=/run/user/1/x\nDBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1/bus\nLD_PRELOAD=/evil.so\nHOME=/other\n"
        got = self.join(said, HOME="/mine")
        self.assertEqual((got["DISPLAY"], got["XAUTHORITY"], got["screen"]), (":1", "/run/user/1/x", True))
        self.assertEqual((got["HOME"], got.get("LD_PRELOAD")), ("/mine", None), "只拿螢幕要用的那幾個")
        self.assertEqual(self.join(said, DISPLAY=":0")["DISPLAY"], ":0", "已經有的不蓋掉")
        self.assertFalse(self.join(said, DISPLAY=":0", DBUS_SESSION_BUS_ADDRESS="x")["asked"], "都有就不用問")

    def test_nobody_signed_in(self):
        self.assertFalse(self.join("PATH=/bin\n")["screen"])
        self.assertFalse(self.join("DISPLAY=:1\n", XDG_RUNTIME_DIR=str(self.dir / "none"))["screen"])

    def test_no_window_to_raise(self):
        with mock.patch.dict(os.environ, {"DISPLAY": ":987"}):
            self.assertFalse(desktop.raise_window(os.getpid()))

    def test_menu_entry(self):
        """資料夾叫什麼名字都要打得開，也不能變成別的指令。"""
        with mock.patch.dict(os.environ, {"XDG_DATA_HOME": str(self.dir / "share")}):
            for folder in ("/home/me/MangaGet", '/a b/漫畫 "x" $(touch y) `z` 100% \\n'):
                command = [f"{folder}/MangaGet"]
                self.assertFalse(desktop.in_menu(command))
                desktop.add_to_menu(command, b"png")
                self.assertTrue(desktop.in_menu(command))
                line = next(x for x in desktop.entry_file().read_text(encoding="utf-8").splitlines() if x.startswith("Exec="))
                once = line[5:].replace("\\\\", "\\")              # 設定檔那一層
                got = subprocess.run(["/bin/sh", "-c", f"printf %s {once}"], capture_output=True, text=True, check=True).stdout
                self.assertEqual([got.replace("%%", "%")], command)
            self.assertFalse(desktop.in_menu(["/moved/MangaGet"]), "搬過家就不算")
            with self.assertRaises(OSError):
                desktop.add_to_menu(["/a\nExec=evil"], b"png")
            desktop.remove_from_menu()
            desktop.remove_from_menu()
            self.assertEqual([p for p in (self.dir / "share").rglob("*") if p.is_file()], [])

    def test_notification_says_when_it_could_not(self):
        tool = self.dir / "notify-send"
        for code, ok in ((0, True), (1, False)):
            tool.write_text(f"#!/bin/sh\nexit {code}\n")
            tool.chmod(0o755)
            with mock.patch("core.notify.shutil.which", return_value=str(tool)):
                self.assertEqual(REAL_NOTIFY("a", "b"), ok)
