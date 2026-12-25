"""
tools/icon.py — 把標誌存成 assets/icon.ico（Windows 執行檔用的圖示）

    python tools/icon.py

圖只畫在一個地方：gui/theme.py 的 _logo()。改了那裡，再跑這支，視窗和執行檔的圖示才會一樣。
"""

from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QByteArray, QIODevice  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402

from gui import theme  # noqa: E402


def ico() -> bytes:
    """ICO 檔：開頭、每一張的說明，再來是每一張 PNG。"""
    pictures = []
    for size in theme._LOGO_SIZES:
        data = QByteArray()
        out = QBuffer(data)
        out.open(QIODevice.WriteOnly)
        theme.logo(size).save(out, "PNG")
        pictures.append((size, bytes(data)))
    at, head = 6 + 16 * len(pictures), [struct.pack("<HHH", 0, 1, len(pictures))]
    for size, raw in pictures:
        head.append(struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(raw), at))      # 256 記成 0
        at += len(raw)
    return b"".join([*head, *(raw for _size, raw in pictures)])


if __name__ == "__main__":
    app = QGuiApplication([])
    (ROOT / "assets" / "icon.ico").write_bytes(ico())
    print("assets/icon.ico")
