"""
chapter_store.py — 判斷「這一章在硬碟上到底齊不齊」

v8 以前只看「資料夾裡有沒有檔案」，下載到一半中斷的章節會被永遠當成已完成。
現在改成：整章確認齊全後，才在資料夾內寫一個 .done 標記；沒有標記的一律要核對。

v15 起「齊全」也包含每張圖的頭尾都完整。標記內容：
  images        應有幾張
  checked       這章已用 v15 的方式檢查過（舊標記沒有，第一次遇到時會補檢查）
  site_missing  網站本來就缺的頁碼（一直回 404），這些不算沒下載完

本檔只碰檔案系統，不碰網路也不碰 Qt，方便單獨測試。
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

from .image_check import HEAD, check_file, looks_like_image

MARKER = ".done"
_IMAGE = re.compile(r"^(\d+)\.(jpe?g|png|webp|gif)$", re.IGNORECASE)
_PART = re.compile(r"^\d+\.\w+\.part$")
_BAD_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
# Windows 保留給裝置用的名字，不分大小寫，加了副檔名也不行（CON、con.txt）
_RESERVED = re.compile(r"^(CON|PRN|AUX|NUL|COM\d|LPT\d)(?=\.|$)", re.IGNORECASE)


def safe_name(name: str) -> str:
    """漫畫名、話名 → 可以當資料夾的名字。結尾的句點 Windows 本來就會自己拿掉，這裡先拿掉才會前後一致。"""
    name = _BAD_CHARS.sub("_", name.strip()).strip()[:240].rstrip(". ")
    return _RESERVED.sub(r"\1_", name) or "untitled"


def count_saved(folder: Path) -> tuple[int, int]:
    """這部漫畫在硬碟上（確認抓齊幾話, 有資料夾但還沒確認的幾話）。只看標記檔在不在，不讀圖。"""
    done = other = 0
    try:
        with os.scandir(folder) as entries:
            for d in entries:
                if d.is_dir():
                    if os.path.exists(os.path.join(d.path, MARKER)):
                        done += 1
                    else:
                        other += 1
    except OSError:
        pass
    return done, other


def scan(folder: Path) -> tuple[set[int], set[int]]:
    """回傳（完整的頁碼, 只有一半的頁碼），例如 001.jpg → 1。空檔、錯誤頁面、.part 半成品都不算。"""
    whole: set[int] = set()
    cut: set[int] = set()
    for page, f in _image_files(folder):
        try:
            state = check_file(f)
        except OSError:
            continue
        if state != "bad":
            (whole if state == "ok" else cut).add(page)
    return whole, cut - whole


def local_images(folder: Path) -> set[int]:
    """資料夾裡有圖的頁碼。只看檔頭，用在已經仔細檢查過的章節，比較快。"""
    have: set[int] = set()
    for page, f in _image_files(folder):
        try:
            with open(f, "rb") as fh:
                if looks_like_image(fh.read(HEAD)):
                    have.add(page)
        except OSError:
            pass
    return have


def _image_files(folder: Path):
    if folder.is_dir():
        for f in folder.iterdir():
            m = _IMAGE.match(f.name)
            if m:
                yield int(m.group(1)), f


def missing_pages(have: set[int], expected: int) -> list[int]:
    return [i for i in range(1, expected + 1) if i not in have]


def read_marker(folder: Path) -> dict | None:
    try:
        data = json.loads((folder / MARKER).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) and isinstance(data.get("images"), int) else None
    except (OSError, ValueError):
        return None


def site_missing(folder: Path) -> list[int]:
    """這章有哪幾頁是網站本來就缺的。"""
    pages = (read_marker(folder) or {}).get("site_missing")
    return [p for p in pages if isinstance(p, int)] if isinstance(pages, list) else []


def is_complete(folder: Path) -> bool:
    """有標記、而且圖片真的還在（事後被刪掉幾張的話，會重新補齊）。純本機檢查，不連網。"""
    marker = read_marker(folder)
    if not marker:
        return False
    known = set(site_missing(folder))
    if marker.get("checked"):
        return not missing_pages(local_images(folder) | known, marker["images"])
    # v14 以前的標記沒檢查過圖片結尾：補檢查一次，沒問題就升級標記，之後不再重查
    if missing_pages(scan(folder)[0] | known, marker["images"]):
        return False
    mark_complete(folder, marker["images"], marker.get("url", ""), known)
    return True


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


def mark_complete(folder: Path, images: int, url: str, missing=()) -> None:
    """蓋上完成標記。missing 是確認過網站本來就缺的頁碼。"""
    path = folder / MARKER
    # Windows 不允許用 "w" 模式覆寫「隱藏」檔（PermissionError），所以先刪再寫
    path.unlink(missing_ok=True)
    data = {"images": images, "url": url, "time": time.strftime("%Y-%m-%d %H:%M:%S"), "checked": True}
    if missing:
        data["site_missing"] = sorted(missing)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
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
