"""
json_store.py — 共用的 JSON 清單持久化

書架（shelf.json）、歷史（history.json）與書籤（bookmarks.json）都是「一串記錄、存成 JSON、
關掉重開不消失」的東西，共用同一套讀寫邏輯，避免重複實作。

檔案存在 base_dir（exe 旁邊），與 sites/ 同層，符合 portable 設計。
"""

from __future__ import annotations

from pathlib import Path

from . import safe_json
from .i18n import tr


class JsonListStore:
    """一個以 list[dict] 為內容的 JSON 檔，提供載入、加入、移除、清空。"""

    def __init__(self, path: Path, logger=None):
        self.path = Path(path)
        self.log = logger or (lambda m: None)
        self.items: list[dict] = []
        self.load()

    def load(self) -> None:
        self.items = safe_json.load(self.path, list, self.log)

    def _save(self) -> None:
        try:
            safe_json.save(self.path, self.items)
        except Exception as exc:  # noqa: BLE001
            self.log(tr("[警告] 寫入 {file} 失敗: {reason}", file=self.path.name, reason=exc))

    def add(self, record: dict, *, dedup_key: str | None = None, prepend: bool = True) -> None:
        """
        加入一筆記錄。若指定 dedup_key，會先移除同 key 的舊記錄（去重、更新到最新）。
        prepend=True 讓最新的排在最前面（歷史/書籤都希望新的在上）。
        """
        if dedup_key and dedup_key in record:
            self.items = [x for x in self.items if x.get(dedup_key) != record[dedup_key]]
        if prepend:
            self.items.insert(0, record)
        else:
            self.items.append(record)
        self._save()

    def remove(self, dedup_key: str, value) -> None:
        self.items = [x for x in self.items if x.get(dedup_key) != value]
        self._save()

    def clear(self) -> None:
        self.items = []
        self._save()
        safe_json.forget_backup(self.path)

    def set_all(self, items: list[dict]) -> None:
        """整批換掉（復原、換網站時用），只寫一次檔。"""
        self.items = list(items)
        self._save()

    def all(self) -> list[dict]:
        return list(self.items)
