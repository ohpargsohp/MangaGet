"""
shelf.py — 書架：你有的漫畫

三份清單各管各的（v21 以前書架是借用歷史，清掉歷史書架就空了）：
  書架 shelf.json      你有的、在追的漫畫。下載、加書籤、從硬碟加入時上架；只有使用者自己移除才會少
  書籤 bookmarks.json  書架上要自動檢查新話的。一定也在書架上
  歷史 history.json    什麼時候抓了什麼，流水帳。清掉不影響書架

一筆記錄：title 名稱、url 漫畫主頁、site/site_key 網站、path 資料夾、time 最近一次動到的時間、
was 換網站之前的網址。從硬碟加入、還不知道是哪個網站的，url 是空的，chapter 記著其中一話的網址，用來找回主頁。
"""

from __future__ import annotations

import os
from pathlib import Path

from .json_store import JsonListStore


def record_id(rec: dict) -> str:
    """每部漫畫的代號：有網址就用網址，還沒配對網站的用資料夾。"""
    return rec.get("url") or rec.get("path") or rec.get("title", "")


def _place(path) -> str:
    return os.path.normcase(os.path.normpath(str(path))) if path else ""


class Shelf:
    """只在主執行緒用。順序是加入的順序，新的在前；畫面要怎麼排由畫面決定。"""

    def __init__(self, path: Path, logger=None):
        self._store = JsonListStore(path, logger=logger)
        self.first_time = not Path(path).exists() and not self._store.items
        self.before_drop = lambda n: None       # 要拿掉 n 部之前叫一聲，engine/backup_work.py 用來先留一份

    def move_in(self, history: list[dict], bookmarks: list[dict], folder_of) -> None:
        """第一次用 v22：把歷史和書籤裡的漫畫搬上書架。"""
        seen: set[str] = set()
        items = []
        for rec in sorted([*history, *bookmarks], key=lambda r: r.get("time", ""), reverse=True):
            if not record_id(rec) or record_id(rec) in seen:
                continue
            seen.add(record_id(rec))
            items.append(self._row(rec, folder_of(next((r for r in history if r.get("url") == rec.get("url")), rec))))
        self._store.set_all(items)
        self.first_time = False

    @staticmethod
    def _row(rec: dict, folder) -> dict:
        return {k: rec.get(k, "") for k in ("title", "url", "site", "site_key", "time")} | {"path": str(folder)}

    def all(self) -> list[dict]:
        return self._store.all()

    def get(self, rid: str) -> dict | None:
        return next((r for r in self._store.items if record_id(r) == rid), None) if rid else None

    def by_folder(self, folder) -> dict | None:
        return next((r for r in self._store.items if _place(r.get("path")) == _place(folder)), None)

    def add(self, rec: dict) -> dict:
        """已經在架上的更新時間就好，名稱和資料夾維持原樣（名稱就是資料夾名，不能跟著網站變）。"""
        old = self.get(record_id(rec))
        if old is None:
            self._store.set_all([rec, *self._store.items])
            return rec
        return self.change(record_id(rec), time=rec.get("time") or old.get("time", ""))

    def add_many(self, recs: list[dict]) -> list[dict]:
        """一次加入好幾部；同一個資料夾已經在架上的略過。回傳真的加進去的。"""
        fresh = [r for r in recs if self.get(record_id(r)) is None and self.by_folder(r.get("path")) is None]
        self._store.set_all([*fresh, *self._store.items])
        return fresh

    def change(self, rid: str, **values) -> dict:
        items = [r | values if record_id(r) == rid else r for r in self._store.items]
        self._store.set_all(items)
        return next((r for r in items if record_id(r) in (rid, values.get("url"))), {})

    def replace(self, rid: str, rec: dict) -> None:
        """整筆換掉（復原換網站）。"""
        self._store.set_all([rec if record_id(r) == rid else r for r in self._store.items])

    def remove(self, rids: set[str]) -> list[dict]:
        """拿下書架，不碰檔案。回傳移除前的整份清單，復原就是把它放回去。"""
        before = self.all()
        left = [r for r in before if record_id(r) not in rids]
        self.before_drop(len(before) - len(left))
        self._store.set_all(left)
        return before

    def put_all(self, items: list[dict]) -> None:
        """整份換掉（還原備份）。"""
        self._store.set_all(items)

    def put_back(self, before: list[dict], rids: set[str]) -> None:
        """復原移除：放回原本的位置；這段時間新加入的留著。"""
        here = {record_id(r) for r in self._store.items}
        back = [r for r in before if record_id(r) in here or record_id(r) in rids]
        old = {record_id(r) for r in back}
        now = {record_id(r): r for r in self._store.items}
        self._store.set_all([r for r in self._store.items if record_id(r) not in old]
                            + [now.get(record_id(r), r) for r in back])
