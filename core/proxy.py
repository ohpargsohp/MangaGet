"""
proxy.py — 代理：清單、哪個網站走哪一條、壞了是誰的問題

  Proxy        一個代理（名稱、種類、位址、帳密）
  Route        一條出去的路：跟著系統、直接連、或走某個代理
  ProxyBook    清單和選擇。整體選一次；每個網站可以另外選，沒選就跟整體。選的是一串順序，怎麼換看 failover.py
  parse_many   一次匯入很多個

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
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from urllib.parse import quote, unquote, urlsplit
from urllib.request import getproxies

import certifi
import requests
import socks
import yaml

from . import net, secret
from .failover import ALL, Chain, Node
from .i18n import tr

KINDS = {"http": "HTTP", "socks5": "SOCKS5"}
SYSTEM, NONE, SAME, OWN = "system", "none", "same", "own"       # 跟著系統、直接連、跟整體一樣、照順序用清單裡的
MOST = 50                                           # 清單最多幾個：有人會整份公開清單貼進來
GITHUB = "github"                                   # 檢查新版和更新，當成一個「網站」來選
NEUTRAL = (("www.microsoft.com", 443), ("github.com", 443), ("1.1.1.1", 443))      # 用來看代理通不通：一個通就算通


class ProxyTrouble(Exception):
    """是代理的問題，不是網站的。auth：帳號或密碼不行，等也沒有用；其中 long 是太長，根本送不出去。"""

    def __init__(self, name: str, auth: bool = False, long: bool = False):
        self.name, self.auth, self.long = name, auth or long, long
        super().__init__(tr("代理「{name}」的帳號或密碼太長，最多 127 個英數字" if long else
                            "代理「{name}」說帳號或密碼不對" if auth else "代理「{name}」沒反應", name=name))


def too_long(kind: str, user: str, password: str) -> bool:
    """SOCKS5 的帳號或密碼超過 127 個位元組時，PySocks 1.7.1 會把長度寫錯，代理就一直等不到後面的字。"""
    return kind == "socks5" and bool(user and password) and max(len(x.encode()) for x in (user, password)) > 127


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

    def url(self) -> str:
        """socks5h：網址由代理去查。自己查的話，在有些地方查到的是假的。"""
        who = f"{self._sent(self.user)}:{self._sent(self.password)}@" if self.user else ""
        host = f"[{self.host}]" if ":" in self.host else self.host
        return f"{'socks5h' if self.kind == 'socks5' else self.kind}://{who}{host}:{self.port}"

    def _sent(self, text: str) -> str:
        """帳密放進網址的樣子。requests 只會用 latin-1 送 HTTP 代理的帳密，中文會出錯：先換成同樣位元組的字，送出去剛好是 UTF-8。"""
        return quote(text.encode().decode("latin-1") if self.kind == "http" else text, safe="")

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
    if proxy and too_long(proxy.kind, proxy.user, proxy.password):
        raise ProxyTrouble(proxy.name, long=True)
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

    def __init__(self, proxy: Proxy | None = None, direct: bool = False, node: Node | None = None):
        self.proxy, self.direct = proxy, direct
        self.chain: Chain | None = None                 # 排在哪一串順序裡
        self.node = node or Node()

    @property
    def own(self) -> bool:
        return self.proxy is not None

    def args(self) -> dict:
        """給 requests 的參數。跟著系統的什麼都不給，requests 自己會看。"""
        if self.proxy:
            return {"proxies": dict.fromkeys(("http", "https"), self.proxy.url())}
        return {"proxies": {"http": "", "https": ""}} if self.direct else {}        # 空字串：有設系統代理也不要用

    def ready(self) -> None:
        """連出去之前就知道不會成的，直接說原因，不要等到逾時。"""
        if (p := self.proxy) and too_long(p.kind, p.user, p.password):
            raise ProxyTrouble(p.name, long=True)

    def blame(self, exc: Exception) -> ProxyTrouble | None:
        """這個失敗是代理的問題嗎？不是、或還看不出來，就回 None。"""
        name = self.proxy.name if self.proxy else tr("Windows 設定的代理")
        for e in _inside(exc):
            if isinstance(e, ProxyTrouble):
                return e
        if says := _socks_says(exc):
            if (p := self.proxy or (None if self.direct else system_proxy())) and says != "site" and too_long(p.kind, p.user, p.password):
                return ProxyTrouble(name, long=True)
            return None if says == "site" else ProxyTrouble(name, auth=says == "auth")
        if isinstance(exc, requests.exceptions.ProxyError):
            code = re.search(r"Tunnel connection failed: (\d{3})", str(exc))
            if code is None or code.group(1) == "407":
                return ProxyTrouble(name, auth=code is not None)
        return None

    def safe(self, exc: Exception) -> Exception:
        """
        錯誤訊息裡有代理的位址或密碼的話，換成一句不含這些的，種類不變。會寫進日誌、也會告訴 AI。
        真的會發生：http:// 的網址走 HTTP 代理，等太久的時候，requests 寫的是代理的位址，不是網站的。
        """
        p = self.proxy or (None if self.direct else system_proxy())
        text = str(exc).lower()
        if p is None or not any(x and x.lower() in text for x in (p.host, p.password, quote(p.password, safe=""), p._sent(p.password))):
            return exc
        said = tr("經過代理「{name}」時，等太久沒有回應" if isinstance(exc, requests.Timeout) or "timed out" in text else
                  "經過代理「{name}」時，連線出錯", name=p.name)
        if isinstance(exc, requests.RequestException):
            try:
                return type(exc)(said, response=exc.response, request=exc.request)
            except TypeError:
                pass
        return requests.ConnectionError(said)

    def heard(self, resp: requests.Response) -> None:
        """http:// 的網址沒有隧道，代理說帳密不對時會像網頁一樣回來，要在這裡認出來。"""
        if resp.status_code == 407:
            raise ProxyTrouble(self.proxy.name if self.proxy else tr("Windows 設定的代理"), auth=True)

    def dial(self, host: str, port: int, timeout: float = 8.0, tls: bool = True) -> float:
        return dial(self.proxy or (None if self.direct else system_proxy()), host, port, timeout, tls)

    def check(self) -> str:
        """這條路現在怎麼樣："ok"、"auth" 代理說帳密不對、"long" 帳密太長、"dead" 不通。"""
        for host, port in NEUTRAL:
            try:
                self.dial(host, port, net.TIMEOUT, tls=self.own)
                return "ok"
            except ProxyTrouble as exc:
                return "long" if exc.long else "auth" if exc.auth else "dead"       # 代理自己沒反應，換個地方連也一樣
            except (OSError, ValueError):
                continue
        return "dead"

    def online(self) -> bool:
        """沒有另外設代理的，跟平常一樣看自己的網路。"""
        if not self.own and (not self.direct or net.proxy() is None):
            return net.online()
        state = self.node.check(self, net.FRESH)
        if state != "ok" and self.chain:
            self.chain.trouble(self)
        return state != "dead"                  # 帳密不對不算斷線：等下去不會好，要讓使用者知道

    def settle(self, cancel: threading.Event) -> bool:
        """這條路出了問題：有排下一個的話查清楚，換過去了回 True。沒有的馬上回 False。"""
        return self.chain is not None and self.chain.settle(self, cancel)

    @property
    def hopeless(self) -> bool:
        """排好的全部都查過是壞的。"""
        return self.chain is not None and self.chain.all_down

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
    settings.json 的 "proxy"：
      list     [{id, name, kind, host, port, user, password}]
      order    {"" 或網站: [id, …]}，第一個是主要的，後面照順序備援
      all      整體："system"、"none"，或 order[""] 的第一個
      sites    {網站: "none"，或 order[網站] 的第一個}；沒列的就是跟整體一樣
      tuned    {網站: [id, …]}，自動調整過的順序，蓋在上面那份前面；使用者排的不改掉，關掉自動調整就回到他排的
    all、sites 和每個代理的 backup 是 v50 以前的寫法，照樣一起寫：更新失敗退回舊版時，它才讀得懂，不會變成直接連。
    只有主執行緒會改；背景執行緒只呼叫 route()，它讀的是整份換掉的字典，不會讀到改一半的。
    """

    def __init__(self, saved=None, tell: Callable[[str, list[str]], None] = lambda *_: None):
        """tell(發生什麼, 代理的名稱)：failover 的 NEXT、BACK、ALL。從背景執行緒呼叫。"""
        self._tell, self._stop = tell, threading.Event()
        self._nodes: dict[str, tuple[Proxy, Node]] = {}
        self._told: dict[tuple, float] = {}             # 全部都壞：好幾個網站的順序一樣時，只說一次
        self.list: list[Proxy] = []
        saved = saved if isinstance(saved, dict) else {}
        backup = {}
        for r in saved.get("list") if isinstance(saved.get("list"), list) else []:
            if p := _read(r):
                self.list.append(p)
                backup[p.id] = r.get("backup")
        self.load_choices(saved, backup)

    def load_choices(self, saved: dict, backup: dict | None = None) -> None:
        """讀回各站的選擇。也用來復原（choices() 給的）。"""
        ids = {p.id for p in self.list}
        order = saved.get("order") if isinstance(saved.get("order"), dict) else {}
        sites = saved.get("sites") if isinstance(saved.get("sites"), dict) else {}
        self.all, self.sites, self.order = SYSTEM, {}, {}
        for key, value in {"": saved.get("all"), **sites}.items():
            if not isinstance(value, str) or value not in {NONE, *ids}:
                continue
            if value != NONE:
                line = order.get(key) if isinstance(order.get(key), list) else []
                line = [i for i in dict.fromkeys(x for x in line if isinstance(x, str)) if i in ids]
                if line[:1] != [value]:         # v50 以前的，或退回舊版時改過：一主一備
                    line = [i for i in dict.fromkeys((value, (backup or {}).get(value))) if i in ids]
                self.order[str(key)] = line
            if key:
                self.sites[str(key)] = value
            else:
                self.all = value
        tuned = saved.get("tuned") if isinstance(saved.get("tuned"), dict) else {}
        self.tuned = {str(k): [i for i in v if isinstance(i, str)] for k, v in tuned.items() if isinstance(v, list)}
        self._refresh()

    def choices(self) -> dict:
        return {"all": self.all, "sites": dict(self.sites), "order": {k: list(v) for k, v in self.order.items()},
                "tuned": {k: list(v) for k, v in self.tuned.items()}}

    def _refresh(self) -> None:
        old, self._nodes = self._nodes, {}
        for p in self.list:                     # 沒改到的留著，才不會改別的東西時，忘了哪一個壞了
            kept = old.get(p.id)
            self._nodes[p.id] = kept if kept and kept[0] == p else (p, Node())
        fixed = {SYSTEM: FOLLOW, NONE: DIRECT}
        self.tuned = {k: v for k, v in self.tuned.items() if self.using(k)}             # 改成不用代理的，就不用留了
        ways = {"": self.all, **dict.fromkeys(self.tuned, OWN), **self.sites}
        self._routes = {k: fixed.get(v) or Chain([Route(self._nodes[i][0], node=self._nodes[i][1]) for i in self.using(k)], self._said, self._stop)
                        for k, v in ways.items()}

    def _said(self, chain: Chain, what: str, route: Route) -> None:
        if chain not in self._routes.values():          # 已經被改掉的就不用說了
            return
        if what != ALL:
            self._told.clear()
            return self._tell(what, [route.proxy.name])
        line, now = tuple(r.proxy.id for r in chain.routes), time.monotonic()
        if now - self._told.get(line, -1e9) > 600:
            self._told[line] = now
            self._tell(what, [r.proxy.name for r in chain.routes])
        return None

    def close(self) -> None:
        self._stop.set()

    def dump(self) -> dict:
        second = {}
        for line in self.order.values():
            if len(line) > 1:
                second.setdefault(line[0], line[1])
        return {"list": [{"id": p.id, "name": p.name, "kind": p.kind, "host": p.host, "port": p.port, "user": p.user, "password": p.locked,
                          **({"backup": second[p.id]} if p.id in second else {})}
                         for p in self.list], **self.choices()}

    # ---------- 查 ----------
    def route(self, key: str = "") -> Route:
        """現在該走的路。前面的壞了會換，所以每次都要重問，不能留著用。"""
        routes = self._routes
        way = routes.get(key) or routes[""]
        return way.now() if isinstance(way, Chain) else way

    def get(self, pid: str) -> Proxy | None:
        return next((p for p in self.list if p.id == pid), None)

    def down(self, pid: str) -> bool:
        """查過是壞的，用它的網站先走下一個。"""
        return pid in self._nodes and self._nodes[pid][1].down

    def back(self, pid: str) -> None:
        """使用者要現在就換回來。真的還是壞的話，下一個請求又會換過去。"""
        self._nodes[pid][1].up()

    def choice(self, key: str = "") -> str:
        """SYSTEM、NONE、SAME 或 OWN。"""
        value = self.sites.get(key, SAME) if key else self.all
        return value if value in (SYSTEM, NONE, SAME) else OWN

    def line(self, key: str = "") -> list[str]:
        """這一站自己排的順序（代理的 id），自動調整過的照調整後的；沒有自己排的是空的。"""
        return self.using(key) if key in self.order else []

    def using(self, key: str) -> list[str]:
        """這一站實際用的順序，不管是自己排的還是跟整體一樣；沒有用清單裡的是空的。"""
        base = self.order.get(key) or (self.order.get("", []) if self.choice(key) == SAME else [])
        tuned = [i for i in self.tuned.get(key, ()) if i in base]
        return tuned + [i for i in base if i not in tuned]              # 調整之後才加入的，排在後面

    def used_by(self, pid: str) -> list[tuple[str, int]]:
        """哪些網站自己的順序裡有它、排第幾（從 1 算）；整體是空字串。"""
        return [(k, self.line(k).index(pid) + 1) for k, v in self.order.items() if pid in v]

    # ---------- 改 ----------
    def pick(self, key: str, value: str) -> None:
        """OWN：照順序用清單裡的。還沒排過的話，先抄整體的；整體也沒有，就照清單的順序全部排進去。"""
        if value == OWN:
            return self.arrange(key, self.using(key) or self.line() or [p.id for p in self.list])
        if value not in {SYSTEM if not key else SAME, NONE}:
            raise ValueError(value)
        self.order.pop(key, None)
        self._untune(key)
        if not key:
            self.all = value
        elif value == SAME:
            self.sites.pop(key, None)
        else:
            self.sites[key] = value
        return self._refresh()

    def arrange(self, key: str, line: list[str]) -> None:
        """排這一站的順序。空的不行：那等於沒有選。"""
        line = list(dict.fromkeys(line))
        if not line or any(self.get(i) is None for i in line):
            raise ValueError(line)
        self.order[key] = line
        self._untune(key)
        if key:
            self.sites[key] = line[0]
        else:
            self.all = line[0]
        self._refresh()

    def _untune(self, key: str) -> None:
        """使用者自己動了：照他的。動的是整體時，跟整體一樣的網站也是。"""
        self.tuned = {k: v for k, v in self.tuned.items() if k != key and (key or k in self.order)}

    def tune(self, lines: dict[str, list[str]]) -> None:
        """自動調整的順序，整份換掉。空的就是全部回到使用者排的。"""
        self.tuned = {k: list(v) for k, v in lines.items()}
        self._refresh()

    def put(self, name: str, kind: str, host: str, port: int, user: str = "", password: str | None = None, pid: str = "") -> Proxy:
        """新增，或改掉 pid 那一個。password 是 None：保留原本的。整體是照順序用的話，新的排在最後面當備援。"""
        old = self.get(pid)
        if password is None and old is not None:
            word, locked, lost = old.password, old.locked, old.lost
        else:
            word, locked, lost = password or "", secret.lock(password or ""), False
        p = Proxy(pid or uuid.uuid4().hex[:8], name.strip() or self._free_name(), kind, host.strip(), int(port), user.strip(), word, locked, lost)
        self.list = [p if x.id == pid else x for x in self.list] if old else [*self.list, p]
        if not old and self.order.get(""):
            self.order[""] = [*self.order[""], p.id]
        self._refresh()
        return p

    def _free_name(self) -> str:
        """不能拿位址當名稱：名稱會寫進日誌、給 AI 看。"""
        taken = {p.name for p in self.list}
        return next(t for n in range(len(self.list) + 1, 10_000) if (t := tr("代理 {n}", n=n)) not in taken)

    def add_many(self, items: list[dict]) -> int:
        """匯入（parse_many 給的）。已經有的、超過上限的不加。回傳加了幾個。"""
        n = 0
        for item in self.fresh(items):
            self.put(item.get("name", ""), item["kind"], item["host"], item["port"], item.get("user", ""), item.get("password", ""))
            n += 1
        return n

    def fresh(self, items: list[dict]) -> list[dict]:
        """清單裡還沒有的。只看連到哪、用誰的帳號；名稱不一樣不算新的。"""
        seen, out = {_where(vars(p)) for p in self.list}, []
        for item in items:
            if _where(item) not in seen and len(self.list) + len(out) < MOST:
                seen.add(_where(item))
                out.append(item)
        return out

    def drop(self, pid: str) -> None:
        """從每一站的順序拿掉。那一站只有它的話，改回跟整體一樣；整體只有它的話，改回跟著系統。"""
        tuned = self.tuned
        for key in [k for k, v in self.order.items() if pid in v]:
            if line := [i for i in self.order[key] if i != pid]:
                self.arrange(key, line)
            else:
                self.pick(key, SAME if key else SYSTEM)
        self.tuned = tuned                                      # 使用者沒有動順序，只是少了一個
        self.list = [p for p in self.list if p.id != pid]       # 最後才拿掉：前面每排一站都會重建一次
        self._refresh()


def _where(p: dict) -> tuple:
    return p["kind"], p["host"].lower(), int(p["port"]), p.get("user") or ""


@dataclass
class Import:
    """parse_many 看懂的東西。看不懂的只記第幾行，不留原文：裡面常常有帳號密碼。"""
    items: list[dict] = field(default_factory=list, repr=False)
    bad: list[int] = field(default_factory=list)        # 看不懂的是第幾行
    other: int = 0                                      # 不是 HTTP、SOCKS5 的（vmess、trojan 這類），MangaGet 連不了
    clash: bool = False
    long: int = 0                                       # 帳號或密碼太長，連不了的

    def add(self, item: dict) -> None:
        if too_long(item["kind"], item["user"], item["password"]):
            self.long += 1
        else:
            self.items.append(item)


_OTHER = ("ss", "ssr", "vmess", "vless", "trojan", "hysteria", "hysteria2", "hy2", "tuic", "wireguard", "snell", "socks4", "socks4a", "anytls")


def parse_many(text: str, kind: str = "http") -> Import:
    """
    一行一個：種類://帳號:密碼@位址:埠號、位址:埠號、位址:埠號:帳號:密碼，行尾可以用「# 名稱」。沒寫種類的當成 kind。
    整份是 Clash 的設定檔時，讀它在這台電腦上開的埠號，和裡面 HTTP、SOCKS5 的節點。
    """
    if (got := _clash(text)) is not None:
        return got
    out = Import()
    for n, line in enumerate(text.splitlines(), 1):
        line, name = (re.split(r"(?:^|\s)#", line.strip(), maxsplit=1) + [""])[:2]        # 密碼裡也可能有 #，前面要有空白才算名稱
        line = line.strip()
        if not line:
            continue
        if "://" in line and line.split("://")[0].lower() in _OTHER:
            out.other += 1
            continue
        item = parse(line)
        if not item.get("port"):
            bits = line.split(":")
            item = parse(f"{bits[0]}:{bits[1]}") | {"user": bits[2], "password": ":".join(bits[3:])} if len(bits) >= 4 and "://" not in line else {}
        if not item.get("host") or not item.get("port") or any(c.isspace() for c in line) or ("://" in line and not item.get("kind")):
            out.bad.append(n)
            continue
        out.add({"kind": kind, "user": "", "password": ""} | item | {"name": name.strip()[:30]})
    return out


def _clash(text: str) -> Import | None:
    if not re.search(r"(?m)^(mixed-port|port|socks-port|proxies)\s*:", text):
        return None
    try:
        data = yaml.safe_load(text)
    except (yaml.YAMLError, RecursionError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    out = Import(clash=True)
    here = next(((k, data[f]) for f, k in (("mixed-port", "http"), ("socks-port", "socks5"), ("port", "http")) if _port(data.get(f))), None)
    if here:
        out.items.append({"name": "Clash", "kind": here[0], "host": "127.0.0.1", "port": int(here[1]), "user": "", "password": ""})
    for p in data.get("proxies") if isinstance(data.get("proxies"), list) else []:
        kind = {"http": "http", "socks5": "socks5"}.get(str(p.get("type")).lower()) if isinstance(p, dict) else None
        if not kind or not p.get("server") or not _port(p.get("port")):
            out.other += 1
            continue
        out.add({"name": str(p.get("name") or "")[:30], "kind": kind, "host": str(p["server"]), "port": int(p["port"]),
                 "user": str(p.get("username") or ""), "password": str(p.get("password") or "")})
    return out


def _port(x) -> bool:
    return str(x).isascii() and str(x).isdigit() and 0 < int(x) < 65536


def _read(r) -> Proxy | None:
    try:
        p = Proxy(str(r["id"]), str(r.get("name") or tr("代理")), str(r["kind"]), str(r["host"]), int(r["port"]), str(r.get("user") or ""),
                  locked=str(r.get("password") or ""))
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    if p.kind not in KINDS or not p.host or not 0 < p.port < 65536 or p.id in (SYSTEM, NONE, SAME):
        return None
    word = secret.unlock(p.locked)
    return replace(p, password=word or "", lost=word is None)
