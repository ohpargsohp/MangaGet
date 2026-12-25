"""gui/upgrade.py — 改名後第一次在新資料夾打開：問要不要把舊 MangaKit 的資料複製過來"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QMessageBox

from core import moving, safe_json
from core.i18n import tr
from core.one_copy import OneCopy
from gui import lang


def offer_old_data(base_dir: Path, logger) -> None:
    """第一次在新資料夾打開，附近有用過的 MangaKit：問要不要把資料複製過來。"""
    old = moving.find_old(base_dir)
    if old is None:
        return
    lang.use(safe_json.load(old / "settings.json", dict, logger.info).get("language") or lang.system_language())
    if QMessageBox.question(None, "MangaGet", tr(
            "找到改名前的 MangaKit：\n{path}\n\n要把書架、書籤和設定複製過來嗎？舊的資料夾不會動，漫畫也留在原本的地方。",
            path=old)) != QMessageBox.Yes:
        return
    lock = OneCopy(old)
    while not lock.take():
        if QMessageBox.question(None, "MangaGet", tr("舊的 MangaKit 還開著，先把它關掉再按「重試」。"),
                                QMessageBox.Retry | QMessageBox.Cancel) != QMessageBox.Retry:
            return
    try:
        moving.bring_over(old, base_dir)
        logger.info("已從 %s 複製資料", old)
    except OSError:
        logger.exception("複製舊資料失敗")
        QMessageBox.warning(None, "MangaGet", tr("有些檔案複製不過來。也可以自己把舊資料夾裡的 .json 檔複製過來。"))
