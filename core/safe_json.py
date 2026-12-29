"""
safe_json.py — 不怕斷電的 JSON 存檔

v14 以前直接覆寫原檔，剛好在寫入途中斷電或當機，檔案就只剩一半；下次讀不懂便當成空的，
再存一次，舊資料就永久消失。現在：

  寫：先寫 .tmp 並確實落到硬碟 → 把目前的好檔留成 .bak → 用改名一次換上新檔
  讀：原檔壞了或不見了就改讀 .bak；壞檔另存成 .broken，不丟掉

PRIVATE 裡的只有自己讀得到：Linux 和 Mac 上代理的密碼沒有加密，同一台電腦的別人不能看。Windows 的資料夾本來就分帳號。
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .i18n import tr

PRIVATE = ("settings.json",)            # 連同它的 .tmp、.bak、.broken


def _side(path: Path, suffix: str) -> Path:
    return path.with_name(path.name + suffix)


def _parse(path: Path, kind: type):
    """讀得懂、而且型態正確才回傳內容，否則回 None。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, kind) else None


def _replace(src: Path, dest: Path) -> None:
    """改名換檔。Windows 上防毒或備份軟體可能短暫佔住檔案，稍等再試。"""
    for wait in (0.05, 0.1, 0.2, 0.4, None):
        try:
            os.replace(src, dest)
            return
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def _write(path: Path, raw: bytes) -> None:
    tmp = _side(path, ".tmp")
    mode = 0o666
    if path.name.startswith(PRIVATE):       # 一建檔就設好，不要寫完才改：中間會有一下子別人讀得到
        tmp.unlink(missing_ok=True)
        mode = 0o600
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_BINARY", 0), mode), "wb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    _replace(tmp, path)


def load(path: Path, kind: type, log=None):
    """讀取 kind（list 或 dict）；從來沒存過、或救不回來時回傳空的。"""
    path, log = Path(path), log or (lambda m: None)
    if not path.exists():               # 例如被防毒軟體拿走了
        if (data := _parse(_side(path, ".bak"), kind)) is None:
            return kind()
        log(tr("[警告] {file} 不見了，已從備份救回", file=path.name))
        return data
    data = _parse(path, kind)
    if data is not None:
        return data
    try:
        _write(_side(path, ".broken"), path.read_bytes())
    except OSError:
        pass
    data = _parse(_side(path, ".bak"), kind)
    if data is not None:
        log(tr("[警告] {file} 損壞，已從備份救回（壞檔留在 {file}.broken）", file=path.name))
        return data
    log(tr("[警告] {file} 損壞，也沒有可用的備份（壞檔留在 {file}.broken）", file=path.name))
    return kind()


def save(path: Path, data) -> None:
    """寫入失敗會丟 OSError，此時原檔保持不變。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    if _parse(path, type(data)) is not None:        # 只備份好的檔，不讓壞檔蓋掉好備份
        _write(_side(path, ".bak"), path.read_bytes())
    _write(path, raw)


def keep_private(path: Path) -> None:
    """v1.2.0 以前留下的，還有備份，也改成只有自己讀得到。"""
    if os.name != "nt":
        for f in Path(path).parent.glob(Path(path).name + "*"):
            try:
                f.chmod(0o600)
            except OSError:             # 放在不分權限的隨身碟：沒辦法，照常用
                pass


def forget_backup(path: Path) -> None:
    """使用者主動清空時，備份也一起清掉。"""
    for suffix in (".bak", ".broken"):
        _side(Path(path), suffix).unlink(missing_ok=True)
