"""trash.py — 刪檔案的唯一出口：只丟資源回收筒，丟不進去就不刪"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QFile


def to_trash(path: Path) -> bool:
    """回傳有沒有成功。Windows 的回收筒放不下、或是網路磁碟機沒有回收筒時會失敗，檔案原封不動。"""
    ok = QFile.moveToTrash(str(path))
    return bool(ok[0] if isinstance(ok, tuple) else ok) and not Path(path).exists()


def why_not(folder: Path, keep: list[Path]) -> bool:
    """
    這個資料夾不能整個刪掉嗎？磁碟根目錄、使用者資料夾、下載根目錄、MangaKit 自己，或包住它們的上層都不行。
    紀錄裡的路徑可能是舊的或寫錯的，所以每次都要檢查。
    """
    folder = Path(folder)
    if not folder.is_absolute() or folder.is_symlink() or not folder.is_dir():
        return True
    real = folder.resolve()
    guarded = [Path.home(), Path(real.anchor), *keep]
    return any(real == g or real in g.parents for g in (p.resolve() for p in guarded))
