"""
net.py — 是網站有狀況，還是我們自己的網路斷了

只有連續失敗時才來問，平常不會多連任何地方。問法是跟幾個一直都在的主機打個招呼（只連線，不傳東西），
有一個應門就算有網路。用 proxy 上網的，直接連會被擋，改成問 proxy 還在不在。

  online()      現在有沒有網路
  wait_back()   等網路回來，隔一陣子問一次
"""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Callable
from urllib.parse import urlsplit
from urllib.request import getproxies

HOSTS = (("www.msftconnecttest.com", 80), ("github.com", 443), ("1.1.1.1", 443))    # 第一個是 Windows 自己用來判斷的
TIMEOUT = 4.0
FRESH = 3.0             # 幾秒內問過的，直接用上次的答案（好幾個任務會同時來問）
AGAIN = 10.0            # 斷線時，隔幾秒看一次回來了沒

_lock = threading.Lock()
_last = (0.0, True)     # 什麼時候問的、有沒有
_count = threading.Lock()       # 只管下面這個數字。不能用 _lock：問網路時會佔住它好幾秒，按停止會跟著等
_waiting = 0                    # 有幾個在等網路回來
down = threading.Event()        # 正在等網路回來，畫面和 AI 用來說明


def reach(host: str, port: int, timeout: float = TIMEOUT) -> bool:
    """連不連得到。對方拒絕也算連得到：路是通的。"""
    try:
        socket.create_connection((host, port), timeout).close()
        return True
    except ConnectionRefusedError:
        return True
    except (OSError, UnicodeError):
        return False


def proxy() -> tuple[str, int] | None:
    """系統設定的 proxy（位址, 埠號）；沒有就 None。"""
    try:
        got = getproxies()
        u = urlsplit(got.get("https") or got.get("http") or "")
        return (u.hostname, u.port or (443 if u.scheme == "https" else 80)) if u.hostname else None
    except (OSError, ValueError):
        return None


def look() -> bool:
    """真的去問一次。"""
    way = proxy()
    return any(reach(*h) for h in ([way] if way else HOSTS))


def online() -> bool:
    global _last
    with _lock:
        if not 0 <= time.monotonic() - _last[0] < FRESH:
            here = look()
            _last = (time.monotonic(), here)
        if _last[1]:
            down.clear()
        return _last[1]


def wait_back(cancel: threading.Event, most: float = float("inf"), moved: Callable[[], bool] = lambda: False) -> bool:
    """等網路回來。cancel 設定了、或等超過 most 秒，回 False。moved() 說換了一條路走，就不用等了，回 True。
    不等了也要說一聲：沒有人在等，就不再說「網路斷了」。"""
    global _waiting
    with _count:
        _waiting += 1
        down.set()
    try:
        end = time.monotonic() + most
        while (left := end - time.monotonic()) > 0:
            if cancel.wait(min(AGAIN, left)):
                return False
            if moved() or online():
                return True
        return False
    finally:
        with _count:
            _waiting -= 1
            if not _waiting:
                down.clear()
