"""lzstring.py — 解開 LZString.compressToBase64 壓縮的文字（漫畫櫃的圖片清單用這種）。只有解壓，沒有壓縮。"""

from __future__ import annotations

MAX_IN, MAX_OUT = 2_000_000, 5_000_000      # 真的清單只有幾萬字；壓縮過的東西可以做得很小、解開很大
_A = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"


def decompress(text: str) -> str:
    """內容不對、或大得離譜，就丟 ValueError。"""
    if len(text) > MAX_IN:
        raise ValueError("too long")
    try:
        bits = [_A.index(c) >> i & 1 for c in text.rstrip("=") for i in range(5, -1, -1)]
    except ValueError:
        raise ValueError("not base64") from None
    at = 0

    def read(n: int) -> int:            # 低位在前
        nonlocal at
        if at + n > len(bits):
            raise ValueError("cut short")
        at += n
        return sum(b << i for i, b in enumerate(bits[at - n:at]))

    # 編號 0、1 是「後面接一個新的字」（8 或 16 位元），2 是結束，3 以後查字典
    words, out, last = ["", "", ""], [], ""
    size = 0
    width, room = 2, 1                  # 編號現在用幾個位元、再加幾個詞就要多一個位元

    def add(word: str) -> None:
        nonlocal width, room
        words.append(word)
        room -= 1
        if room == 0:
            room, width = 1 << width, width + 1

    while (code := read(width)) != 2:
        if code < 2:
            add(chr(read(16 if code else 8)))
            code = len(words) - 1
        if code > len(words) or (code == len(words) and not last):
            raise ValueError("bad code")
        word = words[code] if code < len(words) else last + last[0]
        size += len(word)
        if size > MAX_OUT:
            raise ValueError("too long")
        out.append(word)
        if last:
            add(last + word[0])
        last = word
    return "".join(out)
