"""
gui/covers.py — 漫畫封面：背景抓取、本機快取、沒有圖時的替代封面

來源優先順序：網站封面 → 已下載章節的第一頁 → 自己畫的網點封面。
抓不到封面絕不影響下載，也不會跳錯誤視窗，只會留一行日誌。

執行緒規則（同 v8 起的鐵律）：背景只碰檔案與 QImage；QPixmap 與畫面元件只在主執行緒用。
"""

from __future__ import annotations

import hashlib
import re
import time
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QObject, QRect, QRectF, QRunnable, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QColor, QFont, QImage, QImageReader, QPainter, QPainterPath, QPixmap

from core.http_gateway import HttpGateway
from core.i18n import tr
from core.image_check import HEAD, picture_kind
from core.parser_engine import about_comic
from gui.theme import soften

_WIDTH = 400     # 快取圖寬度，夠最大的封面在高解析螢幕使用


class _Bridge(QObject):
    done = Signal(str, bool)
    intro = Signal(str, str)


class _Job(QRunnable):
    def __init__(self, store: CoverStore, url: str, cfg, local_dir: Path | None, image: str = ""):
        super().__init__()
        # 獨立 gateway（requests.Session 不能跨執行緒共用）；封面是裝飾，失敗不重試
        self.gw = HttpGateway(replace(store.gw.policy, timeout=10.0, max_retry=1), logger=store.gw.log,
                              cancel=store.gw.cancel,
                              gate=store.gate_of(cfg.key) if store.gate_of and cfg else None)
        self.store, self.url, self.cfg, self.local_dir, self.image = store, url, cfg, local_dir, image

    def run(self) -> None:
        site, local = self.store.files(self.url)
        ok = False
        try:
            if self.cfg is not None and not site.exists():
                ok = self._from_site(site)
            if not ok and not site.exists() and not local.exists() and self.local_dir:
                ok = self._from_local(local)
        except Exception as exc:  # noqa: BLE001  封面失敗不影響任何功能
            self.gw.log(tr("封面取得失敗（不影響下載）: {reason}", reason=exc))
        finally:
            self.gw.session.close()
            try:
                self.store.bridge.done.emit(self.url, ok)
            except RuntimeError:   # 視窗已關閉
                pass

    def _from_site(self, dest: Path) -> bool:
        img_url = self.image
        if not img_url:                         # 讀漫畫主頁找封面，頁面上的說明也順便帶回來
            about = about_comic(self.gw, self.cfg, self.url)
            img_url = about.cover
            if about.intro:
                self._tell_intro(about.intro)
        if not img_url:
            return False
        raw = dest.with_suffix(".download")
        try:
            code = self.gw.download_to_file(img_url, raw, referer=self.url, description=tr("封面"))
            return code == 200 and _shrink(raw, dest)
        finally:
            raw.unlink(missing_ok=True)

    def _tell_intro(self, text: str) -> None:
        try:
            self.store.bridge.intro.emit(self.url, text)
        except RuntimeError:                    # 視窗已關閉
            pass

    def _from_local(self, dest: Path) -> bool:
        def number(p: Path):
            m = re.search(r"\d+(?:\.\d+)?", p.name)
            return float(m.group()) if m else float("inf")
        if not self.local_dir.is_dir():
            return False
        for chapter in sorted((d for d in self.local_dir.iterdir() if d.is_dir()), key=number):
            first = next((p for p in sorted(chapter.glob("001.*")) if p.suffix != ".part"), None)
            if first and _shrink(first, dest):
                return True
        return False


def _shrink(src: Path, dest: Path) -> bool:
    with open(src, "rb") as f:
        kind = picture_kind(f.read(HEAD))
    reader = QImageReader(str(src), kind.encode())      # 只用這一種格式打開；不是一般圖片就打不開
    reader.setAutoDetectImageFormat(False)              # 讓 Qt 自己猜，會把 SVG 也打開，而 SVG 能讓 Qt 當掉（CVE-2026-8168）
    size = reader.size()
    if size.isValid() and size.width() > _WIDTH:
        reader.setScaledSize(size.scaled(_WIDTH, size.height(), Qt.KeepAspectRatio))
    img: QImage = reader.read()
    if img.isNull():
        return False
    tmp = dest.with_suffix(".tmp")
    if not img.save(str(tmp), "PNG"):
        return False
    tmp.replace(dest)
    return True


class CoverStore(QObject):
    """主執行緒用的封面倉庫。ready 發出時，重畫用到該網址的地方即可。"""
    ready = Signal(str)
    intro = Signal(str, str)                    # 漫畫主頁, 說明

    def __init__(self, cache_dir: Path, gw: HttpGateway, registry, parent=None, gate_of=None):
        super().__init__(parent)
        self.gate_of = gate_of
        self.dir, self.gw, self.registry = Path(cache_dir), gw, registry
        self.bridge = _Bridge(self)
        self.bridge.done.connect(self._on_done, Qt.QueuedConnection)
        self.bridge.intro.connect(self.intro, Qt.QueuedConnection)
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(1)          # 一次只抓一張，不跟下載搶、也不惹網站反爬
        self._busy: set[str] = set()
        self._tried: set[str] = set()
        self._raw: dict[str, QPixmap] = {}
        self._sized: dict[tuple, QPixmap] = {}

    def files(self, url: str) -> tuple[Path, Path]:
        key = hashlib.sha1(url.strip().rstrip("/").encode(), usedforsecurity=False).hexdigest()[:20]
        return self.dir / f"{key}.png", self.dir / f"{key}.local.png"

    def request(self, url: str, local_dir: Path | None = None, *, again: bool = False, image: str = "") -> None:
        """需要的話在背景抓封面。同一次執行每個網址只試一次，again=True 可再試。已經知道圖的網址就給 image，不必再讀漫畫主頁。"""
        if not url or url in self._busy or (url in self._tried and not again):
            return
        if self.files(url)[0].exists():
            return
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            return
        self._busy.add(url)
        self.pool.start(_Job(self, url, self.registry.resolve(url), local_dir, image))

    def request_image(self, url: str, image: str) -> None:
        """已經知道封面圖網址時用（搜尋結果），不必再讀一次漫畫主頁。"""
        if not image or url in self._busy or url in self._tried or self.files(url)[0].exists():
            return
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
        except OSError:
            return
        self._busy.add(url)
        self.pool.start(_Job(self, url, self.registry.resolve(url), None, image))

    def drop_waiting(self) -> None:
        """換了別的搜尋：還沒開始抓的不要了，之後需要時可以再排。"""
        self.pool.clear()
        self._busy.clear()

    def forget_old(self, days: int = 7) -> None:
        """清掉放很久的快取（只給搜尋用；書架的封面要一直留著）。"""
        try:
            for f in self.dir.glob("*"):
                if time.time() - f.stat().st_mtime > days * 86400:
                    f.unlink(missing_ok=True)
        except OSError:
            pass

    def _on_done(self, url: str, ok: bool) -> None:
        self._busy.discard(url)
        self._tried.add(url)
        if ok:
            self._raw.pop(url, None)
            self._sized = {k: v for k, v in self._sized.items() if k[0] != url}
            self.ready.emit(url)

    def cancel(self) -> None:
        """關閉程式時：還沒開始抓的封面都不抓了。"""
        self.pool.clear()

    def pixmap(self, url: str, title: str, size: QSize, dpr: float = 1.0, radius: int = 6) -> QPixmap:
        """一定會回傳一張圖：有封面給封面，沒有就給網點替代圖。"""
        key = (url, title, size.width(), size.height(), dpr, radius)
        if key in self._sized:
            return self._sized[key]
        if len(self._sized) > 400:          # 拖動視窗大小時尺寸一直變，不要越積越多
            self._sized.clear()
        raw = self._load(url)
        pm = QPixmap(size * dpr)
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, size.width(), size.height()), radius, radius)
        p.setClipPath(path)
        if raw.isNull():
            _paint_placeholder(p, title, size)
        else:
            want = raw.size().scaled(size, Qt.KeepAspectRatioByExpanding)
            x = (size.width() - want.width()) // 2
            y = (size.height() - want.height()) // 4      # 封面重點多半偏上，裁切時留上面
            p.drawPixmap(QRect(x, y, want.width(), want.height()), raw)
        p.end()
        self._sized[key] = pm
        return pm

    def _load(self, url: str) -> QPixmap:
        raw = self._raw.get(url)
        if raw is None:
            raw = QPixmap()
            for f in self.files(url):
                if url and f.exists() and raw.load(str(f)):
                    break
            self._raw[url] = raw
        return raw

    def backdrop(self, url: str, title: str) -> QPixmap:
        """漫畫頁最上面的背景：同一張封面模糊放大，顏色就會跟著這部漫畫走。"""
        key = (url, title, "backdrop")
        if key not in self._sized:
            raw = self._load(url)
            if raw.isNull():
                raw = self.pixmap(url, title, QSize(180, 240), 1.0, 0)
            wide = raw.toImage().scaled(360, 480, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            wide = wide.copy(0, wide.height() // 6, wide.width(), wide.height() // 3)
            # 縮到很小再放大就是模糊；平均過的顏色會變灰，所以把鮮豔度補回來
            tiny = wide.scaled(8, 4, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).convertToFormat(QImage.Format_RGB32)
            for x in range(tiny.width()):
                for y in range(tiny.height()):
                    h, sat, v, _a = tiny.pixelColor(x, y).getHsv()
                    tiny.setPixelColor(x, y, QColor.fromHsv(max(h, 0), min(255, int(sat * 1.7)), v))
            self._sized[key] = QPixmap.fromImage(soften(
                tiny.scaled(320, 160, Qt.IgnoreAspectRatio, Qt.SmoothTransformation), 20))
        return self._sized[key]


_HUES = ("#2f6f9f", "#8a4b6b", "#4c7a5a", "#a0603a", "#5a5f9c", "#3d7d80")


def _paint_placeholder(p: QPainter, title: str, size: QSize) -> None:
    """漫畫網點紙風格的替代封面：同一部漫畫永遠同一個顏色。"""
    w, h = size.width(), size.height()
    base = QColor(_HUES[int(hashlib.sha1(title.encode(), usedforsecurity=False).hexdigest(), 16) % len(_HUES)])
    p.fillRect(0, 0, w, h, base)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 255, 255, 60))
    step = max(4.0, w / 18)
    row, y = 0, 0.0
    while y < h + step:
        r = step * 0.5 * (y / h) ** 1.1            # 由上到下網點漸大
        x = step / 2 if row % 2 else 0.0
        while r > 0.3 and x < w + step:
            p.drawEllipse(QRectF(x - r, y - r, 2 * r, 2 * r))
            x += step
        y += step * 0.86
        row += 1
    text = re.sub(r"[\W_]+", "", title)[:4] or "漫畫"
    lines = [text[:2], text[2:]] if len(text) > 2 else [text]
    font = QFont(p.font())
    font.setPixelSize(int(w * 0.34))
    font.setBold(True)
    p.setFont(font)
    p.setPen(QColor("#ffffff"))
    lh = w * 0.42
    top = (h - lh * len(lines)) / 2
    for i, line in enumerate(lines):
        p.drawText(QRectF(0, top + i * lh, w, lh), Qt.AlignCenter, line)
