"""spawn.py — 打開另一個 MangaGet，讓它自己活著，不跟著我們一起結束"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def windows(name: str) -> str:
    """Windows 內建的程式要寫完整路徑：只寫名稱的話，Windows 會先看目前所在的資料夾，可能打開別人放的同名檔案。"""
    return str(Path(os.environ.get("SystemRoot") or r"C:\Windows") / name)    # noqa: SIM112  Windows 就是這樣寫


def spawn(exe: Path, *args: str, cwd: Path | None = None, leave_job: bool = False,
          note: Path | None = None) -> subprocess.Popen:
    """
    PyInstaller 會把自己的設定留給子程式，要先清掉，不然它會去找舊的檔案。
    leave_job：有的 AI 程式把它叫起來的全部綁成一組，自己關掉時一起結束；從那裡打開的要先脫離那一組。
    note：請檔案總管代開時帶不了參數，改成留下這個檔案，打開的那一個自己會看。
    """
    env = {k: v for k, v in os.environ.items() if not k.startswith("_PYI") and k != "_MEIPASS2"}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    more = dict(cwd=str(cwd or exe.parent), env=env, close_fds=True,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if sys.platform != "win32":
        return subprocess.Popen([str(exe), *args], **more, start_new_session=True)     # 自成一組，才不會被一起結束
    import ctypes
    kernel, now = ctypes.windll.kernel32, ctypes.create_unicode_buffer(32768)
    flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
    kernel.GetDllDirectoryW(len(now), now)
    kernel.SetDllDirectoryW(None)               # 這個也會傳給子程式；開好就還原，自己可能還要用
    try:
        if leave_job:
            try:
                return subprocess.Popen([str(exe), *args], **more, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB)
            except OSError:                     # 那一組不准脫離：請檔案總管幫忙開，就不算是那一組的
                if note is not None:
                    note.touch()
                if note is not None or not args:
                    return subprocess.Popen([windows("explorer.exe"), str(exe)], **more, creationflags=flags)
        return subprocess.Popen([str(exe), *args], **more, creationflags=flags)
    finally:
        kernel.SetDllDirectoryW(now.value or None)
