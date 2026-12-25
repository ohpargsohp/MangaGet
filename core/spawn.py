"""spawn.py — 打開另一個 MangaGet，讓它自己活著，不跟著我們一起結束"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def spawn(exe: Path, *args: str, cwd: Path | None = None, leave_job: bool = False) -> subprocess.Popen:
    """
    PyInstaller 會把自己的設定留給子程式，要先清掉，不然它會去找舊的檔案。
    leave_job：有的 AI 程式把它叫起來的全部綁成一組，自己關掉時一起結束；從那裡打開視窗要先脫離那一組。
    """
    env = {k: v for k, v in os.environ.items() if not k.startswith("_PYI") and k != "_MEIPASS2"}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    more = dict(cwd=str(cwd or exe.parent), env=env, close_fds=True,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if sys.platform != "win32":
        return subprocess.Popen([str(exe), *args], **more)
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
                if not args:                    # 檔案總管不能帶參數
                    return subprocess.Popen(["explorer.exe", str(exe)], **more, creationflags=flags)
        return subprocess.Popen([str(exe), *args], **more, creationflags=flags)
    finally:
        kernel.SetDllDirectoryW(now.value or None)
