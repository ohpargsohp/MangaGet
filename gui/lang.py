"""
gui/lang.py — 讓畫面元件跟著語言走

bind() 設定文字時順便把中文原文記在元件上；切換語言時 retranslate() 逐一重設，
不必重建畫面，所以正在下載的任務、選到一半的章節都不受影響。
"""

from __future__ import annotations

from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator
from PySide6.QtWidgets import QApplication, QWidget

from core import i18n
from core.i18n import tr

_qt_text: QTranslator | None = None     # 要留著參考，被回收的話翻譯就失效


def bind(widget, setter: str, text: str, /, **args) -> None:
    """widget.<setter>(翻譯後的 text)，例如 bind(edit, "setPlaceholderText", "…")。"""
    if not hasattr(widget, "_texts"):
        widget._texts = {}
    widget._texts[setter] = (text, args)
    getattr(widget, setter)(tr(text, **args))


def retranslate(root: QWidget) -> None:
    for w in (root, *root.findChildren(QWidget)):
        for setter, (text, args) in getattr(w, "_texts", {}).items():
            getattr(w, setter)(tr(text, **args))


def system_language() -> str:
    # 看顯示語言，不看地區：英文版 Windows 設在台灣，介面仍是英文
    return pick(QLocale.system().uiLanguages()[0])


def pick(tag: str) -> str:
    """zh-Hant-TW、zh-HK → 繁體；zh-Hans-CN、zh-SG、只寫 zh → 簡體；其他 → 英文。"""
    parts = tag.lower().replace("_", "-").split("-")
    if parts[0] != "zh":
        return "en"
    return "zh" if "hant" in parts or ("hans" not in parts and {"tw", "hk", "mo"} & {*parts}) else "cn"


def use(language: str) -> None:
    """切換語言，連 Qt 自己的文字（是／否、確定／取消、右鍵選單）一起換。"""
    global _qt_text
    i18n.use(language)
    app = QApplication.instance()
    if _qt_text is not None:
        app.removeTranslator(_qt_text)
        _qt_text = None
    if name := {"zh": "qtbase_zh_TW", "cn": "qtbase_zh_CN"}.get(i18n.language()):
        t = QTranslator()
        if t.load(name, QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
            app.installTranslator(t)
            _qt_text = t
