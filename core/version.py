"""
version.py — 這是第幾版，以及 GitHub 上有沒有新版

版本號本身在 core/__init__.py。
這裡只問版本號。下載和換成新版在 updater.py，使用者按了才會做。
"""

from __future__ import annotations

import re
import threading
from dataclasses import replace

from PySide6.QtCore import QThread, Signal

from . import VERSION  # noqa: F401  畫面從這裡拿
from .http_gateway import Cancelled, HttpGateway, HttpPolicy

LATEST_API = "https://api.github.com/repos/ohpargsohp/MangaGet/releases/latest"
DOWNLOAD_PAGE = "https://github.com/ohpargsohp/MangaGet/releases/latest"
CHECK_EVERY = 24 * 3600


_N = r"(0|[1-9][0-9]{0,3})"


def key(number: str) -> tuple[int, int, int]:
    """比大小用。"1.2.3" → (1, 2, 3)。1.0.0 以前只有一個數字："73" → (0, 73, 0)，一定比較舊。看不懂的是 (0, 0, 0)。"""
    if m := re.fullmatch(rf"{_N}\.{_N}\.{_N}", number):
        return int(m[1]), int(m[2]), int(m[3])
    return (0, int(number), 0) if re.fullmatch(_N, number) else (0, 0, 0)


def newer(number: str, than: str = VERSION) -> bool:
    return key(number) > key(than)


def version_number(tag) -> str:
    """GitHub 的標籤 → 版本號："v1.2.3" → "1.2.3"。看不懂回空字串。"""
    number = tag[1:] if isinstance(tag, str) and tag.startswith("v") else ""
    return number if any(key(number)) else ""


class VersionChecker(QThread):
    """問一次 GitHub 最新是第幾版。found 是版本號，問不到就是空字串。"""
    found = Signal(str)

    def __init__(self, policy: HttpPolicy, route=None):
        super().__init__()
        self.cancel = threading.Event()
        # 不傳 logger：沒網路是常有的事，不必在日誌裡一直寫
        self.gw = HttpGateway(replace(policy, timeout=10.0, max_retry=1), cancel=self.cancel, route=route)

    def run(self) -> None:
        latest = ""
        try:
            resp = self.gw.get(LATEST_API, extra_headers={"Accept": "application/vnd.github+json"})
            if resp.status_code == 200:
                latest = version_number(resp.json().get("tag_name"))
        except Cancelled:
            return
        except Exception:  # noqa: BLE001  問不到新版不影響任何功能
            pass
        finally:
            self.gw.close()
        self.found.emit(latest)
