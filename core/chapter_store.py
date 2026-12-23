"""
chapter_store.py — 判斷「這一章在硬碟上到底齊不齊」

v8 以前只看「資料夾裡有沒有檔案」，下載到一半中斷的章節會被永遠當成已完成。
現在改成：整章確認齊全後，才在資料夾內寫一個 .done 標記；沒有標記的一律要核對。

本檔只碰檔案系統，不碰網路也不碰 Qt，方便單獨測試。
"""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

from .http_gateway import looks_like_image

MARKER = ".done"
_IMAGE = re.compile(r"^(\d+)\.(jpe?g|png|webp|gif)$", re.IGNORECASE)
_PART = re.compile(r"^\d+\.\w+\.part$")


def local_images(folder: Path) -> set[int]:
    """資料夾裡已經有的頁碼（001.jpg → 1）。空檔、錯誤頁面、.part 半成品都不算。"""
    have: set[int] = set()
    if not folder.is_dir():
        return have
    for f in folder.iterdir():
        m = _IMAGE.match(f.name)
        if not m:
            continue
        try:
            with open(f, "rb") as fh:
                if looks_like_image(fh.read(64)):
                    have.add(int(m.group(1)))
        except OSError:
            pass
    return have


def missing_pages(have: set[int], expected: int) -> list[int]:
    return [i for i in range(1, expected + 1) if i not in have]


def read_marker(folder: Path) -> dict | None:
    try:
        data = json.loads((folder / MARKER).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) and isinstance(data.get("images"), int) else None
    except (OSError, ValueError):
        return None


def is_complete(folder: Path) -> bool:
    """有標記、而且圖片真的還在（事後被刪掉幾張的話，會重新補齊）。純本機檢查，不連網。"""
    marker = read_marker(folder)
    return bool(marker) and not missing_pages(local_images(folder), marker["images"])


def quick_status(out_dir: Path, name: str, url: str) -> str:
    """給畫面用的快速狀態："done" 已確認齊全／"some" 有檔案但未確認／"" 沒下載。只看標記，不逐張檢查。"""
    n = 1
    while (folder := out_dir / (name if n == 1 else f"{name} ({n})")).is_dir():
        marker = read_marker(folder)
        if marker is None:
            return "some"
        if not marker.get("url") or _same_page(marker["url"], url):
            return "done"
        n += 1
    return ""


def mark_complete(folder: Path, images: int, url: str) -> None:
    path = folder / MARKER
    # Windows 不允許用 "w" 模式覆寫「隱藏」檔（PermissionError），所以先刪再寫
    path.unlink(missing_ok=True)
    path.write_text(json.dumps(
        {"images": images, "url": url, "time": time.strftime("%Y-%m-%d %H:%M:%S")},
        ensure_ascii=False), encoding="utf-8")
    for f in folder.iterdir():          # 清掉當機留下的半成品
        if _PART.match(f.name):
            f.unlink(missing_ok=True)
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.kernel32.SetFileAttributesW(str(path), 0x2)  # FILE_ATTRIBUTE_HIDDEN
        except Exception:  # noqa: BLE001  隱藏只是美觀，失敗無妨
            pass


def pick_folder(out_dir: Path, name: str, url: str, used: set[Path]) -> Path:
    """
    決定章節要放哪個資料夾。兩個不同章節剛好同名時，後者改用「名稱 (2)」，
    避免把 B 章的圖補進 A 章的資料夾。
    """
    n = 1
    while True:
        folder = out_dir / (name if n == 1 else f"{name} ({n})")
        owner = (read_marker(folder) or {}).get("url")
        if folder not in used and (not owner or _same_page(owner, url)):
            used.add(folder)
            return folder
        n += 1


def _same_page(a: str, b: str) -> bool:
    """只比路徑，http/https 或網域換了仍算同一章。"""
    pa, pb = urlsplit(a), urlsplit(b)
    return (pa.path.rstrip("/"), pa.query) == (pb.path.rstrip("/"), pb.query)
