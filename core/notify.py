"""
notify.py — 在畫面右下角跳一則通知

  show(title, text, click)   跳一則；回傳有沒有真的交給系統。click 是使用者點了通知要做什麼
  clear()                    收掉右下角的小圖示，程式要結束時用

視窗版和無頭版都用這一個，所以不能用 QtWidgets 的 QSystemTrayIcon（無頭版不載入它），直接叫 Windows 的 Shell_NotifyIcon。
Windows 規定通知要掛在一個小圖示下面：跳的時候才放，STAY 秒後收掉。使用者開了「專注輔助」時不會跳出來，這是他自己選的。
Linux 用桌面自己的 notify-send，沒有就算了。Mac 沒有做。
只能在主執行緒用：Windows 把「點了通知」送給建立視窗的那條執行緒，由 Qt 的事件迴圈轉過來。
"""

from __future__ import annotations

import html
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QTimer

STAY = 30_000               # 小圖示留幾毫秒；太早收，通知會跟著不見
TITLE, TEXT = 63, 255       # Windows 規定的長度
_icon = None                # 有小圖示的時候才有


def show(title: str, text: str, click: Callable[[], None] | None = None) -> bool:
    global _icon
    try:
        if sys.platform == "win32":
            if _icon is None:
                _icon = _Icon()
            return _icon.say(title[:TITLE], text[:TEXT], click)
        if sys.platform.startswith("linux") and (tool := shutil.which("notify-send")):
            say = subprocess.Popen([tool, "-a", "MangaGet", title, html.escape(text)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, start_new_session=True)
            try:
                return say.wait(1) == 0             # 沒有桌面的話馬上就會說不行；慢的不等它
            except subprocess.TimeoutExpired:
                return True
    except OSError:
        pass
    return False


def clear() -> None:
    if _icon is not None:
        _icon.hide()


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes as w

    _user, _shell = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("shell32", use_last_error=True)
    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _RESULT = ctypes.c_ssize_t
    _PROC = ctypes.WINFUNCTYPE(_RESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)

    class _Class(ctypes.Structure):
        _fields_ = [("style", w.UINT), ("proc", _PROC), ("a", ctypes.c_int), ("b", ctypes.c_int), ("instance", w.HINSTANCE),
                    ("icon", w.HANDLE), ("cursor", w.HANDLE), ("back", w.HANDLE), ("menu", w.LPCWSTR), ("name", w.LPCWSTR)]

    class _Data(ctypes.Structure):
        """NOTIFYICONDATAW"""
        _fields_ = [("size", w.DWORD), ("hwnd", w.HWND), ("id", w.UINT), ("flags", w.UINT), ("message", w.UINT), ("icon", w.HANDLE),
                    ("tip", w.WCHAR * 128), ("state", w.DWORD), ("state_mask", w.DWORD), ("text", w.WCHAR * 256), ("version", w.UINT),
                    ("title", w.WCHAR * 64), ("info", w.DWORD), ("guid", ctypes.c_byte * 16), ("big_icon", w.HANDLE)]

    _user.DefWindowProcW.argtypes, _user.DefWindowProcW.restype = [w.HWND, w.UINT, w.WPARAM, w.LPARAM], _RESULT
    _user.RegisterClassW.argtypes = [ctypes.POINTER(_Class)]
    _user.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, *[ctypes.c_int] * 4, w.HWND, w.HANDLE, w.HINSTANCE, w.LPVOID]
    _user.CreateWindowExW.restype = w.HWND
    _user.LoadIconW.argtypes, _user.LoadIconW.restype = [w.HINSTANCE, w.LPVOID], w.HANDLE
    _shell.Shell_NotifyIconW.argtypes, _shell.Shell_NotifyIconW.restype = [w.DWORD, ctypes.POINTER(_Data)], w.BOOL
    _shell.ExtractIconExW.argtypes = [w.LPCWSTR, ctypes.c_int, ctypes.POINTER(w.HANDLE), ctypes.POINTER(w.HANDLE), w.UINT]
    _kernel.GetModuleHandleW.argtypes, _kernel.GetModuleHandleW.restype = [w.LPCWSTR], w.HMODULE

    _ADD, _MODIFY, _DELETE = 0, 1, 2
    _HAS_MESSAGE, _HAS_ICON, _HAS_TIP, _HAS_INFO = 1, 2, 4, 16
    _OUR_ICON, _LARGE = 4, 32                       # 通知裡用我們自己的大圖示
    _CALL = 0x8000 + 1                              # WM_APP + 1：小圖示有事時送來的訊息
    _LEFT_UP, _CLICKED = 0x0202, 0x0405             # 點了小圖示、點了通知
    _ONLY_MESSAGES = -3                             # 看不見、只收訊息的視窗

    class _Icon:
        def __init__(self):
            self._click, self._shown = None, False
            self._proc = _PROC(self._heard)         # 要一直留著，被回收的話 Windows 一叫就當掉
            here = _kernel.GetModuleHandleW(None)
            cls = _Class(proc=self._proc, instance=here, name="MangaGetNotify")
            _user.RegisterClassW(ctypes.byref(cls))
            self._hwnd = _user.CreateWindowExW(0, cls.name, "MangaGet", 0, 0, 0, 0, 0, _ONLY_MESSAGES, None, here, None)
            if not self._hwnd:
                raise ctypes.WinError(ctypes.get_last_error())
            big, small = w.HANDLE(), w.HANDLE()
            own = Path(sys.executable) if getattr(sys, "frozen", False) else Path(__file__).parent.parent / "assets" / "icon.ico"
            _shell.ExtractIconExW(str(own), 0, ctypes.byref(big), ctypes.byref(small), 1)
            self._big = big.value
            self._small = small.value or _user.LoadIconW(None, 32512)       # 找不到就用 Windows 預設的
            self._timer = QTimer(singleShot=True, interval=STAY)
            self._timer.timeout.connect(self.hide)

        def _heard(self, hwnd, message, wp, lp):
            if message == _CALL and lp & 0xFFFF in (_LEFT_UP, _CLICKED):
                click = self._click
                self.hide()
                if click:
                    QTimer.singleShot(0, click)     # 等 Windows 這通電話講完再做
                return 0
            return _user.DefWindowProcW(hwnd, message, wp, lp)

        def _data(self, flags: int, **more) -> _Data:
            return _Data(size=ctypes.sizeof(_Data), hwnd=self._hwnd, id=1, flags=flags, **more)

        def say(self, title: str, text: str, click) -> bool:
            self._click = click
            if not self._shown:
                self._shown = bool(_shell.Shell_NotifyIconW(_ADD, ctypes.byref(self._data(
                    _HAS_MESSAGE | _HAS_ICON | _HAS_TIP, message=_CALL, icon=self._small, tip="MangaGet"))))
            if not self._shown:                     # 沒有桌面，例如沒人登入時跑的排程
                return False
            self._timer.start()
            return bool(_shell.Shell_NotifyIconW(_MODIFY, ctypes.byref(self._data(
                _HAS_INFO, title=title, text=text, info=_OUR_ICON | _LARGE if self._big else 1, big_icon=self._big))))

        def hide(self) -> None:
            self._timer.stop()
            if self._shown:
                _shell.Shell_NotifyIconW(_DELETE, ctypes.byref(self._data(0)))
                self._shown = False
