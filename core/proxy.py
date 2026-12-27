"""
proxy.py — 代理：清單、哪個網站走哪一條、壞了是誰的問題

  Proxy        一個代理（名稱、種類、位址、帳密）
  Route        一條出去的路：跟著系統、直接連、或走某個代理
  ProxyBook    清單和選擇。整體選一個；每個網站可以另外選，沒選就跟整體。每個代理可以有一個備用，怎麼換看 failover.py

每個網站的閘門（SiteGate）帶著自己的 Route，網頁、圖片、封面、搜尋都從閘門過，所以同一個網站一定走同一條路。
兩件事不能改：
  代理壞了不會自己改成直接連。使用者設代理是有理由的，偷偷直連等於把他的位址交出去
  網站叫我們等，跟走哪條路無關；換了代理，該等的時間照樣要等（時間記在閘門，不在這裡）
"""

from __future__ import annotations

import base64
import re
import socket
import ssl
import threading
import time
import uuid
from dataclasses import dataclass, field, replace
from typing import Callable
from urllib.parse import quote, unquote, urlsplit
from urllib.request import getproxies

import certifi
import requests
import socks

from . import net, secret
from .failover import Failover
from .i18n import tr

KINDS = {"http": "HTTP", "socks5": "SOCKS5"}
SYSTEM, NONE, SAME = "system", "none", "same"       # 跟著系統、直接連、跟整體一樣
GITHUB = "github"                                   # 檢查新版和更新，當成一個「網站」來選
NEUTRAL = (("www.microsoft.com", 443), ("github.com", 443), ("1.1.1.1", 443))      # 用來看代理通不通：一個通就算通


class ProxyTrouble(Exception):
    """是代理的問題，不是網站的。auth：代理說帳號或密碼不對，等也沒有用。"""

    def __init__(self, name: str, auth: bool = False):
        self.name, self.auth = name, auth
        super().__init__(tr("代理「{name}」說帳號或密碼不對" if auth else "代理「{name}」沒反應", name=name))


@dataclass(frozen=True)
class Proxy:
    id: str
    name: str
    kind: str
    host: str
    port: int
    user: str = ""
    password: str = field(default="", repr=False)       # 不要印出來
    locked: str = field(default="", repr=False)         # 存檔用的樣子
    lost: bool = False                                  # 存過密碼但打不開了（換了電腦），要重填
    backup: str = ""                                    # 壞了改用哪一個（id）；備用的備用不算

    def url(self) -> str:
        """socks5h：網址由代理去查。自己查的話，在有些地方查到的是假的。"""
        who = f"{quote(self.user, safe='')}:{quote(self.password, safe='')}@" if self.user else ""
        host = f"[{self.host}]" if ":" in self.host else self.host
        return f"{'socks5h' if self.kind == 'socks5' else self.kind}://{who}{host}:{self.port}"

    def address(self) -> str:
        return f"{KINDS.get(self.kind, self.kind)}  {self.host}:{self.port}"


def parse(text: str) -> dict:
    """看懂貼上來的「socks5://帳號:密碼@位址:埠號」或「位址:埠號」，回傳認得的那幾項；看不懂回 {}。"""
    text = text.strip()
    try:
        u = urlsplit(text if "://" in text else f"//{text}")
        out = {"kind": {"http": "http", "https": "http", "socks5": "socks5", "socks5h": "socks5", "socks": "socks5"}.get(u.scheme, ""),
               "host": u.hostname or "", "port": u.port or 0, "user": unquote(u.username or ""), "password": unquote(u.password or "")}
    except ValueError:
        return {}
    return {k: v for k, v in out.items() if v}


def system_proxy() -> Proxy | None:
    """Windows（或環境變數）設定的代理。"""
    try:
        got = getproxies()
    except (OSError, ValueError):
        return None
    found = parse(got.get("https") or got.get("http") or got.get("all") or "")
    if not found.get("host"):
        return None
    kind = found.get("kind") or "http"
    return Proxy(SYSTEM, tr("Windows 設定的代理"), kind, found["host"], found.get("port") or (1080 if kind == "socks5" else 80),
                 found.get("user", ""), found.get("password", ""))


# ---------- 真的連連看 ----------
def dial(proxy: Proxy | None, host: str, port: int, timeout: float = 8.0, tls: bool = True) -> float:
    """
    照這條路連到 host，回傳花了幾秒；連不到丟例外。不讀任何一頁。
    要做到 TLS 握手才算通：很多代理程式不管連不連得到都先回「好了」，只看這句會被騙。
    """
    start = time.monotonic()
    if proxy is None:
        s = socket.create_connection((host, port), timeout)
    elif proxy.kind == "socks5":
        try:
            s = socks.create_connection((host, port), timeout, proxy_type=socks.SOCKS5, proxy_addr=proxy.host, proxy_port=proxy.port,
                                        proxy_rdns=True, proxy_username=proxy.user or None, proxy_password=proxy.password or None)
        except socks.ProxyError as exc:
            says = _socks_says(exc)
            if says == "site":
                raise OSError(str(exc)) from None
            raise ProxyTrouble(proxy.name, auth=says == "auth") from None
    else:
        s = _tunnel(proxy, host, port, timeout)
    try:
        if tls:
            s = ssl.create_default_context(cafile=certifi.where()).wrap_socket(s, server_hostname=host)
        return time.monotonic() - start
    finally:
        s.close()


def _tunnel(proxy: Proxy, host: str, port: int, timeout: float) -> socket.socket:
    try:
        s = socket.create_connection((proxy.host, proxy.port), timeout)
    except OSError as exc:
        raise ProxyTrouble(proxy.name) from exc
    try:
        who = base64.b64encode(f"{proxy.user}:{proxy.password}".encode()).decode() if proxy.user else ""
        s.sendall((f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n" + (f"Proxy-Authorization: Basic {who}\r\n" if who else "") + "\r\n").encode())
        got = b""
        while b"\r\n\r\n" not in got:
            part = s.recv(1)                # 一次一個字：多讀了，後面的 TLS 就接不上
            if not part or len(got) > 16384:
                raise ProxyTrouble(proxy.name)
            got += part
        code = int((re.match(rb"HTTP/\d\.\d (\d{3})", got) or [0, 0])[1])
        if code == 407:
            raise ProxyTrouble(proxy.name, auth=True)
        if not code:
            raise ProxyTrouble(proxy.name)
        if code != 200:
            raise OSError(f"proxy answered {code}")
        return s
    except TimeoutError as exc:
        s.close()
        raise ProxyTrouble(proxy.name) from exc
    except BaseException:
        s.close()
        raise


def _inside(exc: BaseException):
    """例外裡面包著的例外，一層一層拿出來。"""
    seen, todo = set(), [exc]
    while todo:
        e = todo.pop()
        if id(e) in seen:
            continue
        seen.add(id(e))
        yield e
        todo += [x for x in (*e.args, getattr(e, "reason", None), e.__cause__, e.__context__) if isinstance(x, BaseException)]


def _socks_says(exc: BaseException) -> str:
    """SOCKS 的失敗是哪一種："auth" 帳密不對、"site" 代理好好的，是它連不到那個網站、"dead" 代理沒反應、"" 不是 SOCKS 的事。"""
    kinds = [type(e) for e in _inside(exc) if isinstance(e, socks.ProxyError)]      # 真正的原因包在 GeneralProxyError 裡面，要全部看過
    for kind, says in ((socks.SOCKS5AuthError, "auth"), (socks.SOCKS5Error, "site"), (socks.ProxyError, "dead")):
        if any(issubclass(k, kind) for k in kinds):
            return says
    return ""


# ---------- 走哪條路 ----------
class Route:
    """一條出去的路。proxy 是 None 時，direct 分「直接連」和「跟著系統」。"""

    def __init__(self, proxy: Proxy | None = None, direct: bool = False):
        self.proxy, self.direct = proxy, direct
        self.pair: Failover | None = None               # 有備用的話
        self._lock, self._last = threading.Lock(), (0.0, True)

    @property
    def own(self) -> bool:
        return self.proxy is not None

    def args(self) -> dict:
        """給 requests 的參數。跟著系統的什麼都不給，requests 自己會看。"""
        if self.proxy:
            return {"proxies": dict.fromkeys(("http", "https"), self.proxy.url())}
        return {"proxies": {"http": "", "https": ""}} if self.direct else {}        # 空字串：有設系統代理也不要用

    def blame(self, exc: Exception) -> ProxyTrouble | None:
        """這個失敗是代理的問題嗎？不是、或還看不出來，就回 None。"""
        name = self.proxy.name if self.proxy else tr("Windows 設定的代理")
        for e in _inside(exc):
            if isinstance(e, ProxyTrouble):
                return e
        if says := _socks_says(exc):
            return None if says == "site" else ProxyTrouble(name, auth=says == "auth")
        if isinstance(exc, requests.exceptions.ProxyError):
            code = re.search(r"Tunnel connection failed: (\d{3})", str(exc))
            if code is None or code.group(1) == "407":
                return ProxyTrouble(name, auth=code is not None)
        return None

    def heard(self, resp: requests.Response) -> None:
        """http:// 的網址沒有隧道，代理說帳密不對時會像網頁一樣回來，要在這裡認出來。"""
        if resp.status_code == 407:
            raise ProxyTrouble(self.proxy.name if self.proxy else tr("Windows 設定的代理"), auth=True)

    def dial(self, host: str, port: int, timeout: float = 8.0, tls: bool = True) -> float:
        return dial(self.proxy or (None if self.direct else system_proxy()), host, port, timeout, tls)

    def check(self) -> str:
        """這條路現在怎麼樣："ok"、"auth" 代理說帳密不對、"dead" 不通。"""
        for host, port in NEUTRAL:
            try:
                self.dial(host, port, net.TIMEOUT, tls=self.own)
                return "ok"
            except ProxyTrouble as exc:
                return "auth" if exc.auth else "dead"       # 代理自己沒反應，換個地方連也一樣
            except (OSError, ValueError):
                continue
        return "dead"

    def online(self) -> bool:
        """沒有另外設代理的，跟平常一樣看自己的網路。"""
        if not self.own and (not self.direct or net.proxy() is None):
            return net.online()
        with self._lock:
            if not 0 <= time.monotonic() - self._last[0] < net.FRESH:
                state = self.check()
                self._last = (time.monotonic(), state != "dead")        # 帳密不對不算斷線：等下去不會好，要讓使用者知道
                if state != "ok" and self.pair:
                    self.pair.trouble(self)
            return self._last[1]

    def settle(self, cancel: threading.Event) -> bool:
        """這條路出了問題：有備用的話查清楚，換過去了回 True。沒有備用馬上回 False。"""
        return self.pair is not None and self.pair.settle(self, cancel)

    def same(self, other: Route) -> bool:
        """是不是同一條路。改過設定之後，同一個代理也會是新的物件，不能用 is 比。"""
        return (self.proxy, self.direct) == (other.proxy, other.direct)

    def wait_back(self, cancel: threading.Event, now: Callable[[], Route]) -> bool:
        """等它通。now() 是現在該走的路：等的時候使用者（或備用代理）可能換了路，換了就不用再等這一條。cancel 設定了回 False。"""
        if not self.own and (not self.direct or net.proxy() is None):
            return net.wait_back(cancel, moved=lambda: not self.same(now()))
        while not cancel.wait(net.AGAIN):
            if not self.same(now()) or self.online():
                return True
        return False


FOLLOW, DIRECT = Route(), Route(direct=True)


class ProxyBook:
    """
    settings.json 的 "proxy"：{"list": [{id, name, kind, host, port, user, password, backup}], "all": 選擇, "sites": {網站: 選擇}}
    選擇是 "system"、"none" 或代理的 id；網站沒列的就是跟整體一樣。
    只有主執行緒會改；背景執行緒只呼叫 route()，它讀的是整份換掉的字典，不會讀到改一半的。
    """

    def __init__(self, saved=None, tell: Callable[[Failover, str], None] = lambda *_: None):
        """tell(哪一對, 發生什麼)：換到備用、換回來、兩個都壞。從背景執行緒呼叫。"""
        self._tell, self._stop, self._pairs = tell, threading.Event(), {}
        saved = saved if isinstance(saved, dict) else {}
        self.list: list[Proxy] = []
        for r in saved.get("list") if isinstance(saved.get("list"), list) else []:
            if p := _read(r):
                self.list.append(p)
        ids = {p.id for p in self.list}
        self.list = [p if p.backup in ids - {p.id} else replace(p, backup="") for p in self.list]
        self.all = saved.get("all") if saved.get("all") in {NONE, *ids} else SYSTEM
        sites = saved.get("sites") if isinstance(saved.get("sites"), dict) else {}
        self.sites: dict[str, str] = {str(k): v for k, v in sites.items() if isinstance(v, str) and v in {NONE, *ids}}
        self._refresh()

    def _refresh(self) -> None:
        old, self._pairs = self._pairs, {}
        for p in self.list:
            if spare := self.get(p.backup):
                pair = old.get(p.id)            # 沒改到的留著，才不會改別的東西時，忘了現在在用備用的
                if pair is None or (pair.main.proxy, pair.spare.proxy) != (p, spare):
                    pair = Failover(Route(p), Route(spare), self._said, self._stop)
                self._pairs[p.id] = pair
        by_id = {SYSTEM: FOLLOW, NONE: DIRECT} | {p.id: self._pairs.get(p.id) or Route(p) for p in self.list}
        self._routes = {"": by_id[self.all]} | {k: by_id[v] for k, v in self.sites.items()}

    def _said(self, pair: Failover, what: str) -> None:
        if pair in self._pairs.values():        # 已經被改掉的就不用說了
            self._tell(pair, what)

    def close(self) -> None:
        self._stop.set()

    def dump(self) -> dict:
        return {"list": [{"id": p.id, "name": p.name, "kind": p.kind, "host": p.host, "port": p.port, "user": p.user, "password": p.locked,
                          **({"backup": p.backup} if p.backup else {})}
                         for p in self.list], "all": self.all, "sites": dict(self.sites)}

    # ---------- 查 ----------
    def route(self, key: str = "") -> Route:
        """現在該走的路。有備用的每次都要重問，不能留著用。"""
        routes = self._routes
        way = routes.get(key) or routes[""]
        return way.now() if isinstance(way, Failover) else way

    def pair(self, pid: str) -> Failover | None:
        return self._pairs.get(pid)

    def get(self, pid: str) -> Proxy | None:
        return next((p for p in self.list if p.id == pid), None)

    def choice(self, key: str = "") -> str:
        return self.sites.get(key, SAME) if key else self.all

    def used_by(self, pid: str) -> list[str]:
        """哪些網站另外選了它；整體選的是空字串。"""
        return ([""] if self.all == pid else []) + [k for k, v in self.sites.items() if v == pid]

    # ---------- 改 ----------
    def pick(self, key: str, value: str) -> None:
        if value not in {SYSTEM if not key else SAME, NONE, *(p.id for p in self.list)}:
            raise ValueError(value)
        if not key:
            self.all = value
        elif value == SAME:
            self.sites.pop(key, None)
        else:
            self.sites[key] = value
        self._refresh()

    def put(self, name: str, kind: str, host: str, port: int, user: str = "", password: str | None = None, pid: str = "",
            backup: str | None = None) -> Proxy:
        """新增，或改掉 pid 那一個。password、backup 是 None：保留原本的。"""
        old = self.get(pid)
        if password is None and old is not None:
            word, locked, lost = old.password, old.locked, old.lost
        else:
            word, locked, lost = password or "", secret.lock(password or ""), False
        p = Proxy(pid or uuid.uuid4().hex[:8], name.strip() or tr("代理 {n}", n=len(self.list) + 1), kind, host.strip(), int(port), user.strip(), word, locked, lost,
                  (old.backup if old else "") if backup is None else backup if backup != pid and self.get(backup) else "")
        self.list = [p if x.id == pid else x for x in self.list] if old else [*self.list, p]
        self._refresh()
        return p

    def drop(self, pid: str) -> None:
        """用它的網站改回跟整體一樣；整體用它的話，改回跟著系統。"""
        self.list = [replace(p, backup="") if p.backup == pid else p for p in self.list if p.id != pid]
        self.sites = {k: v for k, v in self.sites.items() if v != pid}
        if self.all == pid:
            self.all = SYSTEM
        self._refresh()


def _read(r) -> Proxy | None:
    try:
        p = Proxy(str(r["id"]), str(r.get("name") or tr("代理")), str(r["kind"]), str(r["host"]), int(r["port"]), str(r.get("user") or ""),
                  locked=str(r.get("password") or ""), backup=str(r.get("backup") or ""))
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    if p.kind not in KINDS or not p.host or not 0 < p.port < 65536 or p.id in (SYSTEM, NONE, SAME):
        return None
    word = secret.unlock(p.locked)
    return replace(p, password=word or "", lost=word is None)
