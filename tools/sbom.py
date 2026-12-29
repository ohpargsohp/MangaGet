"""
tools/sbom.py — 做出每一版的成分表：這一版裡面有哪些元件、哪一版、什麼授權、有沒有已知的漏洞

tools/release.py 打包完會叫它，跟 zip 一起放上 Release：
    MangaGet-vNN-components.xlsx       給人看的表格，內容是英文
    MangaGet-vNN-sbom.cdx.json         給程式讀的（CycloneDX 1.6）
Linux 版裡面的東西不完全一樣，另外有一份，檔名是 MangaGet-vNN-linux-…。
元件寫在 tools/parts.json。打包出來的每個檔案都要屬於某個元件或 MangaGet 自己，有不認得的就停下來。
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PARTS = json.loads((ROOT / "tools/parts.json").read_text(encoding="utf-8"))
WINDOWS = sys.platform == "win32"
OWN = ("MangaGet.exe", "mangaget-cli.exe", "MangaGet", "mangaget-cli", "LICENSE.txt",
       "licenses/*", "_internal/plugins/*", "_internal/sites/*", "_internal/assets/*")
MICROSOFT = {"msvc-qt": ("_internal/PySide6/MSVCP140*", "_internal/PySide6/VCRUNTIME140*",
                          "_internal/shiboken6/MSVCP140*", "_internal/shiboken6/VCRUNTIME140*"),
             "msvc-python": ("_internal/VCRUNTIME140*", "_internal/MSVCP140*"), "ucrt": ("_internal/api-ms-win-*", "_internal/ucrtbase.dll")}
PARENT = {"MangaGet": "", "Inside Python": "python", "Inside Qt": "qt", "Microsoft": "", "From Ubuntu": "qt"}
UNDER = {"python": "", "qt": "pyside6", "shiboken6": "pyside6", "urllib3": "requests", "certifi": "requests", "idna": "requests",
         "charset-normalizer": "requests",
         "soupsieve": "beautifulsoup4", "typing_extensions": "beautifulsoup4", "libyaml": "pyyaml", "msvc-qt": "qt", "msvc-python": "python", "ucrt": "python",
         "zlib": "python", "libuuid": "python", "icu": "qt"}
REPO = "https://github.com/ohpargsohp/MangaGet"


def pins() -> dict[str, str]:
    """requirements-build.txt 裡固定的版本，名稱一律小寫。"""
    text = (ROOT / "requirements-build.txt").read_text(encoding="utf-8")
    return {name.lower(): version for name, version in re.findall(r"(?m)^([\w.-]+)==(\S+)", text)}


def components(windows: bool = WINDOWS) -> list[dict]:
    """這種系統的版本裡有哪些元件，加上版本。微軟的檔案要打包完才知道，先不寫。"""
    fixed, here = pins(), "windows" if windows else "linux"
    return [{**p, "version": fixed[p["pypi"].lower()] if "pypi" in p else p.get("version", ""), **({} if windows else p.get("linux", {}))}
            for p in PARTS["parts"] if p.get("only", here) == here]


def sort_files(names: list[str], parts: list[dict]) -> tuple[dict[str, list[str]], list[str]]:
    """每個檔案屬於誰：（元件 → 檔案, MangaGet 自己的）。"""
    rules = [(i, m) for i, marks in MICROSOFT.items() for m in marks]
    small = [(p["id"], m) for p in parts for m in p.get("files", ())]
    rules += sorted(small, key=lambda r: (r[0] in ("python", "qt"), "*" not in r[1]))         # Python 和 Qt 的範圍最大，最後才看
    mine: list[str] = []
    out: dict[str, list[str]] = {}
    unknown = []
    for name in names:
        def fits(mark: str, name: str = name) -> bool:
            if mark.endswith(("/", "licenses/*", "plugins/*", "sites/*", "assets/*")) or "PySide6/" in mark:
                return fnmatch.fnmatchcase(name.lower(), mark.rstrip("*").lower() + "*")
            return name.count("/") == mark.count("/") and fnmatch.fnmatchcase(name.lower(), mark.lower())
        if any(fits(m) for m in OWN):
            mine.append(name)
        elif who := next((i for i, m in rules if fits(m)), None):
            out.setdefault(who, []).append(name)
        else:
            unknown.append(name)
    if unknown:
        raise SystemExit("不知道這些檔案是誰的，請寫進 tools/parts.json：\n" + "\n".join(unknown))
    return out, mine


def dll_version(path: Path) -> str:
    from PyInstaller.utils.win32.versioninfo import read_version_info_from_executable
    f = read_version_info_from_executable(str(path)).ffi
    return f"{f.fileVersionMS >> 16}.{f.fileVersionMS & 0xffff}.{f.fileVersionLS >> 16}.{f.fileVersionLS & 0xffff}"


def cyclonedx(version: str, app: Path, package: Path, parts: list[dict], found: dict[str, dict]) -> dict:
    files, mine = sort_files(sorted(f.relative_to(app).as_posix() for f in app.rglob("*") if f.is_file() and not f.is_symlink()), parts)

    def sha(f: Path) -> list[dict]:
        return [{"alg": "SHA-256", "content": hashlib.sha256(f.read_bytes()).hexdigest()}]

    def entry(name: str) -> dict:
        return {"type": "file", "bom-ref": f"file:{name}", "name": name, "hashes": sha(app / name)}

    def license_of(text: str) -> list[dict]:
        return [{"license": {"name": text}}] if "LicenseRef-" in text else [{"expression": text}]
    from tools.vulns import fill, short
    out, under, issues = [], {"mangaget": []}, []
    for p in parts:
        v = p["version"]
        name = {"shiboken6": "shiboken6", "qt": ""}.get(p["id"], p.get("pypi", ""))
        purl = fill(p.get("purl", ""), v) or (f"pkg:pypi/{name.lower().replace('_', '-')}@{v}" if name else "")
        c = {"type": "platform" if p["id"] == "python" else "library", "bom-ref": p["id"], "name": p["name"], "version": v or "unknown",
             "licenses": license_of(p["license"])}
        if purl:
            c["purl"] = purl
        if own := files.get(p["id"]):
            c["components"] = [entry(n) for n in own]
        out.append(c)
        under.setdefault(p["id"], [])
        under.setdefault(UNDER.get(p["id"], PARENT[p["group"]]) or "mangaget", []).append(p["id"])
        issues += [{"id": short(f["ids"]), "description": f["about"], "affects": [{"ref": p["id"]}],
                    "analysis": {"state": "not_affected" if f["why"] else "in_triage", **({"detail": f["why"]} if f["why"] else {})}}
                   for f in found[p["id"]]["known"] + found[p["id"]]["bad"]]
    return {"$schema": "http://cyclonedx.org/schema/bom-1.6.schema.json", "bomFormat": "CycloneDX", "specVersion": "1.6",
            "serialNumber": f"urn:uuid:{uuid.uuid4()}", "version": 1,
            "metadata": {"timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "lifecycles": [{"phase": "post-build"}],
                         "tools": {"components": [{"type": "application", "name": "tools/sbom.py", "version": version}]},
                         "component": {"type": "application", "bom-ref": "mangaget", "name": "MangaGet", "version": version, "hashes": sha(package),
                                       "licenses": [{"expression": "MIT"}], "purl": f"pkg:github/ohpargsohp/MangaGet@v{version}",
                                       "externalReferences": [{"type": "distribution", "url": f"{REPO}/releases/download/v{version}/{package.name}"},
                                                              {"type": "vcs", "url": REPO}],
                                       "components": [entry(n) for n in mine]}},
            "components": out, "dependencies": [{"ref": k, "dependsOn": v} if v else {"ref": k} for k, v in under.items()],
            "vulnerabilities": issues}


BAD, SAFE, OLD, GOOD, BLIND = "Vulnerable", "Not affected", "Update available", "No known issues", "Not checkable"
COLORS = {BAD: "F9BEBE", SAFE: "CAECC8", OLD: "F9DCA4", GOOD: "CAECC8", BLIND: "E0E0E0"}


def rows(parts: list[dict], found: dict[str, dict]) -> list[list[str]]:
    out = []
    for p in parts:
        r = found[p["id"]]
        newer = r["newest"] if r["newest"] and r["newest"] != p["version"] else ""
        state = BAD if r["bad"] else SAFE if r["known"] else OLD if newer else GOOD if r["checked"] else BLIND
        out.append([state, p["name"], p["use"], re.sub(r"^([0-9a-f]{8})[0-9a-f]{32}$", r"\1", p["version"]) or "Not stated", newer, p["license"], p["group"]])
    return sorted(out, key=lambda x: list(COLORS).index(x[0]))


def sheet(version: str, parts: list[dict], found: dict[str, dict], to: Path) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.table import Table

    from tools.vulns import short
    book = Workbook()
    first, every = book.active, book.create_sheet("Components")
    first.title = "Summary"
    wrap = Alignment(wrap_text=True, vertical="top")

    def table(ws, top: int, head: list[str], data: list[list[str]], name: str) -> None:
        for row, line in enumerate([head, *data], top):
            for col, value in enumerate(line, 1):
                cell = ws.cell(row, col, value or None)
                cell.alignment = wrap
                if row == top:
                    cell.fill = PatternFill("solid", fgColor="F3F3F3")
                elif value in COLORS:
                    cell.fill = PatternFill("solid", fgColor=COLORS[value])
        ws.add_table(Table(displayName=name, ref=f"A{top}:{chr(64 + len(head))}{top + max(len(data), 1)}"))
    all_rows = rows(parts, found)
    top = [("Version", f"MangaGet v{version}"), ("Checked on", f"{datetime.now():%Y-%m-%d}"), ("Components", len(all_rows)),
           *((k, sum(r[0] == k for r in all_rows)) for k in COLORS)]
    for i, (name, value) in enumerate(top, 1):
        first.cell(i, 1, name).font = Font(bold=True)
        first.cell(i, 2, value).alignment = Alignment(horizontal="left")
    issues = [[BAD if not f["why"] else SAFE, p["name"], p["version"], short(f["ids"]), f["why"] or f["about"]]
              for p in parts for f in found[p["id"]]["bad"] + found[p["id"]]["known"]]
    table(first, len(top) + 2, ["Status", "Component", "Version", "Vulnerability", "Why"], issues, "issues")
    table(every, 1, ["Status", "Component", "What it does", "Version", "Latest", "License", "Where it comes from"], all_rows, "parts")
    for ws, widths in ((first, (17, 20, 14, 20, 60)), (every, (17, 34, 30, 18, 14, 34, 14))):
        for col, width in enumerate(widths, 65):
            ws.column_dimensions[chr(col)].width = width
    every.freeze_panes = "C2"
    book.save(to)


def write(version: str, app: Path, package: Path, found: dict[str, dict]) -> None:
    parts = components()
    for p in parts:
        if "dll" in p:
            p["version"] = dll_version(app / p["dll"])
    bom = cyclonedx(version, app, package, parts, found)
    name = f"MangaGet-v{version}{'' if WINDOWS else '-linux'}"
    package.with_name(f"{name}-sbom.cdx.json").write_text(json.dumps(bom, ensure_ascii=False, indent=1), encoding="utf-8")
    sheet(version, parts, found, package.with_name(f"{name}-components.xlsx"))
    print(f"成分表：{len(parts)} 個元件，每個檔案都有歸屬")
