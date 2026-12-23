"""
image_check.py — 判斷檔案是不是一張完整的圖（只看頭尾，不解碼，所以很快）

檔頭：認得的圖片格式直接過；不認得但像文字（錯誤頁面、JSON、純文字）就擋下。
檔尾：JPEG / PNG / GIF / WebP 都有結尾記號或長度，少了就是只下載到一半。
"""

from __future__ import annotations

from pathlib import Path

HEAD, TAIL = 64, 4096


def looks_like_image(head: bytes) -> bool:
    """看檔頭。不限制圖片格式，只擋「空檔」和「其實是文字」。"""
    if not head or not head.strip():
        return False
    if head.startswith((b"\xff\xd8\xff", b"\x89PNG", b"GIF8", b"RIFF", b"BM")) or head[4:8] == b"ftyp":
        return True
    body = head.removeprefix(b"\xef\xbb\xbf")
    if body.lstrip()[:1] in (b"<", b"{", b"["):
        return False
    try:                                            # 中文之類的 UTF-8 文字；結尾可能剛好切在字中間
        text = body.decode("utf-8")
    except UnicodeDecodeError as exc:
        if exc.start < len(body) - 3:
            return True                             # 不是文字，當成沒見過的圖片格式
        text = body[:exc.start].decode("utf-8")
    return any(ord(c) < 32 and c not in "\t\r\n" for c in text)


def looks_cut_off(head: bytes, tail: bytes, size: int) -> bool:
    """看檔尾：確定只有一半才回 True；不認得的格式一律回 False。"""
    if head.startswith(b"\xff\xd8\xff"):
        return b"\xff\xd9" not in tail
    if head.startswith(b"\x89PNG"):
        return b"IEND" not in tail
    if head.startswith(b"GIF8"):
        return not tail.rstrip(b"\0").endswith(b";")
    if head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        return size < int.from_bytes(head[4:8], "little") + 8
    return False


def check_file(path: Path) -> str:
    """回傳 "ok"、"cut"（只有一半）或 "bad"（空檔或不是圖）。"""
    size = path.stat().st_size
    with open(path, "rb") as f:
        head = f.read(HEAD)
        if not looks_like_image(head):
            return "bad"
        f.seek(max(0, size - TAIL))
        return "cut" if looks_cut_off(head, f.read(TAIL), size) else "ok"
