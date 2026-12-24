"""
chapters.py — 不同網站的同一話，怎麼認出來

「第73话」「73話」「第073集」是同一話；「第3卷」「番外3」「外傳：第3話」不是。
換網站追、整話換一站抓都靠這裡對照，對錯會抓到別話，所以寧可說認不出來，也不要猜：
同一份清單裡有兩話長得一樣（例如兩個「第5話」）時，兩個都不對照。
"""

from __future__ import annotations

import re
import unicodedata

from .hanzi import fold, simplified

_NUMBER = re.compile(r"^(.*?)(\d+(?:\.\d+)?)\s*(话|回|集|章|卷|册)?(.*)$", re.DOTALL)
_BEFORE = re.compile(r"(?:第|连载|vol\.?|volume|ch\.?|chapter|#)\s*$", re.IGNORECASE)
_PART = re.compile(r"^[\s\-_~(\[]*(?:([上中下前后])(?=篇|[\s)\]]|$)|\((\d{1,2})\)|\[(\d{1,2})\])")
_VOLUME = re.compile(r"vol(?:\.|ume)?\s*$", re.IGNORECASE)
_EXTRA = re.compile(r"附录|番外|特典|特别|后记|预告|人气投票|合集")


def chapter_key(title: str) -> tuple:
    """同一話會得到一樣的結果。看得出第幾話的：(前綴, 話或卷, 數字, 上中下)；看不出來的：整個名稱。"""
    text = simplified(unicodedata.normalize("NFKC", title)).strip()
    whole = ("名稱", fold(title))
    m = _NUMBER.match(text)
    if not m:
        return whole
    before, number, unit, rest = m.groups()
    prefix = fold(_BEFORE.sub("", before))
    part = _PART.match(rest)
    volume = unit in ("卷", "册") or bool(_VOLUME.search(before))
    # 第1卷附錄、006_小圖：不是第 1 卷、第 6 話。「第5話 特別的一天」只是話名，要算第 5 話
    if (_EXTRA.search(rest) if volume else _EXTRA.match(rest)) or (not unit and rest.strip() and not part):
        return whole
    piece = next((g for g in part.groups() if g), "") if part else ""
    return prefix, "卷" if volume else "话", float(number), piece


def match(mine: list[str], theirs: list[str]) -> dict[int, int]:
    """兩份話名對照，回傳 {mine 的第幾個: theirs 的第幾個}。先找名稱完全一樣的，再看第幾話。"""
    found: dict[int, int] = {}
    for key in (lambda t: fold(t) or t, chapter_key):
        taken = set(found.values())
        a = _unique((key(t), i) for i, t in enumerate(mine) if i not in found)
        b = _unique((key(t), i) for i, t in enumerate(theirs) if i not in taken)
        found.update({i: b[k] for k, i in a.items() if k in b})
    return found


def _unique(pairs) -> dict:
    out: dict = {}
    for key, i in pairs:
        out[key] = None if key in out else i
    return {k: i for k, i in out.items() if i is not None}


def newest_number(titles: list[str]) -> float:
    """最新到第幾話（只看正篇），看不出來回 -1。"""
    keys = map(chapter_key, titles)
    return max((k[2] for k in keys if len(k) == 4 and k[0] == "" and k[1] == "话"), default=-1.0)
