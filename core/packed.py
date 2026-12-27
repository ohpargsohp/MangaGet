"""packed.py — 還原 Dean-Edwards packer 打包的 JS（DM5、Mangabz、漫畫櫃都用這種）"""

from __future__ import annotations

import re
from collections import deque

from .i18n import tr

START = "}('"
MAX_OUT = 5_000_000         # 還原後最多幾個字。正常的一話是幾萬字；字典放一個很長的詞、內容一直重複它，就會無限變大
_TAIL = re.compile(r"',\s{0,20}(\d{1,9}),\s{0,20}(\d{1,9}),\s{0,20}'([^']*)'\.split\('\|'\)")
_DIGITS = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"


def unpack(packed: str) -> str:
    """
    還原 eval(function(p,a,c,k,e,d){...}('payload',radix,count,'w0|w1|...'.split('|')))；不是這種就原樣返回。
    """
    if not (cut := split(packed, _TAIL)):
        return packed
    payload, radix, count, words = cut
    return restore(payload, radix, count, words.split("|"))


def split(text: str, tail: re.Pattern) -> tuple[str, int, int, str] | None:
    """切成（內容, 進位, 詞數, 字典）。內容裡也可能有長得像結尾的東西，所以取最後一個。只掃一次。"""
    start = text.find(START)
    if start < 0 or not (ends := deque(tail.finditer(text, start + len(START)), maxlen=1)):
        return None
    last = ends[0]
    return text[start + len(START):last.start()], int(last[1]), int(last[2]), last[3]


def restore(payload: str, radix: int, count: int, words: list[str]) -> str:
    """內容裡每個 base-N 的編號換成字典裡的詞。純 Python，不用 JS 引擎。內容不對勁就丟 ValueError。"""
    if not 2 <= radix <= len(_DIGITS):
        raise ValueError(tr("打包的內容不對勁，不解開"))
    payload = payload.encode("latin-1", "backslashreplace").decode("unicode_escape")      # 中文要留著

    def number(n: int) -> str:
        out = ""
        while n:
            out = _DIGITS[n % radix] + out
            n //= radix
        return out or "0"
    mapping = {number(i): w for i, w in enumerate(words[:count]) if w}
    out, size, at = [], 0, 0
    for m in re.finditer(r"\w+", payload):
        word = mapping.get(m[0], m[0])
        out += (payload[at:m.start()], word)
        size += m.start() - at + len(word)
        at = m.end()
        if size > MAX_OUT:
            raise ValueError(tr("打包的內容不對勁，不解開"))
    return "".join(out) + payload[at:]
