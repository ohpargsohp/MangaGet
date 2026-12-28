"""
http_gateway.py — HTTP 出口政策的單一控制點（Single Point of Policy）

UA / Accept-Language / timeout / retry 全部收斂於此，任何抓取路徑一律向此取設定，
避免政策分散導致漂移（同一個設定要改兩處才生效）。

站台級設定可覆寫全域預設（由 SiteConfig.http 傳入 overrides）。
"""

from __future__ import annotations

import hashlib
import random
import re
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from typing import TypeVar

import requests

from .i18n import tr
from .image_check import HEAD, TAIL, looks_cut_off, looks_like_image
from .outside import points_inside
from .proxy import FOLLOW, Route

T = TypeVar("T")


@dataclass
class HttpPolicy:
    user_agent: str = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    )
    accept_language: str = "zh-TW,zh;q=0.8,en-US;q=0.6,en;q=0.4"
    timeout: float = 30.0
    max_retry: int = 3
    backoff_base: float = 2.0
    extra_headers: dict = field(default_factory=dict)

    def merged(self, overrides: dict | None) -> HttpPolicy:
        """以站台級設定覆寫全域預設，回傳新的 policy（不改動原物件）。"""
        if not overrides:
            return self
        data = {
            "user_agent": overrides.get("user_agent", self.user_agent),
            "accept_language": overrides.get("accept_language", self.accept_language),
            "timeout": float(overrides.get("timeout", self.timeout)),
            "max_retry": int(overrides.get("max_retry", self.max_retry)),
            "backoff_base": float(overrides.get("backoff_base", self.backoff_base)),
            "extra_headers": {**self.extra_headers, **overrides.get("extra_headers", {})},
        }
        return HttpPolicy(**data)


class Cancelled(Exception):
    """使用者按了停止或關閉程式，不要再重試。"""


class SiteSays(OSError):
    """網站這次沒有好好回答，內容是我們自己寫的一句話，可以給使用者和 AI 看。plugin 用這個，不要直接用 OSError。"""


class Refused(SiteSays):
    """是我們自己不要的（太大、指向使用者的區網），再試也一樣。"""


class SiteBusy(Exception):
    """網站要求等很久（超過 MAX_HOLD），這次先不下載了。"""


WAIT_QUIETLY = 5.0      # 使用者正等著看結果時，網站要求暫停這麼多秒以內就默默等，更久就直接說
PAGE_LIMIT = 20 * 1024 * 1024       # 一個網頁最多讀這麼多。平常是幾十 KB；網站亂給的話，不能把記憶體吃光
IMAGE_LIMIT = 100 * 1024 * 1024     # 一張圖最多這麼大。平常幾百 KB
MAX_HOLD = 300.0        # 網站要求等超過這麼多秒，就不在原地等，直接停下任務告訴使用者


class SiteGate:
    """
    一個網站共用一個閘門：不管同時下載幾部漫畫，請求都從這裡過。

    limit(kind)   這個網站同時最多幾個請求；kind 是 "page"（網頁、查網址）或 "image"。每次都重問，改設定馬上生效
    interval()    兩次讀網頁至少隔幾秒，有的網站會在 robots.txt 規定；圖片和 "part" 不算
    hold(秒)      整個網站暫停；已經送出的讓它跑完，新的一律等到時間到
    trouble()     記一次「網站有狀況」（一直失敗、403、429、5xx），下載管理器用來判斷要不要停
    streak        連續幾話因為網站有狀況而失敗，同一個網站的任務共用
    route()       這個網站走哪條路（proxy.py）；每次都重問，改設定馬上生效。換了路，該等的時間照樣要等
    """

    def __init__(self, limit: Callable[[str], int], interval: Callable[[], float] = lambda: 0.0,
                 route: Callable[[], Route] = lambda: FOLLOW):
        self._limit, self._interval, self.route = limit, interval, route
        self._next_page = 0.0       # 什麼時候可以再讀一頁
        self._cv = threading.Condition()
        self._busy = {"page": 0, "image": 0}
        self._until = 0.0           # 暫停到什麼時候
        self._told_until = 0.0      # 其中網站明講的部分
        self._paused = 0.0          # 一共要求暫停幾秒（含還沒等完的）
        self.troubles = 0
        self.streak = 0
        self.refused = 0.0          # 上次喊忙（429、503）或擋我們（403）是什麼時候，time.time()。代理那邊要看

    @contextmanager
    def slot(self, kind: str, cancel: threading.Event):
        """kind："page"、"image"，或 "part"：跟剛才那一頁是一起的（瀏覽器打開那頁時也會自己去拿），不用再隔。"""
        count = "image" if kind == "image" else "page"
        with self._cv:
            while True:
                if cancel.is_set():
                    raise Cancelled
                left = self._until - time.monotonic()
                if left > MAX_HOLD:
                    raise SiteBusy(tr("網站要求等 {n} 分鐘", n=int(left // 60) + 1))
                if kind == "page":
                    left = max(left, self._next_page - time.monotonic())
                if left <= 0 and self._busy[count] < max(1, self._limit(count)):
                    break
                self._cv.wait(min(0.2, left) if left > 0 else 0.2)     # 短短醒來一次，按停止才會馬上停
            self._busy[count] += 1
            if kind == "page":
                self._next_page = time.monotonic() + self._interval()
        try:
            yield
        finally:
            with self._cv:
                self._busy[count] -= 1
                self._cv.notify_all()

    def hold(self, seconds: float, told: bool = False) -> bool:
        """
        told：秒數是網站說的，不是我們估的。
        回傳是否真的延長了（好幾條執行緒同時被擋時，只有第一條需要寫日誌）。
        """
        with self._cv:
            until = time.monotonic() + seconds
            if told:
                self._told_until = max(self._told_until, until)
            longer = until > self._until + 1
            self._paused += max(0.0, until - max(self._until, time.monotonic()))
            self._until = max(self._until, until)
            return longer

    def hold_left(self) -> float:
        return max(0.0, self._until - time.monotonic())

    def paused(self) -> float:
        """到現在為止，整個網站一共停了幾秒。"""
        with self._cv:
            return self._paused - self.hold_left()

    def page_wait(self) -> float:
        """要再等幾秒才能讀下一頁（網站規定的間隔）。"""
        return max(0.0, self._next_page - time.monotonic())

    def refuse_if_busy(self) -> None:
        """使用者正盯著畫面等的動作（讀章節、搜尋）先問這個：要等很久就丟 SiteBusy，不要讓人乾等。"""
        if (left := self.hold_left()) > WAIT_QUIETLY:
            raise SiteBusy(tr("網站忙線，請我們等一下。約 {n} 秒後再試。", n=round(left)))

    def fresh_start(self) -> None:
        """使用者重新開始下載：之前的失敗不算，自己估的暫停也取消；網站明講的時間仍然要等。"""
        with self._cv:
            self.streak = 0
            left = self.hold_left()
            self._until = self._told_until
            self._paused -= left - self.hold_left()         # 取消掉的不算

    def trouble(self) -> None:
        with self._cv:
            self.troubles += 1

    def refuse(self) -> None:
        """網站擋我們（403）。"""
        self.refused = time.time()
        self.trouble()


def retry_after(resp) -> float | None:
    """網站說的「請等多久」（Retry-After），可能是秒數或日期；沒說或看不懂回 None。"""
    value = (resp.headers.get("Retry-After") or "").strip()
    if value.isdigit():
        return float(value)
    try:
        return max(0.0, parsedate_to_datetime(value).timestamp() - time.time()) if value else None
    except (TypeError, ValueError):
        return None


def _fits(size: int, limit: int) -> None:
    if size > limit:
        raise Refused(tr("圖片太大，不抓了（上限 {n} MB）" if limit == IMAGE_LIMIT else "網頁太大，不讀了（上限 {n} MB）", n=limit >> 20))


def _promised(resp: requests.Response) -> int:
    """網站說有多大；沒說是 0。"""
    said = resp.headers.get("Content-Length", "")
    return int(said) if re.fullmatch(r"[0-9]{1,18}", said) else 0


def _read(resp: requests.Response, limit: int) -> None:
    """把內容讀進記憶體，超過 limit 就停。讀完 resp.content、resp.text、resp.json() 都照常能用。"""
    parts, size = [], 0
    try:
        _fits(_promised(resp), limit)
        for part in resp.iter_content(65536):
            size += len(part)
            _fits(size, limit)
            parts.append(part)
    except Refused:
        resp.close()
        raise
    resp._content = b"".join(parts)


class _Adapter(requests.adapters.HTTPAdapter):
    """真的要連出去的那一刻。轉址的每一站都會經過這裡，所以查網址指向哪裡放在這裡才擋得住。"""
    home = ""               # 這次的網址是從哪一頁來的

    def send(self, request, stream=False, timeout=None, verify=True, cert=None, proxies=None):
        direct = not requests.utils.select_proxy(request.url, proxies)
        if host := points_inside(request.url, self.home, look_up=direct):
            raise Refused(tr("網站給的網址指向你自己的電腦或區域網路，不連過去：{host}", host=host))
        resp = super().send(request, stream, timeout, verify, cert, proxies)
        if resp.is_redirect:                # requests 會先把這一站的內容讀完才走下一站
            _read(resp, PAGE_LIMIT)
        return resp


class HttpGateway:
    """所有 HTTP 請求的統一出口。持有一個 requests.Session 以復用連線。"""

    # 只對這些狀態碼重試（暫時性）；403/404 是確定性拒絕，重試只會招致封鎖。
    RETRYABLE_STATUS = {500, 502, 503, 504, 429}

    def __init__(self, policy: HttpPolicy | None = None, logger: Callable[[str], None] | None = None,
                 cancel: threading.Event | None = None, gate: SiteGate | None = None, route: Callable[[], Route] | None = None):
        """
        gate：這個網站的閘門（總上限、暫停、走哪條路）；沒給就不限制，例如問 GitHub 有沒有新版。
        route：沒有閘門的走哪條路。

        cancel：設定後，等待重試中的請求會立刻放棄，也不再發新的請求（丟 Cancelled）。

        logger 契約（重要）：它會從「背景下載執行緒」被呼叫（重試訊息、plugin 的 gw.log），
        所以傳進來的函式必須是執行緒安全的——絕對不可以直接操作任何 Qt 元件。
        GUI 端的 MainWindow._log 已改為「寫檔 + 透過 QueuedConnection 交給主執行緒顯示」。
        """
        self.policy = policy or HttpPolicy()
        self.log = logger or (lambda msg: None)
        self.cancel = cancel or threading.Event()
        self.gate = gate
        self.route = gate.route if gate else route or (lambda: FOLLOW)
        # 同時查詢數（給 plugin 的 map 用），由下載管理器依各站設定填入；1 = 一次一個
        self.lookup_workers = 1
        self.lookup_limit = 99      # slow_down 之後的上限；下載管理器每話套用設定時會遵守
        self._helpers: list[HttpGateway] = []
        self._retries = 0
        self._new_session()

    def _new_session(self) -> None:
        self.session = requests.Session()
        # 限制連線池大小：大量連續下載時，避免 urllib3 連線池無限累積佔用記憶體。
        # pool_maxsize 控制每個 host 保留的連線數；block=False 讓多出的連線用完即棄。
        self._adapter = _Adapter(pool_connections=8, pool_maxsize=8, max_retries=0, pool_block=False)
        self.session.mount("http://", self._adapter)
        self.session.mount("https://", self._adapter)

    def map(self, fn: Callable[[HttpGateway, object], T], items) -> list[T]:
        """
        同時對每個 item 執行 fn(gw, item)，結果依原順序回傳。plugin 要一次查很多頁時用這個，
        不要自己開執行緒：requests.Session 不能跨執行緒共用，這裡會給每條執行緒獨立的連線，
        並帶上目前的 cookie。同時幾個由 lookup_workers 決定。fn 丟出的例外會原樣往外丟。
        """
        items = list(items)
        n = min(self.lookup_workers, len(items))
        if n <= 1:
            return [fn(self, x) for x in items]
        while len(self._helpers) < n:
            self._helpers.append(HttpGateway(self.policy, logger=self.log, cancel=self.cancel, gate=self.gate, route=self.route))
        for h in self._helpers[:n]:
            h.session.cookies.update(self.session.cookies)

        def lane(i: int) -> list:           # 第 i 條執行緒負責第 i, i+n, i+2n… 項
            return [fn(self._helpers[i], x) for x in items[i::n]]
        out: list = [None] * len(items)
        with ThreadPoolExecutor(n, thread_name_prefix="查網址") as ex:
            for i, part in enumerate(ex.map(lane, range(n))):
                out[i::n] = part
        return out

    def retries(self) -> int:
        """一共重試了幾次（含同時查詢用的那幾個）。"""
        return self._retries + sum(g.retries() for g in self._helpers)

    def slow_down(self) -> None:
        """網站吃不消時由 plugin 呼叫：這個任務之後的同時查詢數減半。"""
        self.lookup_limit = max(1, self.lookup_workers // 2)
        self.lookup_workers = self.lookup_limit

    def close(self) -> None:
        for g in (self, *self._helpers):
            g.session.close()

    def reset_session(self) -> None:
        """關閉並重建 session，釋放累積的連線資源。長任務可週期性呼叫。"""
        for h in self._helpers:
            h.reset_session()
        try:
            self.session.close()
        except Exception:  # noqa: BLE001
            pass
        self._new_session()

    def _headers(self, policy: HttpPolicy, referer: str | None) -> dict:
        headers = {
            "User-Agent": policy.user_agent,
            "Accept-Language": policy.accept_language,
        }
        headers.update(policy.extra_headers)
        if referer:
            headers["Referer"] = referer
        return headers

    def get(
        self,
        url: str,
        *,
        overrides: dict | None = None,
        referer: str | None = None,
        cookies: dict | None = None,
        extra_headers: dict | None = None,
        description: str = "",
        kind: str = "page",
    ) -> requests.Response:
        """帶重試與指數退避的 GET。回傳 Response（呼叫端自行判斷 status_code）。抓圖片時 kind 填 "image"，見 SiteGate.slot。"""
        policy = self.policy.merged(overrides)
        desc = description or url

        def _do() -> requests.Response:
            headers = self._headers(policy, referer)
            if extra_headers:
                headers.update(extra_headers)
            with self._slot(kind):
                self._adapter.home = referer or ("" if kind == "image" else url)
                resp = self.session.get(
                    url,
                    headers=headers,
                    cookies=cookies or {},
                    timeout=policy.timeout,
                    allow_redirects=True,
                    stream=True,            # 一邊讀一邊算大小
                    **self.route().args(),
                )
                _read(resp, IMAGE_LIMIT if kind == "image" else PAGE_LIMIT)
            self.route().heard(resp)
            if resp.status_code in self.RETRYABLE_STATUS:
                raise requests.HTTPError(tr("HTTP {code}（暫時性，可重試）", code=resp.status_code), response=resp)
            if resp.status_code == 403 and self.gate:
                self.gate.refuse()
            return resp

        return self._with_retry(desc, policy, _do)

    def download_to_file(
        self,
        url: str,
        dest_path,
        *,
        overrides: dict | None = None,
        referer: str | None = None,
        cookies: dict | None = None,
        description: str = "",
    ) -> int:
        """
        串流下載大檔（圖片）直接寫入 dest_path，分塊寫、不把整檔堆在記憶體。
        回傳 HTTP 狀態碼。用 with 確保 response 連線與緩衝即時釋放，
        這是避免「大量下載記憶體一路飆高最後被系統殺掉」的關鍵。
        """
        from pathlib import Path as _Path
        policy = self.policy.merged(overrides)
        desc = description or url
        suspect = ""        # 上一次抓到的「看起來只有一半」的檔案指紋

        def _do() -> int:
            nonlocal suspect
            headers = self._headers(policy, referer)
            self._adapter.home = referer or ""
            # stream=True：不立即載入 body；配合 with 及時關閉，避免 session 累積
            with self._slot("image"), self.session.get(
                url, headers=headers, cookies=cookies or {},
                timeout=policy.timeout, allow_redirects=True, stream=True, **self.route().args(),
            ) as resp:
                self.route().heard(resp)
                if resp.status_code in self.RETRYABLE_STATUS:
                    raise requests.HTTPError(tr("HTTP {code}（暫時性，可重試）", code=resp.status_code), response=resp)
                if resp.status_code != 200:
                    if resp.status_code == 403 and self.gate:
                        self.gate.refuse()
                    return resp.status_code
                _fits(_promised(resp), IMAGE_LIMIT)
                tmp = _Path(str(dest_path) + ".part")
                size, head, tail, digest = 0, b"", b"", hashlib.sha1(usedforsecurity=False)
                with open(tmp, "wb") as f:
                    for chunk in resp.iter_content(chunk_size=65536):
                        if self.cancel.is_set():
                            raise Cancelled
                        if chunk:
                            if len(head) < HEAD:
                                head = (head + chunk)[:HEAD]
                            tail = (tail + chunk)[-TAIL:]
                            size += len(chunk)
                            if size > IMAGE_LIMIT:
                                break
                            digest.update(chunk)
                            f.write(chunk)
                if size > IMAGE_LIMIT:
                    tmp.unlink(missing_ok=True)
                _fits(size, IMAGE_LIMIT)
                # 收到的不是完整圖片就當作失敗（丟例外 → 走重試），不讓壞檔佔住檔名
                want = resp.headers.get("Content-Length", "")
                sized = want.isdigit() and not resp.headers.get("Content-Encoding")
                if sized and size != int(want):
                    raise OSError(tr("檔案不完整：收到 {size} / {want} bytes", size=size, want=want))
                if not looks_like_image(head):
                    raise OSError(tr("伺服器回傳的不是圖片（可能是錯誤頁面）"))
                if not sized and looks_cut_off(head, tail, size) and suspect != digest.hexdigest():
                    # 網站沒說檔案多大，結尾又不見了，多半是連線中途斷掉。
                    # 重抓一次；兩次完全相同就代表網站上的檔案本來就長這樣，照存。
                    suspect = digest.hexdigest()
                    raise OSError(tr("圖片只收到一半（{size} bytes）", size=size))
                tmp.replace(dest_path)  # 原子改名，避免半檔
                return 200

        return self._with_retry(desc, policy, _do)

    def _slot(self, kind: str):
        return self.gate.slot(kind, self.cancel) if self.gate else nullcontext()

    def _with_retry(self, desc: str, policy: HttpPolicy, op: Callable[[], T]) -> T:
        last_exc: Exception | None = None
        attempt = moved = 0
        while attempt < policy.max_retry:
            attempt += 1
            if self.cancel.is_set():
                raise Cancelled
            route = self.route()
            try:
                route.ready()
                return op()
            except (Cancelled, SiteBusy):
                raise
            except Refused as exc:
                self.log(f"{desc}: {exc}")
                if self.gate:
                    self.gate.trouble()
                raise
            except Exception as exc:  # noqa: BLE001 — 重試層需捕捉所有網路例外
                trouble = route.blame(exc)
                last_exc = exc = trouble or route.safe(exc)
                # 後面還有排別的代理的：查清楚是不是它壞了，換過去就馬上再試。看不出是誰的問題的，最後一次才查
                lost = isinstance(exc, (requests.ConnectionError, requests.Timeout))
                if (trouble or (lost and attempt == policy.max_retry)) and moved < 2 and route.settle(self.cancel):
                    attempt, moved = 0, moved + 1
                    continue
                if trouble and route.hopeless:      # 排好的代理都查過是壞的，再試也一樣，早點說
                    break
                if getattr(exc, "auth", False):         # 代理說帳密不對：再試也一樣
                    break
                wait = policy.backoff_base * (2 ** (attempt - 1)) + random.uniform(0, 0.5)     # noqa: S311  只是錯開時間
                wait = self._respect_site(exc, wait)
                if attempt < policy.max_retry:
                    self._retries += 1
                    self.log(tr("{what} 第{attempt}次失敗（{reason}），{seconds}s 後重試",
                                what=desc, attempt=attempt, reason=exc, seconds=f"{wait:.1f}"))
                    if self.cancel.wait(min(wait, MAX_HOLD)):
                        raise Cancelled from None
        self.log(tr("{what} 已重試 {attempts} 次仍失敗", what=desc, attempts=attempt))
        if self.gate:
            self.gate.trouble()
        assert last_exc is not None     # noqa: S101  上面一定跑過至少一次
        raise last_exc

    def _respect_site(self, exc: Exception, wait: float) -> float:
        """網站說忙線（429、503）：照它說的時間等，而且整個網站一起停。回傳這個請求要等幾秒。"""
        resp = getattr(exc, "response", None)
        if resp is None or resp.status_code not in (429, 503):
            return wait
        told = retry_after(resp)
        wait = max(wait, told or 0)
        if self.gate:
            self.gate.refused = time.time()
        if self.gate and self.gate.hold(wait, told=bool(told)) and told:
            self.log(tr("網站忙線，請我們等 {n} 秒，這個網站的下載全部暫停", n=round(wait)))
        if told and wait > MAX_HOLD and self.gate:
            raise SiteBusy(tr("網站要求等 {n} 分鐘", n=int(wait // 60) + 1)) from None
        return wait
