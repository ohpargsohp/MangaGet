"""
outside.py — 網站給的網址，有沒有指向使用者自己的電腦，或家裡、公司的網路

圖片網址是網站寫的，不能它寫什麼就連什麼：寫成 http://192.168.1.1/… 的話，等於叫這台電腦去敲自己家的路由器。
使用者自己加的網站本來就在區網裡（例如自己架的）則照常，看 home。
"""

from __future__ import annotations

import socket
import time
from ipaddress import ip_address, ip_network
from urllib.parse import urlsplit

# 不能用 is_private：它把 198.18.0.0/15 也算進去，但 Clash 之類的 TUN 模式會讓每個網站都查到那一段
_INSIDE = [ip_network(n) for n in (
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12", "192.168.0.0/16",
    "224.0.0.0/4", "255.255.255.255/32", "::/128", "::1/128", "fc00::/7", "fe80::/10", "ff00::/8")]
_NAMES = (".localhost", ".local", ".lan", ".internal", ".intranet", ".home.arpa")
REMEMBER = 60.0                         # 同一個名稱多久內不再查
_known: dict[str, tuple[float, bool]] = {}


def points_inside(url: str, home: str = "", look_up: bool = True) -> str:
    """
    指向裡面的話回傳主機名稱，否則回空字串。
    home：這個網址是從哪一頁來的；那一頁本來就在裡面，就不算。
    look_up：要不要查名稱對到哪個 IP。走代理時由代理去查，我們自己查的不準，不要查。
    """
    host = _host(url)
    return host if _inside(host, look_up) and not _inside(_host(home), look_up) else ""


def _host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").rstrip(".")
    except ValueError:
        return ""


def _inside(host: str, look_up: bool) -> bool:
    if not host:
        return False
    for read in (lambda: host.split("%", maxsplit=1)[0], lambda: socket.inet_ntoa(socket.inet_aton(host))):      # 後者認得 2130706433、127.1 這種寫法
        try:
            return _near(read())
        except (OSError, ValueError):
            continue
    if "." not in host or host.endswith(_NAMES):        # 沒有點的（localhost、router）只有自己的網路認得
        return True
    if not look_up:
        return False
    now = time.monotonic()
    when, near = _known.get(host, (-REMEMBER, False))
    if now - when >= REMEMBER:
        if len(_known) > 500:
            _known.clear()
        _known[host] = now, (near := any(map(_near, _addresses(host))))
    return near


def _addresses(host: str) -> list[str]:
    try:
        return [str(a[4][0]).split("%")[0] for a in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)]
    except (OSError, UnicodeError):     # 查不到：讓連線自己去失敗，原因才會對
        return []


def _near(ip: str) -> bool:
    a = ip_address(ip)
    a = getattr(a, "ipv4_mapped", None) or a
    return any(a in n for n in _INSIDE if n.version == a.version)
