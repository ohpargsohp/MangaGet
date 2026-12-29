"""
tools/ubuntu.py — Linux 版要帶的幾個小檔案，從 Ubuntu 22.04 官方的套件拿

Qt 的視窗要用 libxcb-cursor 這一類的檔案，不是每種桌面都有，所以要一起帶。從哪台電腦打包就帶哪台的話，在新系統上包的，舊系統打不開；
固定拿 Ubuntu 22.04 的，在哪裡打包都一樣。網址和 SHA-256 寫在 tools/parts.json，不一樣就停。只從套件裡讀出檔案，不安裝。
"""

from __future__ import annotations

import hashlib
import io
import tarfile
import urllib.request
from pathlib import Path

FROM = "http://archive.ubuntu.com/ubuntu/"         # 沒有 https；內容對不對看 SHA-256


def fetch(deb: dict) -> bytes:
    with urllib.request.urlopen(FROM + deb["path"], timeout=120) as r:
        data = r.read()
    if hashlib.sha256(data).hexdigest() != deb["sha256"]:
        raise SystemExit(f"內容跟 tools/parts.json 記的不一樣：{deb['path']}")
    return data


def inside(deb: bytes) -> dict[str, bytes]:
    """.deb 裡的一般檔案：{路徑: 內容}。連結不收。壓縮有 xz 也有 zstd（要 Python 3.14）。"""
    at, body = 8, b""                               # .deb 是 ar 格式：每一段前面有 60 個字的標頭
    while at + 60 <= len(deb):
        name, size = deb[at:at + 16].decode().strip().rstrip("/"), int(deb[at + 48:at + 58])
        if name.startswith("data.tar"):
            body = deb[at + 60:at + 60 + size]
        at += 60 + size + size % 2
    if not body:
        raise SystemExit("看不懂的套件格式")
    with tarfile.open(fileobj=io.BytesIO(body)) as t:
        return {m.name.removeprefix("./"): t.extractfile(m).read() for m in t if m.isfile()}


def take(parts: list[dict], to: Path) -> None:
    """把要帶的檔案放到 to，檔名就是程式要找的那個（libxcb-util.so.1.0.0 → libxcb-util.so.1）。"""
    to.mkdir(parents=True, exist_ok=True)
    for old in to.iterdir():
        old.unlink()
    for p in (p for p in parts if "deb" in p):
        have = {name.rsplit("/", 1)[-1]: data for d in p["deb"] for name, data in inside(fetch(d)).items() if ".so." in name}
        for want in (f.rsplit("/", 1)[-1] for f in p["files"]):
            (to / want).write_bytes(next(data for name, data in sorted(have.items()) if name.startswith(want)))


def license_of(part: dict) -> str:
    return next(data.decode("utf-8") for name, data in inside(fetch(part["deb"][0])).items() if name.endswith("/copyright")).strip()
