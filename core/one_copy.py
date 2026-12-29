"""
one_copy.py — 同一個資料夾同時只能開一個 MangaGet

兩個一起開，後存檔的會蓋掉先存的，書籤、書架和設定就不見了。放在不同資料夾的兩份各管各的，不受影響。
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QLockFile, QSysInfo

from . import desktop
from .i18n import tr


class OneCopy:
    def __init__(self, base_dir: Path):
        self._lock = QLockFile(str(Path(base_dir) / ".lock"))
        self._lock.setStaleLockTime(0)      # 不看時間，只看那個程式還在不在；當機留下的鎖會自動清掉

    def take(self) -> bool:
        """可以開就回 True。鎖檔寫不進去（唯讀資料夾）也照樣開，頂多沒有這層保護。"""
        if self._lock.tryLock(200):
            return True
        if self._lock.error() != QLockFile.LockError.LockFailedError:
            return True
        if self.elsewhere():        # 隨身碟在別台電腦當機留下的
            try:
                Path(self._lock.fileName()).unlink(missing_ok=True)
            except OSError:         # 刪不掉表示真的有人開著（例如網路硬碟上的）
                return False
            return self._lock.tryLock(200)
        return False

    def elsewhere(self) -> bool:
        """鎖是不是別台電腦的。Windows 自己回報的電腦名稱大小寫就不一致，不能直接比。"""
        host = self.holder()[1]
        return bool(host) and host.casefold() != QSysInfo.machineHostName().casefold()

    def holder(self) -> tuple[int, str]:
        """現在是誰開著：（程式編號, 電腦名稱）。"""
        info = self._lock.getLockInfo()
        values = [v for v in info if not isinstance(v, bool)] if isinstance(info, tuple) else []
        return (int(values[0]), str(values[1])) if len(values) >= 2 else (0, "")

    @staticmethod
    def message() -> str:
        return tr("MangaGet 已經開著了。")

    def show_other(self) -> bool:
        """把已經開著的那個視窗叫到最前面。"""
        pid, _host = self.holder()
        if not pid or self.elsewhere():
            return False
        if sys.platform != "win32":
            return desktop.raise_window(pid)
        try:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.windll.user32
            found: list[int] = []

            @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            def look(hwnd, _):
                owner = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
                if owner.value == pid and user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd):
                    found.append(hwnd)
                return not found
            user32.EnumWindows(look, 0)
            if not found:
                return False
            if user32.IsIconic(found[0]):
                user32.ShowWindow(found[0], 9)          # SW_RESTORE
            return bool(user32.SetForegroundWindow(found[0]))
        except Exception:  # noqa: BLE001  叫不出來就改用訊息說明
            return False
