"""
backup.py — 書架的備份：每天一份，刪錯了、過幾天才發現，也找得回來

存檔時寫到一半斷電，safe_json.py 就擋得住；但它只留上一次的內容，刪錯之後再存一次就蓋掉了。這裡另外留：
  backups/2026-12-28_195012.zip          每天第一次打開時的樣子，留最近 KEEP_DAYS 個有備份的日子（好一陣子沒打開，舊的也不會被清光）
  backups/2026-12-28_201500_before.zip   一次拿掉很多部之前、還原之前的樣子

裡面只有 PARTS 這幾個檔案。設定不放進去（可能有代理的帳號密碼），漫畫的圖也不放。
只有使用者能在視窗裡還原，沒有 AI 工具或指令，也不可以加。
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path

from . import safe_json
from .i18n import tr

FOLDER = "backups"
SHELF, MARKS, HISTORY, UPDATES = "shelf.json", "bookmarks.json", "history.json", "updates.json"
PARTS = {SHELF: list, MARKS: list, HISTORY: list, UPDATES: dict}
KEEP_DAYS = 14
MANY = 5                        # 一次拿掉幾部以上，先多留一份
BIGGEST = 50_000_000            # 一個檔案解開後最多多大。正常不到 1 MB；別人給的檔案可能是壓縮炸彈
_NAME = re.compile(r"(\d{4}-\d\d-\d\d)_(\d{6})(_before)?\.zip")


class NotABackup(ValueError):
    """選到的檔案不是 MangaGet 的備份，或壞掉了。"""


@dataclass(frozen=True)
class Backup:
    path: Path
    when: str                   # 2026-12-28 19:50
    before: bool                # 是拿掉很多部、或還原之前留的


def read(path: Path) -> dict:
    """讀一份備份：{檔名: 內容}。書架一定要有，其他的可以沒有。內容不對的那一筆丟掉，不讓它弄壞書架。"""
    out = {}
    try:
        with zipfile.ZipFile(path) as z:
            for name in set(z.namelist()) & set(PARTS):
                with z.open(name) as f:             # 寫在檔頭的大小可以騙人，所以真的讀到上限就停
                    raw = f.read(BIGGEST + 1)
                if len(raw) > BIGGEST:
                    raise NotABackup(name)
                data = json.loads(raw)
                if not isinstance(data, PARTS[name]):
                    raise NotABackup(name)
                out[name] = [r for r in data if _row(r)] if isinstance(data, list) else {k: v for k, v in data.items() if isinstance(v, dict)}
    except (OSError, ValueError, RuntimeError, NotImplementedError, zipfile.BadZipFile) as exc:
        raise NotABackup(str(exc)) from exc
    if SHELF not in out:
        raise NotABackup(SHELF)
    return out


def _row(r) -> bool:
    return isinstance(r, dict) and bool(r.get("title")) and all(isinstance(r.get(k, ""), str) for k in ("title", "url", "path", "time", "site_key"))


class Backups:
    def __init__(self, base: Path, logger=None):
        self.base, self.dir, self.log = Path(base), Path(base) / FOLDER, logger or (lambda m: None)
        self._lock = threading.Lock()

    def all(self) -> list[Backup]:
        """新的在前。"""
        try:
            found = [(m, p) for p in self.dir.iterdir() if (m := _NAME.fullmatch(p.name))]
        except OSError:
            return []
        return [Backup(p, f"{m[1]} {m[2][:2]}:{m[2][2:4]}", bool(m[3])) for m, p in sorted(found, key=lambda x: x[1].name, reverse=True)]

    def daily(self) -> None:
        """今天還沒有就留一份。寫不進去只記在日誌，不影響使用。"""
        today = time.strftime("%Y-%m-%d")
        if not any(b.when.startswith(today) and not b.before for b in self.all()):
            self._try()

    def before(self) -> None:
        """要一次拿掉很多部了，先留一份。"""
        self._try("_before")

    def _try(self, mark: str = "") -> None:
        try:
            self.make(mark=mark)
        except OSError as exc:
            self.log(tr("[警告] 書架備份沒有存成: {reason}", reason=exc))

    def make(self, to: Path | None = None, mark: str = "") -> Path | None:
        """把硬碟上現在的內容存成一份。書架和書籤都是空的就不存，免得空的把好的擠掉。寫不進去丟 OSError。"""
        parts = {n: safe_json.load(self.base / n, kind, self.log) for n, kind in PARTS.items()}
        if not parts[SHELF] and not parts[MARKS]:
            return None
        path = Path(to) if to else self.dir / f"{time.strftime('%Y-%m-%d_%H%M%S')}{mark}.zip"
        with self._lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            _write(path, parts)
            if to is None:
                self._tidy()
        return path

    def forget(self, name: str) -> None:
        """使用者清空了這一項（例如下載歷史）：備份裡的也要清掉，不然等於沒清。"""
        with self._lock:
            for b in self.all():
                try:
                    parts = read(b.path)
                    if parts.pop(name, None) is not None:
                        _write(b.path, parts)
                except (NotABackup, OSError):
                    b.path.unlink(missing_ok=True)

    def _tidy(self) -> None:
        saved = self.all()
        days = list(dict.fromkeys(b.when[:10] for b in saved))[:KEEP_DAYS]
        for b in saved:
            if b.when[:10] not in days:
                try:
                    b.path.unlink()
                except OSError:             # 被別的程式開著：明天再清
                    pass


def _write(path: Path, parts: dict) -> None:
    """先寫到旁邊，好了才換上去。"""
    part = path.with_name(path.name + ".part")
    try:
        with open(part, "wb") as f:
            with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
                for name, data in parts.items():
                    z.writestr(name, json.dumps(data, ensure_ascii=False))
            f.flush()
            os.fsync(f.fileno())
        os.replace(part, path)
    finally:
        part.unlink(missing_ok=True)
