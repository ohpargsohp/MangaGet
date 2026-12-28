"""
chapter_store.py — 判斷「這一章在硬碟上到底齊不齊」

v8 以前只看「資料夾裡有沒有檔案」，下載到一半中斷的章節會被永遠當成已完成。
現在改成：整章確認齊全後，才在資料夾內寫一個 .done 標記；沒有標記的一律要核對。

v15 起「齊全」也包含每張圖的頭尾都完整。標記內容：
  images        應有幾張
  checked       這章已用 v15 的方式檢查過（舊標記沒有，第一次遇到時會補檢查）
  site_missing  網站本來就缺的頁碼（一直回 404），這些不算沒下載完
  url, also     圖是從哪一話的網址抓的；also 是其他也算這一話的網址（v22：換網站後，新網站的那一話）

還沒抓齊的資料夾，v22 起用 .from 記同樣的 url 和 also。這樣才分得出「上次抓到一半，接著補」
和「這是別的網站的圖」：不同網站的頁數和裁切不一樣，混在一起整話就壞了，所以絕不補在同一個資料夾。

本檔只碰檔案系統，不碰網路也不碰 Qt，方便單獨測試。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from .image_check import HEAD, check_file, looks_like_image

MARKER = ".done"
ORIGIN = ".from"
FRESH = " ~new"         # 換網站重抓時先放這裡，抓齊了才換掉舊的
_IMAGE = re.compile(r"^(\d+)\.(jpe?g|png|webp|gif)$", re.IGNORECASE)
_PART = re.compile(r"^\d+\.\w+\.part$")
_BAD_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
# Windows 保留給裝置用的名字，不分大小寫，加了副檔名也不行（CON、con.txt）
_RESERVED = re.compile(r"^(CON|PRN|AUX|NUL|COM\d|LPT\d)(?=\.|$)", re.IGNORECASE)


def safe_name(name: str) -> str:
    """漫畫名、話名 → 可以當資料夾的名字。結尾的句點 Windows 本來就會自己拿掉，這裡先拿掉才會前後一致。"""
    name = _BAD_CHARS.sub("_", name.strip()).strip()[:240].rstrip(". ")
    return _RESERVED.sub(r"\1_", name) or "untitled"


def _write_hidden(path: Path, data: dict) -> None:
    # Windows 不允許用 "w" 模式覆寫「隱藏」檔（PermissionError），所以先刪再寫
    path.unlink(missing_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.kernel32.SetFileAttributesW(str(path), 0x2)  # FILE_ATTRIBUTE_HIDDEN
        except Exception:  # noqa: BLE001  隱藏只是美觀，失敗無妨
            pass


def count_saved(folder: Path) -> tuple[int, int]:
    """這部漫畫在硬碟上（確認抓齊幾話, 有資料夾但還沒確認的幾話）。只看標記檔在不在，不讀圖。"""
    done = other = 0
    loose = False
    try:
        with os.scandir(folder) as entries:
            for d in entries:
                if d.is_dir():
                    if d.name.endswith(FRESH):
                        continue
                    if os.path.exists(os.path.join(d.path, MARKER)):
                        done += 1
                    else:
                        other += 1
                elif not loose and d.name.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                    loose = True
    except OSError:
        pass
    return done, other or int(loose and not done)       # 別的工具抓的，圖直接放在最外層：算一話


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
    """資料夾裡有圖的頁碼。只看檔頭，比 scan() 快。"""
    have: set[int] = set()
    for page, f in _image_files(folder):
        try:
            with open(f, "rb") as fh:
                if looks_like_image(fh.read(HEAD)):
                    have.add(page)
        except OSError:
            pass
    return have


def _present(folder: Path) -> set[int]:
    """
    還在、而且不是空檔的頁碼。不打開檔案，用在已經仔細檢查過的章節：接著抓一部幾百話的漫畫時，
    每一話都要看一次，逐張打開要好幾秒。抓齊之後才壞掉、大小還在的看不出來；
    把那張圖刪掉再抓一次就會補。
    """
    try:
        with os.scandir(folder) as entries:
            return {int(m.group(1)) for e in entries if (m := _IMAGE.match(e.name)) and e.stat().st_size}
    except OSError:
        return set()


def _image_files(folder: Path):
    if folder.is_dir():
        for f in folder.iterdir():
            m = _IMAGE.match(f.name)
            if m:
                yield int(m.group(1)), f


def repeated(folder: Path) -> int:
    """
    整話都是同一張圖，或 4 頁以上而且超過一半是同一張：回傳那張有幾頁；正常的話回 0。
    圖抓不到時，有的網站每一頁都給同一張圖，檔案本身是好的，頁數也對，只有互相比才看得出來。
    只重複幾頁的不算，多半是空白頁或製作名單。先比檔案大小，一樣大的夠多才打開來看，所以幾乎不花時間。
    """
    def too_many(n: int) -> bool:
        return n == pages >= 2 or (pages >= 4 and n * 2 > pages)
    try:
        sizes: dict[int, list[Path]] = {}
        for f in dict(_image_files(folder)).values():           # 同一頁有兩種格式，只算一張
            if size := f.stat().st_size:
                sizes.setdefault(size, []).append(f)
        pages, alike = sum(map(len, sizes.values())), max(sizes.values(), key=len, default=[])
        if not too_many(len(alike)):
            return 0
        most = max(Counter(hashlib.sha256(f.read_bytes()).digest() for f in alike).values())
    except OSError:
        return 0
    return most if too_many(most) else 0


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


def origin(folder: Path) -> dict:
    """這個資料夾的圖是哪裡來的：{"url": …, "also": […]}；不知道（v21 以前抓到一半的）回 {}。"""
    marker = read_marker(folder)
    if marker is None:
        try:
            marker = json.loads((folder / ORIGIN).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    if not isinstance(marker, dict):
        return {}
    also = marker.get("also")
    return {"url": str(marker.get("url") or ""), "also": [u for u in also if isinstance(u, str)] if isinstance(also, list) else []}


def _pages(folder: Path) -> list[str]:
    o = origin(folder)
    return [u for u in (o.get("url", ""), *o.get("also", [])) if u]


def from_same_page(folder: Path, url: str) -> bool:
    """這個資料夾裡的圖，就是從這個網址抓的嗎？"""
    mine = origin(folder).get("url", "")
    return bool(mine) and _same_page(mine, url)


def link(folder: Path, url: str, known_as: str = "") -> None:
    """
    記下「這個網址也是這一話」，之後用新網站的網址也找得到這個資料夾，不會整部重抓。圖完全不動。
    known_as：這一話原本的網址，資料夾自己沒記時才用。
    """
    pages = _pages(folder) or ([known_as] if known_as else [])
    if any(_same_page(p, url) for p in pages):
        return
    path = folder / (MARKER if read_marker(folder) else ORIGIN)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    folder.mkdir(parents=True, exist_ok=True)
    o = origin(folder)
    data["url"] = o.get("url") or known_as
    data["also"] = [*o.get("also", []), url]
    _write_hidden(path, data)


def begin(folder: Path, url: str) -> None:
    """開始抓之前先記下來源。已經記過的不動。"""
    folder.mkdir(parents=True, exist_ok=True)
    if not origin(folder).get("url"):
        _write_hidden(folder / ORIGIN, {"url": url, "also": [u for u in origin(folder).get("also", []) if not _same_page(u, url)]})


def work_folder(folder: Path, url: str) -> Path:
    """
    這一話的圖要抓到哪裡。平常就是它自己的資料夾；裡面已經有別的網站的圖、或都是同一張圖時，另外開一個，
    抓齊後再用 put_in_place() 換過去。
    """
    o = origin(folder)
    mine = not o or (o["url"] and _same_page(o["url"], url)) or not any(True for _ in _image_files(folder))
    if mine and not repeated(folder):
        return folder
    fresh = folder.with_name(folder.name + FRESH)
    if fresh.exists() and not from_same_page(fresh, url):       # 上次想換的是另一個網站，那些圖不能接著用
        shutil.rmtree(fresh, ignore_errors=True)
    return fresh


def put_in_place(fresh: Path, folder: Path, discard) -> None:
    """新的抓齊了：舊的交給 discard（丟資源回收筒），新的改成正式名稱，並記得原本的網址也是這一話。"""
    for url in _pages(folder):
        link(fresh, url)
    discard(folder)
    for wait in (0.1, 0.3, 1.0, None):          # 檔案總管或防毒可能短暫佔住
        try:
            fresh.rename(folder)
            return
        except OSError:
            if wait is None:
                raise
            time.sleep(wait)


def chapter_folders(out_dir: Path) -> list[Path]:
    """一部漫畫底下的每一話（不含換到一半的）。"""
    try:
        return [Path(d.path) for d in os.scandir(out_dir) if d.is_dir() and not d.name.endswith(FRESH)]
    except OSError:
        return []


class FolderIndex:
    """章節網址 → 資料夾。換過網站的漫畫，話名和資料夾名稱會不一樣，要靠標記裡的網址找。"""

    def __init__(self, out_dir: Path):
        self._by_page: dict[tuple, Path] = {}
        for folder in chapter_folders(out_dir):
            for url in _pages(folder):
                self._by_page.setdefault(_page(url), folder)

    def find(self, url: str) -> Path | None:
        return self._by_page.get(_page(url))


def is_complete(folder: Path) -> bool:
    """有標記、而且圖片真的還在（事後被刪掉幾張的話，會重新補齊）。純本機檢查，不連網。"""
    marker = read_marker(folder)
    if not marker:
        return False
    known = set(site_missing(folder))
    if marker.get("checked"):
        return not missing_pages(_present(folder) | known, marker["images"])
    # v14 以前的標記沒檢查過圖片結尾：補檢查一次，沒問題就升級標記，之後不再重查
    if missing_pages(scan(folder)[0] | known, marker["images"]) or repeated(folder):
        return False
    mark_complete(folder, marker["images"], marker.get("url", ""), known)
    return True


def quick_status(out_dir: Path, name: str, url: str, index: FolderIndex | None = None) -> str:
    """給畫面用的快速狀態："done" 已確認齊全／"some" 有檔案但未確認／"" 沒下載。只看標記，不逐張檢查。"""
    if index and (folder := index.find(url)):
        return "done" if read_marker(folder) else "some"
    n = 1
    while (folder := out_dir / (name if n == 1 else f"{name} ({n})")).is_dir():
        marker = read_marker(folder)
        if marker is None:
            return "some"
        if not marker.get("url") or any(_same_page(p, url) for p in _pages(folder)):
            return "done"
        n += 1
    return ""


def mark_complete(folder: Path, images: int, url: str, missing=()) -> None:
    """蓋上完成標記。missing 是確認過網站本來就缺的頁碼。"""
    also = [u for u in _pages(folder) if not _same_page(u, url)]
    data = {"images": images, "url": url, "time": time.strftime("%Y-%m-%d %H:%M:%S"), "checked": True}
    if also:
        data["also"] = also
    if missing:
        data["site_missing"] = sorted(missing)
    _write_hidden(folder / MARKER, data)
    (folder / ORIGIN).unlink(missing_ok=True)
    for f in folder.iterdir():          # 清掉當機留下的半成品
        if _PART.match(f.name):
            f.unlink(missing_ok=True)


def pick_folder(out_dir: Path, name: str, url: str, used: set[Path], index: FolderIndex | None = None) -> Path:
    """
    決定章節要放哪個資料夾。兩個不同章節剛好同名時，後者改用「名稱 (2)」，
    避免把 B 章的圖補進 A 章的資料夾。
    """
    if index and (folder := index.find(url)) and folder not in used:
        used.add(folder)
        return folder
    n = 1
    while True:
        folder = out_dir / (name if n == 1 else f"{name} ({n})")
        # 不知道來源的（v21 以前抓到一半的）照名稱認
        if folder not in used and (not origin(folder).get("url") or any(_same_page(p, url) for p in _pages(folder))):
            used.add(folder)
            return folder
        n += 1


def _page(url: str) -> tuple[str, str, bool]:
    """
    只看路徑，http/https 或網域換了仍算同一章。
    例外：DM5 和 Mangabz 是同一套系統，兩邊都是 /m123456/，號碼一樣卻是不同的話，要分開。
    """
    u = urlsplit(url)
    return u.path.rstrip("/"), u.query, "mangabz." in u.netloc


def _same_page(a: str, b: str) -> bool:
    return _page(a) == _page(b)
