"""
hanzi.py — 簡體、繁體互換，給搜尋用

繁轉簡幾乎不會錯（發、髮都是「发」），簡轉繁要猜（「发」是發還是髮），所以：
  比對一律先 fold() 成簡體，「龍珠超」和「龙珠超」才會是同一部
  搜尋用 spellings() 把兩種寫法都拿去問，不管使用者打哪一種，問的內容都一樣

只換字，不換說法：台灣叫「間諜家家酒」、大陸叫「间谍过家家」，這種換不出來。
"""

from __future__ import annotations

import re
import unicodedata

from . import hanzi_data as _d


def _table(text: str, width: int) -> dict[str, str]:
    half = width // 2
    return {text[i:i + half]: text[i + half:i + width] for i in range(0, len(text), width)}


_T2S, _S2T = _table(_d.T2S, 2), _table(_d.S2T, 2)
_T2S_WORDS, _S2T_WORDS = _table(_d.T2S_WORDS, 4), _table(_d.S2T_WORDS, 4)
_SWAP = str.maketrans("鍊煉裡裏", "煉鍊裏裡")        # 書名裡兩種寫法都很常見的字


def _convert(text: str, words: dict[str, str], chars: dict[str, str]) -> str:
    out, i = [], 0
    while i < len(text):
        if (word := words.get(text[i:i + 2])) is not None:
            out.append(word)
            i += 2
        else:
            out.append(chars.get(text[i], text[i]))
            i += 1
    return "".join(out)


def simplified(text: str) -> str:
    return _convert(text, _T2S_WORDS, _T2S)


def traditional(text: str) -> str:
    return _convert(text, _S2T_WORDS, _S2T)


def fold(text: str) -> str:
    """比對用：全部換成簡體、小寫、半形，拿掉空白和標點。「龍珠 超」和「龙珠超」會一樣。"""
    return re.sub(r"[\W_]+", "", "".join(_T2S.get(c, c) for c in unicodedata.normalize("NFKC", text))).lower()


def spellings(text: str) -> list[str]:
    """
    這個名稱要拿哪幾種寫法去問網站，最多 3 種。
    先統一成簡體再變回繁體，所以打簡體或繁體得到的清單相同；簡繁沒有差別的只問一次。
    """
    simple = simplified(" ".join(text.split()))
    trad = traditional(simple)
    return list(dict.fromkeys((simple, trad, trad.translate(_SWAP))))
