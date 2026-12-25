"""
moving.py — v25 改名：MangaKit → MangaGet

兩種升級方式都要接得上：
  把新版蓋到舊資料夾   資料本來就在，只要收掉舊的 MangaKit.exe，日誌改成新名字
  解壓縮成新資料夾     附近找得到舊的 MangaKit，就問要不要把書架、書籤和設定複製過來

只複製，不搬走、不刪掉舊資料夾裡的任何東西；漫畫的圖留在原地，書架記的是完整路徑。
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

OLD_EXE = "MangaKit.exe"
FILES = ("settings.json", "shelf.json", "bookmarks.json", "history.json", "updates.json", "tasks.json", "intros.json", "cbz.json")
FOLDERS = ("sites", "plugins", "cache")


def rename_logs(base: Path) -> None:
    for old in list(base.glob("mangakit*.log*")):
        new = old.with_name(old.name.replace("mangakit", "mangaget", 1))
        try:
            if not new.exists():
                old.rename(new)
        except OSError:         # 舊的還開著：留著就好
            pass


def drop_old_exe(base: Path) -> bool:
    """舊的執行檔配上新的 _internal 會打不開或跑出舊畫面，留著只會點錯。"""
    old = base / OLD_EXE
    try:
        if old.is_file() and (base / "MangaGet.exe").is_file():
            old.unlink()
            return True
    except OSError:
        pass
    return False


def find_old(base: Path) -> Path | None:
    """這裡還沒有任何資料，而且上一層或隔壁有用過的 MangaKit：回傳最近用過的那個。"""
    if any((base / f).exists() for f in FILES):
        return None
    near = [base.parent]
    try:
        near += [d for d in base.parent.iterdir() if d.is_dir() and d != base]
    except OSError:
        pass
    used = []
    for d in near:
        try:
            if (d / OLD_EXE).is_file() and (d / "settings.json").is_file():
                used.append((max((d / f).stat().st_mtime for f in FILES if (d / f).exists()), d))
        except OSError:
            continue
    return max(used)[1] if used else None


def bring_over(old: Path, base: Path) -> None:
    for name in FILES:
        if (old / name).is_file():
            shutil.copy2(old / name, base / name)
    for name in FOLDERS:
        if (old / name).is_dir():
            shutil.copytree(old / name, base / name, dirs_exist_ok=True)
    # 沒改過下載位置的，漫畫在舊資料夾的 Comic 裡：繼續放那裡
    try:
        settings = json.loads((base / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        settings = {}
    if isinstance(settings, dict) and not settings.get("download_root"):
        settings["download_root"] = str(old / "Comic")
        (base / "settings.json").write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
