"""
sudden.py — 新話突然多得不對勁，先留著問使用者

網站改版時，常常整批換掉網址和話名，或把別部漫畫的清單放錯地方。照單全收的話，會整部重抓一次，
浪費硬碟，也白白增加網站的負擔。這裡只看號碼，不連網：

  看過的又來  好幾話的號碼是看過的，只是換了名稱和網址
  跳號        從第 120 話直接跳到第 148 話，後面的先不信
  太多        離上次檢查才幾天，就多了很多話

寧可多問一次：問錯了，使用者按一下就好；沒問到，就是重抓一整部。
"""

from __future__ import annotations

import math

from .chapters import chapter_key, newest_number

AGAIN = 5           # 看過的號碼又出現幾話以上，才算整批換過（一兩話多半只是重傳）
JUMP = 10           # 中間跳過超過這麼多話，後面的先不信
MANY = 10           # 一次多超過這麼多話就算太多…
PER_DAY = 3         # …但是很久沒檢查的話，每過一天多給這麼多

Why = tuple[str, dict]      # 給人看的一句話：中文原文、要填的字


def judge(known: list[str], fresh: list, days: float) -> tuple[list, list[Why]]:
    """
    known 是看過的話名，fresh 是這次才冒出來的（有 .title），days 是離上次成功檢查幾天。
    回傳（要先問的, 為什麼）。沒列出來的就是正常的新話。
    """
    seen, why = {chapter_key(t) for t in known}, []
    odd = {i for i, c in enumerate(fresh) if chapter_key(c.title) in seen}
    if len(odd) >= AGAIN:
        why.append(("{n} 話的號碼是看過的，可能是網站整批換了名稱和網址", {"n": len(odd)}))
    else:
        odd = set()

    last = newest_number(known)
    number = {i: n for i, c in enumerate(fresh) if i not in odd and (n := newest_number([c.title])) > last >= 0}
    for n in sorted(set(number.values())):
        if n - last > JUMP:
            why.append(("從第 {a} 話直接跳到第 {b} 話", {"a": f"{last:g}", "b": f"{n:g}"}))
            odd |= {i for i, m in number.items() if m >= n}
            break
        last = n

    left = len(fresh) - len(odd)
    if left > max(MANY, math.ceil(PER_DAY * max(0.0, days))):
        why.append(("一次多了 {n} 話", {"n": left}))
        odd = set(range(len(fresh)))
    return [c for i, c in enumerate(fresh) if i in odd], why
