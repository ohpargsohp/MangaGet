"""
theme.py — 集中管理的 UI 外觀（配色、樣式表、圖示、陰影）

書架風（v19）：封面是主角，其他東西往後退。淺色側欄跟工作區融在一起，
一般按鈕沒有框，每頁只留一個實心的主按鈕。深淺兩套共用同一組名稱，改配色只動這個檔。
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QImage, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer

from core.i18n import language

LIGHT = dict(
    page="#f6f7f9", surface="#ffffff", sunken="#e6eaf0", hover="#dbe1e9", row="#eaedf2", line="#e1e5eb",
    ink="#14181f", muted="#566070", quiet="#4a5463",
    accent="#1170b4", accent_hover="#0c5a93", on_accent="#ffffff", accent_soft="#d9ebf8", accent_ink="#0c5a93",
    ok="#1b7047", ok_soft="#d9f0e4", warn="#855300", warn_soft="#fbecca",
    bad="#ad2d27", bad_soft="#fadedc",
    side="#eaedf2", side_ink="#4a5463", side_on="#14181f", side_sel="#ffffff",
    tray="#dfe4eb", tray_on="#ffffff", side_tray="#d9dee6", side_tray_on="#ffffff",
    cell="#ffffff", cell_line="#dbe0e8", cell_done="#edf0f4", cell_done_ink="#5d6777",
)
DARK = dict(
    page="#15181d", surface="#1f242c", sunken="#2c323c", hover="#39414d", row="#1f242c", line="#2c323c",
    ink="#e8ecf1", muted="#a9b3c1", quiet="#c3cbd6",
    accent="#63b7ee", accent_hover="#8dcdf6", on_accent="#0a1a27", accent_soft="#1c3c53", accent_ink="#8dcdf6",
    ok="#74d3a4", ok_soft="#173a2a", warn="#ecbd60", warn_soft="#3e3013",
    bad="#f2958f", bad_soft="#472422",
    side="#1c2027", side_ink="#a9b3c1", side_on="#ffffff", side_sel="#2c323c",
    tray="#2c323c", tray_on="#454e5c", side_tray="#12151a", side_tray_on="#2c323c",
    cell="#2c323c", cell_line="#2c323c", cell_done="#1a1e24", cell_done_ink="#98a2b0",
)

_current = LIGHT
_ASSETS = Path(__file__).resolve().parent.parent / "assets"        # 打包後在 _internal/assets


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
    app.setStyleSheet(_QSS % (t | {"font": _FONTS.get(language(), _FONTS["zh"]), "tick": (_ASSETS / f"tick-{'dark' if dark else 'light'}.png").as_posix()}))


# 簡體介面要用雅黑：同一個字，台灣和對岸的寫法不一樣（例如「骨」「直」）
_FONTS = {"zh": '"Microsoft JhengHei UI", "Microsoft JhengHei", "PingFang TC", "Noto Sans CJK TC"',
          "cn": '"Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC"'}
_QSS = """
QWidget { font-family: %(font)s, "Segoe UI", sans-serif;
          font-size: 14px; color: %(ink)s; }
QMainWindow, QDialog, #page { background: %(page)s; }
QLabel { background: transparent; }
QToolTip { background: %(surface)s; color: %(ink)s; border: 1px solid %(line)s; padding: 4px 6px; }
QMenu { background: %(surface)s; border: 1px solid %(line)s; padding: 5px; }
QMenu::item { padding: 8px 22px; border-radius: 6px; }
QMenu::item:selected { background: %(accent_soft)s; color: %(accent_ink)s; }

#side { background: %(side)s; }
#brand { font-size: 17px; font-weight: 700; }
#side QPushButton#nav { background: transparent; border: 1px solid transparent; border-radius: 10px; color: %(side_ink)s;
                        text-align: left; padding: 0 11px; min-height: 40px; }
#side QPushButton#nav:hover { color: %(side_on)s; background: %(side_tray)s; }
#side QPushButton#nav:checked { background: %(side_sel)s; color: %(side_on)s; font-weight: 700; }
#side QPushButton#nav:focus { border-color: %(accent)s; }
#sideTray { background: %(side_tray)s; border-radius: 10px; }
#sideTray QPushButton { background: transparent; border: 1px solid transparent; border-radius: 8px; color: %(side_ink)s;
                        padding: 6px 2px; font-size: 13px; }
#sideTray QPushButton:hover { color: %(side_on)s; }
#sideTray QPushButton:checked { background: %(side_tray_on)s; color: %(side_on)s; font-weight: 700; }
#sideTray QPushButton:focus { border-color: %(accent)s; }

#h1 { font-size: 24px; font-weight: 700; }
#h2 { font-size: 15px; font-weight: 700; }
#h3 { font-size: 18px; font-weight: 700; }
#section { font-size: 13px; font-weight: 700; color: %(quiet)s; }
#muted { color: %(muted)s; font-size: 13px; }
#card { background: %(surface)s; border: 1px solid %(line)s; border-radius: 14px; }
#divider { background: %(line)s; }
#code { background: %(sunken)s; border: none; border-radius: 8px; padding: 6px 8px; font-family: Consolas, Menlo, "DejaVu Sans Mono", %(font)s; font-size: 13px; }

QPushButton { background: %(sunken)s; border: 1px solid transparent; border-radius: 10px; padding: 9px 16px; }
QPushButton:hover { background: %(hover)s; }
QPushButton:focus { border-color: %(accent)s; }
QPushButton:disabled { color: %(muted)s; }
QPushButton#primary { background: %(accent)s; color: %(on_accent)s; font-weight: 700; padding: 10px 24px; }
QPushButton#primary:hover { background: %(accent_hover)s; }
QPushButton#primary:focus { border-color: %(ink)s; }
QPushButton#primary:disabled { background: %(sunken)s; color: %(muted)s; }
QPushButton#soft { background: %(accent_soft)s; color: %(accent_ink)s; font-weight: 700; }
QPushButton#soft:hover { background: %(accent)s; color: %(on_accent)s; }
QPushButton#text, QPushButton#link { background: transparent; color: %(quiet)s; padding: 9px 12px; }
QPushButton#link { color: %(accent_ink)s; font-weight: 700; }
QPushButton#text:hover, QPushButton#link:hover { background: %(sunken)s; }
QPushButton#text:disabled, QPushButton#link:disabled { background: transparent; color: %(muted)s; }
QPushButton#text:focus, QPushButton#link:focus { border-color: %(accent)s; }
QPushButton#flat { background: transparent; padding: 8px; }
QPushButton#flat:hover { background: %(sunken)s; }
QPushButton#flat:focus { border-color: %(accent)s; }

#tray { background: %(tray)s; border-radius: 10px; }
#tray QPushButton { background: transparent; border: 1px solid transparent; border-radius: 8px; }
#tray QPushButton#seg { padding: 7px 15px; color: %(quiet)s; }
#tray QPushButton#seg:checked { background: %(tray_on)s; color: %(ink)s; font-weight: 700; }
#tray QPushButton#step { padding: 0; min-width: 34px; min-height: 34px; font-size: 18px; }
#tray QPushButton:hover { background: %(hover)s; }
#tray QPushButton#seg:checked:hover { background: %(tray_on)s; }
#tray QPushButton:disabled { color: %(muted)s; background: transparent; }
#tray QPushButton:focus { border-color: %(accent)s; }

QLineEdit, QPlainTextEdit { background: %(surface)s; border: 1px solid %(line)s; border-radius: 10px;
    padding: 8px 11px; selection-background-color: %(accent)s; selection-color: %(on_accent)s; }
QLineEdit:focus, QPlainTextEdit:focus { border-color: %(accent)s; }
QLineEdit:disabled { background: %(sunken)s; color: %(muted)s; }
QDialog QLineEdit { padding: 5px 10px; border-radius: 8px; }
QPlainTextEdit#log { font-size: 12px; color: %(muted)s; }
#urlbar { background: %(surface)s; border: 1px solid %(line)s; border-radius: 14px; }
#urlbar[focus="true"] { border-color: %(accent)s; }
#urlbar QLineEdit { background: transparent; border: none; font-size: 15px; padding: 10px 4px; }

QListWidget { background: transparent; border: none; outline: none; }

#heroTitle { color: #ffffff; font-weight: 700; }
#hero QLabel { color: #e8ecf1; }
#hero QLabel#heroTitle { color: #ffffff; }
#hero QPushButton { background: rgba(16, 19, 25, 140); color: #ffffff; border: 1px solid transparent; }
#hero QPushButton:hover { background: rgba(16, 19, 25, 210); }
#hero QPushButton:focus { border-color: #ffffff; }
#hero QPushButton#heroMain, #hero QPushButton#heroMain:disabled { background: #ffffff; color: #14181f; font-weight: 700; }
#hero QPushButton#heroMain:hover { background: #e6eaf0; }
#hero QProgressBar { background: rgba(255, 255, 255, 71); }
#hero QProgressBar::chunk { background: #63b7ee; }
#footer { background: %(side)s; }

QProgressBar { background: %(sunken)s; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; }
QProgressBar::chunk { background: %(accent)s; border-radius: 3px; }
QProgressBar#big { background: %(accent_soft)s; border-radius: 4px; max-height: 8px; min-height: 8px; }
QProgressBar#big::chunk { border-radius: 4px; }
#bigNumber { font-size: 24px; font-weight: 700; }
#bigTitle { font-size: 19px; font-weight: 700; }
#taskRow { background: transparent; border-radius: 12px; }
#taskRow[hot="true"] { background: %(row)s; }
#status { font-weight: 700; color: %(muted)s; }
#status[tone="ok"], #muted[tone="ok"] { color: %(ok)s; }
#status[tone="warn"], #muted[tone="warn"] { color: %(warn)s; }
#status[tone="bad"], #muted[tone="bad"] { color: %(bad)s; }
#mark { font-size: 17px; font-weight: 700; }
#mark[tone="ok"] { color: %(ok)s; }
#mark[tone="warn"] { color: %(warn)s; }
#mark[tone="bad"] { color: %(bad)s; }
#toast { background: #20242c; border: 1px solid #454d5b; border-radius: 12px; }
#toast QLabel { color: #ffffff; }
#toast QPushButton#toastBtn { background: transparent; color: #7cc4f2; font-weight: 700; padding: 6px 12px; }
#toast QPushButton#toastBtn:hover { background: #333944; }
#toast QPushButton#toastBtn:focus { border-color: #7cc4f2; }
QListWidget#pickList { background: %(surface)s; border: 1px solid %(line)s; border-radius: 12px; padding: 6px; }
QListWidget#pickList::item { padding: 7px 8px; border-radius: 7px; color: %(ink)s; }
QListWidget#pickList::item:hover, QListWidget#pickList::item:selected { background: %(sunken)s; color: %(ink)s; }
QTableWidget#sources { background: %(surface)s; border: 1px solid %(line)s; border-radius: 12px; outline: none; }
QTableWidget#sources QHeaderView, QTableWidget#sources QHeaderView::section { background: transparent; border: none; color: %(muted)s; font-weight: 700; padding: 0; }
QTableWidget#sources QHeaderView::section:first { padding-left: 10px; }
QPushButton#siteRow { background: transparent; border: 1px solid transparent; border-radius: 9px; padding: 0; text-align: left; }
QPushButton#siteRow:hover { background: %(sunken)s; }
QPushButton#siteRow:checked { background: %(accent_soft)s; }
QPushButton#siteRow:focus { border-color: %(accent)s; }
QPushButton#siteRow QLabel[off="true"] { color: %(muted)s; }
QRadioButton { spacing: 9px; padding: 4px 0; background: transparent; }
QRadioButton::indicator { width: 14px; height: 14px; border: 1px solid %(muted)s; border-radius: 8px; background: %(surface)s; }
QRadioButton::indicator:hover, QRadioButton::indicator:focus { border-color: %(accent)s; }
QRadioButton::indicator:checked { width: 6px; height: 6px; border: 5px solid %(accent)s; border-radius: 8px; background: %(on_accent)s; }
QCheckBox { spacing: 8px; }
QCheckBox::indicator, QListWidget#pickList::indicator { width: 16px; height: 16px; border: 1px solid %(muted)s; border-radius: 4px; }
QCheckBox::indicator:hover, QCheckBox::indicator:focus { border: 1px solid %(accent)s; }
QCheckBox::indicator:checked, QListWidget#pickList::indicator:checked { background: %(accent)s; border-color: %(accent)s; image: url("%(tick)s"); }
#pill { border-radius: 9px; padding: 2px 9px; font-size: 12px; font-weight: 700;
        background: %(sunken)s; color: %(muted)s; }

QScrollArea, #scrollBody { background: transparent; border: none; }
QScrollBar:vertical { background: transparent; width: 12px; margin: 0; }
QScrollBar::handle:vertical { background: %(hover)s; border-radius: 4px; min-height: 36px; margin: 2px; }
QScrollBar::handle:vertical:hover { background: %(muted)s; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
"""


_shadows: dict[tuple, QPixmap] = {}


def shadow(size: QSize, radius: int, blur: int, alpha: int, dpr: float) -> QPixmap:
    """圓角方塊的柔邊陰影，四周各多 blur 像素。Qt 樣式表沒有陰影，所以自己畫：縮小再放大就是模糊。"""
    key = (size.width(), size.height(), radius, blur, alpha, dpr)
    if key not in _shadows:
        if len(_shadows) > 40:              # 拖動視窗大小時尺寸一直變，不要越積越多
            _shadows.clear()
        w, h = size.width() + 2 * blur, size.height() + 2 * blur
        img = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(20, 24, 31, alpha))
        p.drawRoundedRect(QRectF(blur, blur, size.width(), size.height()), radius, radius)
        p.end()
        pm = QPixmap.fromImage(soften(img, max(2, blur // 2)).scaled(
            round(w * dpr), round(h * dpr), Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
        pm.setDevicePixelRatio(dpr)
        _shadows[key] = pm
    return _shadows[key]


def soften(img: QImage, strength: int) -> QImage:
    """便宜的模糊：先縮小 strength 倍，再分幾次放大回來。"""
    w, h = img.width(), img.height()
    small = img.scaled(max(2, w // strength), max(2, h // strength), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    while small.width() * 2 < w:
        small = small.scaled(small.width() * 2, small.height() * 2, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    return small.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


# ---------- 圖示：24x24 線條，顏色跟著主題 ----------
_ICONS = {
    "download": "M12 4v11M7 10.5l5 5 5-5M5 20h14",
    "tasks": "M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01",
    "history": "M12 7.5V12l3 2M4.5 12a7.5 7.5 0 1 0 2.4-5.5M4.5 4.5v3.5H8",
    "bookmark": "M7 4h10v16l-5-4-5 4z",
    "shelf": "M4.500 5h4v14h-4zM8.500 5h4v14h-4zM13.800 6.200l3.600-1 3.500 13-3.600 1z",
    "cbz": "M5 8h14v11.500H5zM4 4.500h16V8H4zM10 12h4",
    "ai": "M11 4l1.700 4.800L17.500 10.500l-4.800 1.700L11 17l-1.700-4.800L4.500 10.500l4.800-1.700zM18 15l.8 2.200L21 18l-2.200.8L18 21l-.8-2.200L15 18l2.200-.8z",
    "sites": "M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16M4 12h16M12 4c2.6 2.3 3.8 5 3.8 8s-1.2 5.700-3.800 8c-2.600-2.300-3.800-5-3.800-8S9.400 6.300 12 4",
    "settings": "M4 8h9M18 8h2M4 16h2M11 16h9M15.500 5.700a2.300 2.300 0 1 0 0 4.600 2.300 2.300 0 0 0 0-4.600M8.500 13.700a2.300 2.300 0 1 0 0 4.600 2.300 2.300 0 0 0 0-4.600",
    "folder": "M4 7a1.500 1.500 0 0 1 1.500-1.500H10l2 2.500h6.500A1.500 1.500 0 0 1 20 9.500V17a1.500 1.500 0 0 1-1.500 1.500h-13A1.500 1.500 0 0 1 4 17z",
    "play": "M8 5.500l10 6.500-10 6.500z",
    "stop": "M7 7h10v10H7z",
    "up": "M12 19V6M6.500 11.500L12 6l5.500 5.500",
    "down": "M12 5v13M6.500 12.500L12 18l5.500-5.500",
    "close": "M7 7l10 10M17 7L7 17",
    "search": "M10.500 4.500a6 6 0 1 0 0 12 6 6 0 0 0 0-12M15 15l5 5",
    "link": "M10 14a4 4 0 0 0 5.700 0l3-3A4 4 0 0 0 13 5.300l-1 1M14 10a4 4 0 0 0-5.700 0l-3 3A4 4 0 0 0 11 18.700l1-1",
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
    """設定按鈕圖示，並記住名稱，切換深淺色時 retint() 才能重畫。role 是配色名稱，或固定的 #色碼。"""
    button.setProperty("iconName", name)
    button.setProperty("iconRole", role)
    button.setIconSize(QSize(size, size))
    icon = QIcon(pixmap(name, _current.get(role, role), size))
    if role == "side_ink":
        icon.addPixmap(pixmap(name, _current["accent"], size), QIcon.Normal, QIcon.On)
    icon.addPixmap(pixmap(name, _current["muted"] if role in _current else role, size), QIcon.Disabled)
    button.setIcon(icon)


def retint(root) -> None:
    from PySide6.QtWidgets import QAbstractButton
    for b in root.findChildren(QAbstractButton):
        if b.property("iconName"):
            set_icon(b, b.property("iconName"), b.property("iconRole"), b.iconSize().width())


_LOGO_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def _star(x: float, y: float, r: float) -> str:
    k = r * .18
    return (f'<path d="M{x} {y - r}Q{x + k} {y - k} {x + r} {y}Q{x + k} {y + k} {x} {y + r}Q{x - k} {y + k} {x - r} {y}'
            f'Q{x - k} {y - k} {x} {y - r}z" fill="#ffc53d"/>')


def _logo(shown: int) -> str:
    """
    一頁漫畫，中間一個往下的箭頭；星星代表 AI。看起來越小，畫得越簡單：
    太小時分格和星星只會糊掉，留下箭頭才認得出來。改了之後要跑 python tools/icon.py。
    """
    some, all_ = shown >= 24, shown >= 40
    x, y, w, h = (11, 8, 42, 48) if some else (10, 7, 44, 50)
    arrow = "M27 16a2 2 0 0 1 2-2h6a2 2 0 0 1 2 2v13h7a1.8 1.8 0 0 1 1.4 2.9L33.6 47.2a2 2 0 0 1-3.2 0L18.6 31.9A1.8 1.8 0 0 1 20 29h7z"
    parts = [f'<rect width="64" height="64" rx="14.5" fill="url(#g)"/><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="5" fill="#ffffff"/>']
    if some:
        cells = "#b5d8f2" if all_ else "#c3dff4"
        parts.append(f'<path d="M15 12h34v7L15 24.5zM15 29.5l34-5.5v14.5L15 44zM15 49l34-5.5V52H15z" fill="{cells}" stroke="{cells}" '
                     f'stroke-width="1.6" stroke-linejoin="round"/>'
                     f'<path d="{arrow}" fill="#ffffff" stroke="#ffffff" stroke-width="5.5" stroke-linejoin="round"/>')
    parts.append(f'<path d="{arrow}" fill="#0f69ad"/>')
    if some:
        parts.append('<circle cx="51.5" cy="12.5" r="10" fill="#1f7fc6"/>' + _star(51.5, 12.5, 8.6 if all_ else 9.6))
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><defs><linearGradient id="g" x1="0" y1="0" x2="0.35" y2="1">'
            '<stop offset="0" stop-color="#2f9be2"/><stop offset="1" stop-color="#0d5b9b"/></linearGradient></defs>'
            + "".join(parts) + "</svg>")


def logo(size: int, shown: int = 0) -> QPixmap:
    """size 是幾個像素；shown 是看起來多大，高解析度的螢幕上兩個不一樣。"""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(_logo(shown or size).encode())).render(p, QRectF(0, 0, size, size))
    p.end()
    return pm


def app_icon() -> QIcon:
    icon = QIcon()
    for s in _LOGO_SIZES:
        icon.addPixmap(logo(s))
    return icon
