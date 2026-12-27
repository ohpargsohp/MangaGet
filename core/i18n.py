"""
i18n.py — 介面語言

程式裡一律寫繁體中文原文，要顯示前經過 tr()；對照表在 lang_en.py（英文）和 lang_cn.py（簡體）。

  tr("已選 {n} 話", n=3)   →  已選 3 話  ／  3 chapters selected

會變動的內容用 {名稱} 傳進來，不要用 f-string 先組好，否則查不到對照。
會變成檔案或資料夾名稱的文字（漫畫名、話名）絕對不要翻譯，否則換語言後會對不上已下載的檔案。
任何執行緒都可以呼叫。漏翻的字由 tests/test_i18n.py 抓出來。
"""

from __future__ import annotations

from .lang_cn import SIMPLIFIED
from .lang_en import ENGLISH

LANGUAGES = {"zh": "繁體", "cn": "简体", "en": "English"}        # "zh" 是繁體：v48 以前只有一種中文，存檔裡都是這樣寫
# 中文一樣、英文不一樣的，在原文後面加註（例如「開啟（開關）」），在這裡把加註拿掉；目前沒有用到
_CHINESE: dict = {}
_TABLES: dict[str, dict] = {"zh": _CHINESE, "cn": SIMPLIFIED, "en": ENGLISH}
_current = "zh"


def use(language: str) -> None:
    global _current
    _current = language if language in tuple(_TABLES) else "zh"


def language() -> str:
    return _current


def tr(text: str, /, **args) -> str:
    """不在對照表裡的文字原樣返回。對照是一對時，依 n 選單數或複數；清單會用該語言的頓號接起來。"""
    table = _TABLES[_current]
    found = table.get(text, text)
    if isinstance(found, tuple):
        found = found[args.get("n") != 1]
    if not args:
        return found
    comma = table.get("、", "、")
    return found.format(**{k: comma.join(map(str, v)) if isinstance(v, (list, tuple)) else v
                           for k, v in args.items()})
