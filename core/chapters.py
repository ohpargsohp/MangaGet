"""
chapters.py — 不同網站的同一話，怎麼認出來

「第73话」「73話」「第073集」是同一話；「第3卷」「番外3」「外傳：第3話」不是。
檔名常把 38.1 寫成 038_1，也有人在前面多寫漫畫名稱（鬼滅之刃 001集），這兩種也認得。
換網站追、整話換一站抓都靠這裡對照，對錯會抓到別話，所以寧可說認不出來，也不要猜：
同一份清單裡有兩話長得一樣（例如兩個「第5話」）時，兩個都不對照。
"""

from __future__ import annotations

import re
import unicodedata

from .hanzi import fold, simplified

_NUMBER = re.compile(r"^(.*?)(\d+(?:\.\d+)?)\s*(话|回|集|章|卷|册)?(.*)$", re.DOTALL)
_SPLIT = re.compile(r"(\d)_(?=\d{1,2}\s*(?:话|回|集|章|卷|册))")
_POINT = re.compile(r"(?<=\d)[._](?=\d)")
_BEFORE = re.compile(r"(?:第|连载|vol\.?|volume|ch\.?|chapter|#)\s*$", re.IGNORECASE)
_PART = re.compile(r"^[\s\-_~(\[]*(?:([上中下前后])(?=篇|[\s)\]]|$)|\((\d{1,2})\)|\[(\d{1,2})\])")
_VOLUME = re.compile(r"vol(?:\.|ume)?\s*$", re.IGNORECASE)
_EXTRA = re.compile(r"附录|番外|特典|特别|后记|预告|人气投票|合集")


def _plain(title: str) -> str:
    """比對名稱用。小數點要留著，不然「第4.5話」會變成「第45話」。"""
    return fold(_POINT.sub("点", unicodedata.normalize("NFKC", title)))


def chapter_key(title: str) -> tuple:
    """同一話會得到一樣的結果。看得出第幾話的：(前綴, 話或卷, 數字, 上中下)；看不出來的：整個名稱。"""
    text = simplified(unicodedata.normalize("NFKC", title)).strip()
    text = _SPLIT.sub(r"\1.", text)
    whole = ("名稱", _plain(title))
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


def match(mine: list[str], theirs: list[str], comic: str = "") -> dict[int, int]:
    """
    兩份話名對照，回傳 {mine 的第幾個: theirs 的第幾個}。
    先找名稱完全一樣的，再看第幾話；還剩下的，拿掉前面多寫的漫畫名稱（comic）再看一次。
    """
    name = fold(comic)

    def without_name(title: str) -> tuple:
        key = chapter_key(title)
        if len(key) == 4 and len(key[0]) >= 2 and (name.startswith(key[0]) or name.endswith(key[0])):
            return "", *key[1:]
        return key

    found: dict[int, int] = {}
    for key in (lambda t: _plain(t) or t, chapter_key, without_name):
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


def _numbers(titles: list[str]) -> list[float]:
    keys = map(chapter_key, titles)
    return [k[2] for k in keys if len(k) == 4 and k[0] == "" and k[1] == "话"]


def newest_number(titles: list[str], limit: float = float("inf")) -> float:
    """最新到第幾話（只看正篇，超過 limit 的不算），看不出來回 -1。"""
    return max((n for n in _numbers(titles) if n <= limit), default=-1.0)


def site_newest(titles: list[str]) -> float:
    """網站的整份章節清單最新到第幾話。網站會打錯字：前一話是第 329 話，不可能突然跳到「第12319話」。"""
    numbers = sorted(set(_numbers(titles)))
    while len(numbers) > 1 and numbers[-1] >= 1000 and numbers[-1] > 5 * numbers[-2]:
        numbers.pop()
    return numbers[-1] if numbers else -1.0
