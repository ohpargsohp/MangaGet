"""packed.py — 還原 Dean-Edwards packer 打包的 JS（DM5、Mangabz、漫畫櫃都用這種）"""

from __future__ import annotations

import re


def unpack(packed: str) -> str:
    """
    還原 Dean-Edwards packer：eval(function(p,a,c,k,e,d){...}('payload',radix,count,'w0|w1|...'.split('|')))
    以 base-N 解碼 token，用 k 陣列做字典替換。純 Python 實作，免 JS 引擎。
    """
    m = re.search(
        r"}\('(.*)',\s*(\d+),\s*(\d+),\s*'(.*?)'\.split\('\|'\)",
        packed, re.DOTALL,
    )
    if not m:
        return packed
    payload, radix, count, words_raw = m.group(1), int(m.group(2)), int(m.group(3)), m.group(4)
    words = words_raw.split("|")
    payload = payload.encode("latin-1", "backslashreplace").decode("unicode_escape")      # 中文要留著

    def base_n(num: int, base: int) -> str:
        digits = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
        if num == 0:
            return "0"
        out = ""
        while num:
            out = digits[num % base] + out
            num //= base
        return out

    mapping = {}
    for i in range(count):
        key = base_n(i, radix)
        mapping[key] = words[i] if i < len(words) and words[i] else key

    return re.sub(r"\b\w+\b", lambda mo: mapping.get(mo.group(0), mo.group(0)), payload)
