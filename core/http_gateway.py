"""
http_gateway.py — HTTP 出口政策的單一控制點（Single Point of Policy）

延續 JComicDownloader 重構時的 HttpGateway 設計哲學：
UA / Accept-Language / timeout / retry 全部收斂於此，任何抓取路徑一律向此取設定，
避免政策分散導致漂移（當年 UA 修正必須改兩處才生效的教訓）。

站台級設定可覆寫全域預設（由 SiteConfig.http 傳入 overrides）。
"""

from __future__ import annotations

import hashlib
import random
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable, TypeVar

import requests

from .i18n import tr
from .image_check import HEAD, TAIL, looks_cut_off, looks_like_image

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

    def merged(self, overrides: dict | None) -> "HttpPolicy":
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


class HttpGateway:
    """所有 HTTP 請求的統一出口。持有一個 requests.Session 以復用連線。"""

    # 只對這些狀態碼重試（暫時性）；403/404 是確定性拒絕，重試只會招致封鎖。
    RETRYABLE_STATUS = {500, 502, 503, 504, 429}

    def __init__(self, policy: HttpPolicy | None = None, logger: Callable[[str], None] | None = None,
                 cancel: threading.Event | None = None):
        """
        cancel：設定後，等待重試中的請求會立刻放棄，也不再發新的請求（丟 Cancelled）。

        logger 契約（重要）：它會從「背景下載執行緒」被呼叫（重試訊息、plugin 的 gw.log），
        所以傳進來的函式必須是執行緒安全的——絕對不可以直接操作任何 Qt 元件。
        GUI 端的 MainWindow._log 已改為「寫檔 + 透過 QueuedConnection 交給主執行緒顯示」。
        """
        self.policy = policy or HttpPolicy()
        self.log = logger or (lambda msg: None)
        self.cancel = cancel or threading.Event()
        # 同時查詢數（給 plugin 的 map 用），由下載管理器依各站設定填入；1 = 一次一個
        self.lookup_workers = 1
        self.lookup_limit = 99      # slow_down 之後的上限；下載管理器每話套用設定時會遵守
        self._helpers: list["HttpGateway"] = []
        self.session = requests.Session()
        # 限制連線池大小：大量連續下載時，避免 urllib3 連線池無限累積佔用記憶體。
        # pool_maxsize 控制每個 host 保留的連線數；block=False 讓多出的連線用完即棄。
        adapter = requests.adapters.HTTPAdapter(
            pool_connections=8, pool_maxsize=8, max_retries=0, pool_block=False)
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)

    def map(self, fn: Callable[["HttpGateway", object], T], items) -> list[T]:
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
            self._helpers.append(HttpGateway(self.policy, logger=self.log, cancel=self.cancel))
        for h in self._helpers[:n]:
            h.session.cookies.update(self.session.cookies)

        def lane(i: int) -> list:           # 第 i 條執行緒負責第 i, i+n, i+2n… 項
            return [fn(self._helpers[i], x) for x in items[i::n]]
        out: list = [None] * len(items)
        with ThreadPoolExecutor(n, thread_name_prefix="查網址") as ex:
            for i, part in enumerate(ex.map(lane, range(n))):
                out[i::n] = part
        return out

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
        self.session = requests.Session()
        adapter = requests.adapters.HTTPAdapter(
            pool_connections=8, pool_maxsize=8, max_retries=0, pool_block=False)
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)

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
    ) -> requests.Response:
        """帶重試與指數退避的 GET。回傳 Response（呼叫端自行判斷 status_code）。"""
        policy = self.policy.merged(overrides)
        desc = description or url

        def _do() -> requests.Response:
            headers = self._headers(policy, referer)
            if extra_headers:
                headers.update(extra_headers)
            resp = self.session.get(
                url,
                headers=headers,
                cookies=cookies or {},
                timeout=policy.timeout,
                allow_redirects=True,
            )
            if resp.status_code in self.RETRYABLE_STATUS:
                raise requests.HTTPError(tr("HTTP {code}（暫時性，可重試）", code=resp.status_code), response=resp)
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
            # stream=True：不立即載入 body；配合 with 及時關閉，避免 session 累積
            with self.session.get(
                url, headers=headers, cookies=cookies or {},
                timeout=policy.timeout, allow_redirects=True, stream=True,
            ) as resp:
                if resp.status_code in self.RETRYABLE_STATUS:
                    raise requests.HTTPError(tr("HTTP {code}（暫時性，可重試）", code=resp.status_code), response=resp)
                if resp.status_code != 200:
                    return resp.status_code
                tmp = _Path(str(dest_path) + ".part")
                size, head, tail, digest = 0, b"", b"", hashlib.sha1()
                with open(tmp, "wb") as f:
                    for chunk in resp.iter_content(chunk_size=65536):
                        if self.cancel.is_set():
                            raise Cancelled
                        if chunk:
                            if len(head) < HEAD:
                                head = (head + chunk)[:HEAD]
                            tail = (tail + chunk)[-TAIL:]
                            size += len(chunk)
                            digest.update(chunk)
                            f.write(chunk)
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

    def _with_retry(self, desc: str, policy: HttpPolicy, op: Callable[[], T]) -> T:
        last_exc: Exception | None = None
        for attempt in range(1, policy.max_retry + 1):
            if self.cancel.is_set():
                raise Cancelled
            try:
                return op()
            except Cancelled:
                raise
            except Exception as exc:  # noqa: BLE001 — 重試層需捕捉所有網路例外
                last_exc = exc
                if attempt < policy.max_retry:
                    jitter = random.uniform(0, 0.5)
                    wait = policy.backoff_base * (2 ** (attempt - 1)) + jitter
                    self.log(tr("{what} 第{attempt}次失敗（{reason}），{seconds}s 後重試",
                                what=desc, attempt=attempt, reason=exc, seconds=f"{wait:.1f}"))
                    if self.cancel.wait(wait):
                        raise Cancelled from None
        self.log(tr("{what} 已重試 {attempts} 次仍失敗", what=desc, attempts=policy.max_retry))
        assert last_exc is not None
        raise last_exc
