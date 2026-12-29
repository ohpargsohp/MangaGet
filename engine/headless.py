"""
engine/headless.py — 無頭版：MangaGet.exe --headless，只有引擎，沒有視窗

AI 或指令叫 MangaGet、而視窗沒開的時候，core/mcp.py 會叫起這一個。跟視窗用同一把鎖（.lock），所以永遠只有一個在做事：
  使用者打開視窗    視窗先請它讓位（AiPort.leave）；它記下正在抓的，停好就結束，視窗接著抓
  沒事做一陣子      自己結束
  要先問使用者的    沒有畫面可以問，先記著，等視窗打開再問（見 core/ai_desk.py）
不載入 QtWidgets，沒有人登入時也能跑（例如 Windows 的工作排程器）。
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QObject, Qt, QTimer

from core import desktop, i18n
from core.i18n import tr
from core.spawn import program, spawn
from engine.ai_manage import AiManage
from engine.ai_tools import AiTools
from engine.base import Engine
from engine.cbz_work import CbzWork
from engine.rescan import RescanPart
from engine.verify_work import VerifyWork

IDLE = 600.0                # 沒事做幾秒後自己結束
OPENING = 1.5               # Linux：視窗多久還在，才算有在打開
NO_SCREEN = ("MangaGet couldn't open its window from here. Ask the user to open MangaGet themselves. Everything that doesn't need the window "
             "still works.")
LOOK = 5000                 # 每隔幾毫秒看一次有沒有事做


def on_desktop() -> bool:
    """有沒有人登入、看得到視窗。工作排程器設成「沒登入也執行」時，是在看不到的地方跑（session 0）。"""
    if sys.platform != "win32":
        desktop.join()          # 使用者可能剛剛才登入，再找一次
        return desktop.has_screen()
    import ctypes
    session = ctypes.c_ulong()
    ok = ctypes.windll.kernel32.ProcessIdToSessionId(ctypes.windll.kernel32.GetCurrentProcessId(), ctypes.byref(session))
    return not ok or session.value != 0


class Headless(QObject, Engine, CbzWork, VerifyWork, RescanPart, AiTools, AiManage):
    def __init__(self, base_dir: Path):
        super().__init__()
        self._open_settings(base_dir)
        i18n.use(self._settings.get("language") or "zh")
        self._open_engine()
        self.desk.screen, self.ai.headless = False, True
        self.ai.leave.connect(self.leave, Qt.QueuedConnection)
        self._idle_since = time.monotonic()
        self._idle_timer = QTimer(self, interval=LOOK)
        self._idle_timer.timeout.connect(self._idle_look)

    def begin(self) -> None:
        self._carry_on()
        self.ai.start()             # 都準備好了才開門
        self._idle_timer.start()

    def working(self) -> bool:
        return bool(any(t._submitted for t in self.dl.tasks) or self._verifying or self.maker.left() or self._checker is not None
                    or self.ai.asking or (self.rescan is not None and (self.rescan.scanning or self.rescan.applying)))

    def _idle_look(self) -> None:
        if self.working():
            self._idle_since = time.monotonic()
        elif time.monotonic() - max(self._idle_since, self.ai.used) > IDLE:
            self._log(tr("沒有事做，無頭版結束"))
            self.leave()

    def leave(self) -> None:
        """收拾好就結束。正在抓的記下來，接手的那一個會接著抓。"""
        if self._closing:
            return
        self._idle_timer.stop()
        self._note_running()
        self._shut_engine()
        QCoreApplication.quit()

    def _show_me(self) -> dict:
        if not on_desktop():
            if sys.platform == "win32":
                return {"status": "nobody_signed_in", "next": "Nobody is signed in to Windows, so there is no screen to show it on."}
            return {"status": "no_screen", "next": NO_SCREEN}
        if getattr(sys, "frozen", False):
            window = spawn(program(self.base_dir))
        else:
            window = spawn(Path(sys.executable), str(self.base_dir / "main.py"), cwd=self.base_dir)
        if desktop.LINUX:
            try:                    # 螢幕不讓它用的話，會馬上自己關掉。不要跟 AI 說「正在打開」
                window.wait(OPENING)
                return {"status": "did_not_open", "next": NO_SCREEN}
            except subprocess.TimeoutExpired:
                pass
        return {"status": "opening", "next": "The window takes over in a few seconds. Requests waiting for the user will be shown there."}
