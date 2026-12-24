"""
theme.py — 集中管理的 UI 外觀（配色、樣式表、圖示）

配色概念取自漫畫原稿：墨色的側欄、紙白的工作區，重點色是漫畫家打草稿用的
「不顯影藍筆」。深淺兩套共用同一組名稱，改配色只動這個檔。
"""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer

LIGHT = dict(
    page="#f1f3f6", surface="#ffffff", sunken="#e6eaf0", line="#d5dbe4",
    ink="#14181f", muted="#566070",
    accent="#1170b4", accent_hover="#0c5a93", on_accent="#ffffff", accent_soft="#d9ebf8",
    ok="#1b7047", ok_soft="#d9f0e4", warn="#855300", warn_soft="#fbecca",
    bad="#ad2d27", bad_soft="#fadedc",
    side="#161a21", side_ink="#a9b3c1", side_on="#ffffff", side_sel="#28303c",
)
DARK = dict(
    page="#15181d", surface="#1e222a", sunken="#2a303a", line="#363d49",
    ink="#e8ecf1", muted="#9ca7b6",
    accent="#63b7ee", accent_hover="#8dcdf6", on_accent="#0a1a27", accent_soft="#1c3c53",
    ok="#74d3a4", ok_soft="#173a2a", warn="#ecbd60", warn_soft="#3e3013",
    bad="#f2958f", bad_soft="#472422",
    side="#0d0f13", side_ink="#9ca7b6", side_on="#ffffff", side_sel="#242a34",
)

_current = LIGHT


def tokens() -> dict:
    return _current


def color(name: str) -> QColor:
    return QColor(_current[name])


def apply(app, mode: str) -> None:
    """mode: "system" | "light" | "dark"。可在執行中隨時切換。"""
    global _current
    hints = QGuiApplication.styleHints()
    if hasattr(hints, "setColorScheme"):       # Qt 6.8+：連視窗標題列一起變色
        hints.setColorScheme({"light": Qt.ColorScheme.Light, "dark": Qt.ColorScheme.Dark}.get(
            mode, Qt.ColorScheme.Unknown))
    dark = mode == "dark" or (mode == "system" and hints.colorScheme() == Qt.ColorScheme.Dark)
    _current = DARK if dark else LIGHT
    t = _current
    pal = QPalette()
    for role, name in (
        (QPalette.Window, "page"), (QPalette.Base, "surface"), (QPalette.AlternateBase, "page"),
        (QPalette.Button, "surface"), (QPalette.WindowText, "ink"), (QPalette.Text, "ink"),
        (QPalette.ButtonText, "ink"), (QPalette.Highlight, "accent"),
        (QPalette.HighlightedText, "on_accent"), (QPalette.ToolTipBase, "surface"),
        (QPalette.ToolTipText, "ink"), (QPalette.PlaceholderText, "muted"),
    ):
        pal.setColor(role, QColor(t[name]))
    app.setPalette(pal)
    app.setStyleSheet(_QSS % t)


_QSS = """
QWidget { font-family: "Microsoft JhengHei UI", "Microsoft JhengHei", "Noto Sans CJK TC", "Segoe UI", sans-serif;
          font-size: 14px; color: %(ink)s; }
QMainWindow, QDialog, #page { background: %(page)s; }
QLabel { background: transparent; }
QToolTip { background: %(surface)s; color: %(ink)s; border: 1px solid %(line)s; padding: 4px 6px; }

#side { background: %(side)s; }
#brand { color: %(side_on)s; font-size: 17px; font-weight: 700; }
#side QPushButton { background: transparent; border: none; border-radius: 8px; color: %(side_ink)s;
                    text-align: left; padding: 10px 12px; font-size: 14px; }
#side QPushButton:hover { color: %(side_on)s; }
#side QPushButton:checked { background: %(side_sel)s; color: %(side_on)s; font-weight: 600; }
#side QPushButton:focus { border: 1px solid %(side_ink)s; padding: 9px 11px; }
#side QPushButton#lang { text-align: center; padding: 6px 4px; font-size: 13px; border: 1px solid %(side_sel)s; }
#side QPushButton#lang:focus { border-color: %(side_ink)s; padding: 6px 4px; }

#h1 { font-size: 22px; font-weight: 700; }
#h2 { font-size: 15px; font-weight: 600; }
#comicTitle { font-size: 20px; font-weight: 700; }
#muted { color: %(muted)s; font-size: 13px; }
#card, #bar { background: %(surface)s; border: 1px solid %(line)s; border-radius: 10px; }

QPushButton { background: %(surface)s; border: 1px solid %(line)s; border-radius: 8px; padding: 7px 14px; }
QPushButton:hover { border-color: %(accent)s; color: %(accent)s; }
QPushButton:pressed { background: %(accent_soft)s; }
QPushButton:focus { border-color: %(accent)s; }
QPushButton:disabled { color: %(muted)s; background: %(sunken)s; border-color: %(sunken)s; }
QPushButton#primary { background: %(accent)s; border-color: %(accent)s; color: %(on_accent)s; font-weight: 600;
                      padding: 8px 20px; }
QPushButton#primary:hover { background: %(accent_hover)s; border-color: %(accent_hover)s; }
QPushButton#primary:focus { border-color: %(ink)s; }
QPushButton#primary:disabled { background: %(sunken)s; border-color: %(sunken)s; color: %(muted)s; }
QPushButton#flat { background: transparent; border: 1px solid transparent; padding: 6px; }
QPushButton#flat:hover { background: %(sunken)s; }
QPushButton#flat:focus { border-color: %(accent)s; }
QPushButton#seg:checked { background: %(accent_soft)s; border-color: %(accent)s; color: %(accent)s; font-weight: 600; }

QLineEdit, QPlainTextEdit, QComboBox { background: %(surface)s; border: 1px solid %(line)s; border-radius: 8px;
    padding: 7px 10px; selection-background-color: %(accent)s; selection-color: %(on_accent)s; }
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus { border-color: %(accent)s; }
QLineEdit#url { font-size: 15px; padding: 9px 12px; }
QPlainTextEdit#log { font-size: 12px; color: %(muted)s; }

QListWidget { background: transparent; border: none; outline: none; }
QTableWidget { background: %(surface)s; border: 1px solid %(line)s; border-radius: 10px; gridline-color: transparent;
               selection-background-color: %(accent_soft)s; selection-color: %(ink)s; outline: none; }
QTableWidget::item { padding: 8px 10px; border-bottom: 1px solid %(sunken)s; }
QHeaderView, QHeaderView::section { background: %(surface)s; color: %(muted)s; border: none; font-size: 13px; }
QHeaderView::section { padding: 9px 10px; border-bottom: 1px solid %(line)s; }

QProgressBar { background: %(sunken)s; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; }
QProgressBar::chunk { background: %(accent)s; border-radius: 3px; }
QProgressBar[tone="ok"]::chunk { background: %(ok)s; }
QProgressBar[tone="warn"]::chunk { background: %(warn)s; }
QProgressBar[tone="bad"]::chunk { background: %(bad)s; }
#pill { border-radius: 9px; padding: 2px 9px; font-size: 12px; font-weight: 600;
        background: %(sunken)s; color: %(muted)s; }
#pill[tone="run"] { background: %(accent_soft)s; color: %(accent)s; }
#pill[tone="ok"] { background: %(ok_soft)s; color: %(ok)s; }
#pill[tone="warn"] { background: %(warn_soft)s; color: %(warn)s; }
#pill[tone="bad"] { background: %(bad_soft)s; color: %(bad)s; }

QScrollArea, #scrollBody { background: transparent; border: none; }
QScrollBar:vertical { background: transparent; width: 12px; margin: 0; }
QScrollBar::handle:vertical { background: %(line)s; border-radius: 4px; min-height: 36px; margin: 2px; }
QScrollBar::handle:vertical:hover { background: %(muted)s; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
"""


# ---------- 圖示：24x24 線條，顏色跟著主題 ----------
_ICONS = {
    "download": "M12 4v11M7 10.5l5 5 5-5M5 20h14",
    "tasks": "M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01",
    "history": "M12 7.5V12l3 2M4.5 12a7.5 7.5 0 1 0 2.4-5.5M4.5 4.5v3.5H8",
    "bookmark": "M7 4h10v16l-5-4-5 4z",
    "sites": "M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16M4 12h16M12 4c2.6 2.3 3.8 5 3.8 8s-1.2 5.700-3.800 8c-2.600-2.300-3.800-5-3.800-8S9.400 6.300 12 4",
    "settings": "M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4",
    "folder": "M4 7a1.500 1.500 0 0 1 1.500-1.500H10l2 2.500h6.500A1.500 1.500 0 0 1 20 9.500V17a1.500 1.500 0 0 1-1.500 1.500h-13A1.500 1.500 0 0 1 4 17z",
    "play": "M8 5.500l10 6.500-10 6.500z",
    "stop": "M7 7h10v10H7z",
    "up": "M12 19V6M6.500 11.500L12 6l5.500 5.500",
    "down": "M12 5v13M6.500 12.500L12 18l5.500-5.500",
    "close": "M7 7l10 10M17 7L7 17",
    "log": "M5 5h14v14H5zM8.500 9.500h7M8.500 14.500h4",
}


def pixmap(name: str, tint: str, size: int = 20, dpr: float = 2.0) -> QPixmap:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{tint}" '
           f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="{_ICONS[name]}"/></svg>')
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, size * dpr, size * dpr))
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def set_icon(button, name: str, role: str = "ink", size: int = 18) -> None:
    """設定按鈕圖示，並記住名稱，切換深淺色時 retint() 才能重畫。"""
    button.setProperty("iconName", name)
    button.setProperty("iconRole", role)
    button.setIconSize(QSize(size, size))
    icon = QIcon(pixmap(name, _current[role], size))
    if role == "side_ink":
        icon.addPixmap(pixmap(name, _current["side_on"], size), QIcon.Normal, QIcon.On)
    icon.addPixmap(pixmap(name, _current["muted"], size), QIcon.Disabled)
    button.setIcon(icon)


def retint(root) -> None:
    from PySide6.QtWidgets import QAbstractButton
    for b in root.findChildren(QAbstractButton):
        if b.property("iconName"):
            set_icon(b, b.property("iconName"), b.property("iconRole"), b.iconSize().width())


_LOGO = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
<rect x="2" y="2" width="60" height="60" rx="14" fill="#1170b4"/>
<path d="M14 14h36a4 4 0 0 1 4 4v22a4 4 0 0 1-4 4H33l-9 9v-9H14a4 4 0 0 1-4-4V18a4 4 0 0 1 4-4z" fill="#ffffff"/>
<path d="M32 19v14M25.500 27.500l6.500 6.500 6.500-6.500M23 39h18" fill="none" stroke="#14181f" stroke-width="4"
 stroke-linecap="round" stroke-linejoin="round"/></svg>"""


def logo(size: int) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(_LOGO.encode())).render(p, QRectF(0, 0, size, size))
    p.end()
    return pm


def app_icon() -> QIcon:
    icon = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(logo(s))
    return icon
