"""
tools/connector.py — 做連接包和 MCP 目錄的登記資料，放在 dist/

    python tools/connector.py            用 core/__init__.py 的版本
    python tools/connector.py v1.1.0     替已經發布的版本補做

連接包（.mcpb）裡面沒有 MangaGet，只有一張說明：安裝時請使用者選自己電腦上的 MangaGet.exe，再用 --mcp 叫起來。
不把程式包進去，是因為書架和設定存在程式旁邊，包進去的話，移除連接包會連書架一起刪掉，一鍵更新也會打架。
同一個版本每次做出來都一模一樣，登記資料裡的 SHA-256 才對得上。登記由 .github/workflows/registry.yml 做。
"""

from __future__ import annotations

import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core import VERSION  # noqa: E402

SOURCE, DIST = ROOT / "connector", ROOT / "dist"
DOWNLOAD = "https://github.com/ohpargsohp/MangaGet/releases/download"


def _json(data: dict) -> bytes:
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode()


def pack(version: str) -> bytes:
    manifest = json.loads((SOURCE / "manifest.json").read_text(encoding="utf-8")) | {"version": version}
    files = {"manifest.json": _json(manifest), "README.txt": (SOURCE / "README.txt").read_bytes().replace(b"\r\n", b"\n"),
             "icon.png": (SOURCE / "icon.png").read_bytes()}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:            # 不壓縮：不同版本的 zlib 壓出來會不一樣
        for name, data in files.items():
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.create_system, info.external_attr = 3, 0o755 << 16     # 在 Windows 和 Linux 上做的才會一樣
            z.writestr(info, data)
    return out.getvalue()


def entry(version: str, bundle: bytes, name: str) -> dict:
    data = json.loads((SOURCE / "server.json").read_text(encoding="utf-8"))
    data["version"] = version
    data["packages"][0] |= {"identifier": f"{DOWNLOAD}/v{version}/{name}", "fileSha256": hashlib.sha256(bundle).hexdigest()}
    return data


def main(version: str = VERSION) -> None:
    version = version.removeprefix("v")
    name, bundle = f"MangaGet-v{version}-connector.mcpb", pack(version)
    DIST.mkdir(exist_ok=True)
    (DIST / name).write_bytes(bundle)
    (DIST / "server.json").write_bytes(_json(entry(version, bundle, name)))
    print(f"{name}  {len(bundle) // 1024} KB  SHA-256 {hashlib.sha256(bundle).hexdigest()}")


if __name__ == "__main__":
    main(*sys.argv[1:2])
