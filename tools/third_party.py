"""
tools/third_party.py — 換了 Python、Qt 或套件的版本以後，更新授權說明和 tools/parts.json

    python tools/third_party.py

先改好 requirements-build.txt 和 .github/workflows/windows.yml 的版本再跑。需要 git、網路和 Python 3.14，只在換版本時用，程式本身不會用到。
Linux 版的 Python 是另一個專案（python-build-standalone）做的，換版本時 tools/parts.json 的 python_build 也要改。
做三件事：到 Qt 和 Python 的官方原始碼查裡面各自帶了什麼、哪一版；把授權原文存進 licenses/；重寫 licenses/THIRD-PARTY-NOTICES.txt。
Qt 多帶了沒看過的東西會停下來，請先在 tools/parts.json 補上它是做什麼的。
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tools import ubuntu  # noqa: E402
from tools.sbom import PARTS, pins  # noqa: E402

LICENSES = ROOT / "licenses"
RAW = "https://raw.githubusercontent.com/"
LINE = "\n" + "=" * 78 + "\n"
QT_REPOS, QT_MODULES = ("qtbase", "qtsvg", "qtimageformats"), ("qtcore", "qtgui", "qtdbus", "qtsvg", "qtimageformats")


def fetch(path: str) -> str:
    with urllib.request.urlopen(RAW + path, timeout=60) as r:
        return r.read().decode("utf-8").replace("\r\n", "\n")


def text_of(value) -> str:
    return "\n".join(value) if isinstance(value, list) else value or ""


def qt(version: str, parts: dict) -> str:
    """讀 Qt 每個資料夾裡的 qt_attribution.json。"""
    found, body = {}, []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        for repo in QT_REPOS:
            at = Path(tmp) / repo
            subprocess.run(["git", "-c", "advice.detachedHead=false", "clone", "-q", "--depth", "1", "--filter=blob:none", "--no-checkout",
                            "-b", f"v{version}", f"https://github.com/qt/{repo}", str(at)], check=True)

            def git(*args: str, at: Path = at) -> str:
                return subprocess.run(["git", *args], cwd=at, check=True, capture_output=True, encoding="utf-8").stdout
            for name in (n for n in git("ls-tree", "-r", "--name-only", "HEAD").splitlines() if n.endswith("qt_attribution.json")):
                data = json.loads(git("show", f"HEAD:{name}"), strict=False)
                for a in data if isinstance(data, list) else [data]:
                    if a.get("QDocModule") not in QT_MODULES or a["Id"] in PARTS["not_in_app"]:
                        continue
                    files = a.get("LicenseFiles") or [a["LicenseFile"]] if a.get("LicenseFile") or a.get("LicenseFiles") else []
                    base = Path(name).parent.as_posix()
                    paths = [_flat(f"{base}/{f}") for f in files] or [f"LICENSES/{one}.txt" for one in re.split(r" (?:AND|OR) ", a["LicenseId"])]
                    found[a["Id"]] = a, [git("show", f"HEAD:{p}") for p in paths]
    if new := [i for i in found if f"qt/{i}" not in parts]:
        raise SystemExit(f"Qt {version} 多了這些，請先寫進 tools/parts.json：{', '.join(new)}")
    if gone := [i for i in parts if i.startswith("qt/") and i[3:] not in found]:
        raise SystemExit(f"Qt {version} 已經沒有這些，請從 tools/parts.json 拿掉：{', '.join(gone)}")
    for i, (a, texts) in found.items():
        p = parts[f"qt/{i}"]
        p["name"], p["license"] = a["Name"], a["LicenseId"]
        p.pop("version", None)
        p.pop("purl", None)
        if v := (a.get("Version") or "").removeprefix("Revision ").removeprefix("v"):
            p["version"] = v
        purl = a.get("PURL")
        if purl := purl[0] if isinstance(purl, list) else purl:
            p["purl"] = purl.replace("$<VERSION_DASHED>", v.replace(".", "-")).replace("$<VERSION>", a.get("Version") or "")
        body.append(f"{a['Name']}{' ' + v if v else ''}\nLicense: {a['LicenseId']}\n{text_of(a.get('Copyright'))}\n\n" + "\n\n".join(t.strip() for t in texts))
    return (f"Third-party code inside Qt {version}\n\nQt is built from the parts below. This list and the license texts come from the\n"
            f"qt_attribution.json files in Qt's own source code (qtbase, qtsvg, qtimageformats).\n" + LINE + ("\n" + LINE).join(body) + "\n")


def _flat(path: str) -> str:
    out: list[str] = []
    for one in path.split("/"):
        if one == "..":
            out.pop()
        elif one != ".":
            out.append(one)
    return "/".join(out)


def python(version: str, parts: dict) -> str:
    """Python 官方的元件清單：external 是打包時才放進來的，sbom 是原始碼裡本來就有的。"""
    have = {}
    for name in ("sbom", "externals"):
        for p in json.loads(fetch(f"python/cpython/v{version}/Misc/{name}.spdx.json"))["packages"]:
            have[p["name"]] = p["versionInfo"]
    parts["python"]["version"] = version
    for i in ("openssl", "expat", "libffi", "zlib-ng", "bzip2", "xz", "zstd", "mpdecimal", "hacl-star"):
        parts[i]["version"] = have[i]
    v = {i: parts[i]["version"] for i in parts if "version" in parts[i]}
    deps = "python/cpython-source-deps/"
    body = [f"{name} {v[i]}\n\n" + fetch(path).strip() for i, name, path in (
        ("expat", "Expat", f"python/cpython/v{version}/Modules/expat/COPYING"), ("zlib-ng", "zlib-ng", f"{deps}zlib-ng-{v['zlib-ng']}/LICENSE.md"),
        ("mpdecimal", "mpdecimal", f"{deps}mpdecimal-{v['mpdecimal']}/COPYRIGHT.txt"), ("xz", "XZ Utils (liblzma)", f"{deps}xz-{v['xz']}/COPYING"),
        ("hacl-star", "HACL*", f"hacl-star/hacl-star/{v['hacl-star']}/LICENSE"))]
    return (f"Third-party code inside Python {version}\n\nbzip2, libffi, Zstandard and OpenSSL are covered in LICENSE.txt. These are the others.\n"
            + LINE + ("\n" + LINE).join(body) + "\n")


def linux(tag: str, parts: dict) -> str:
    """只有 Linux 版才有的。"""
    base = f"astral-sh/python-build-standalone/{tag}/"
    have = json.loads(fetch(base + "pythonbuild/downloads.json"))
    for name, i in (("zlib", "zlib"), ("uuid", "libuuid")):
        parts[i]["version"] = have[name]["version"]
    for i in ("libffi", "xz"):
        parts[i]["linux"]["version"] = have[i]["version"]
    for name, i in (("openssl-3.5", "openssl"), ("expat", "expat"), ("bzip2", "bzip2"), ("mpdecimal", "mpdecimal"), ("zstd", "zstd")):
        if have[name]["version"] != parts[i]["version"]:
            raise SystemExit(f"Linux 版的 {i} 是 {have[name]['version']}，Windows 版是 {parts[i]['version']}：請在 tools/parts.json 補上 linux")
    v = {i: parts[i]["linux"]["version"] if "linux" in parts[i] else parts[i]["version"] for i in ("zlib", "libuuid", "libffi", "xz", "icu")}
    body = [(f"{parts[i]['name']} {v[i]}", fetch(path)) for i, path in (
        ("zlib", base + "LICENSE.zlib.txt"), ("libuuid", base + "LICENSE.libuuid.txt"), ("libffi", base + "LICENSE.libffi.txt"),
        ("xz", base + "LICENSE.liblzma.txt"), ("icu", f"unicode-org/icu/release-{v['icu'].replace('.', '-')}/icu4c/LICENSE"))]
    body += [(f"{p['name']} {p['version']}", ubuntu.license_of(p)) for p in parts.values() if "deb" in p]
    return ("Third-party code that only the Linux version of MangaGet contains\n\n"
            "The parts from libxcb and libxkbcommon are unmodified files from Ubuntu 22.04.\n"
            + LINE + ("\n" + LINE).join(f"{name}\n\n{text.strip()}" for name, text in body) + "\n")


NOTICES = """Third-party software bundled with MangaGet
==========================================

MangaGet itself is released under the MIT License (see LICENSE.txt).
The packages below keep their own licenses. License files shipped with
each package are in the folders next to this file.

{app}

Inside Python (license texts: Python\\LICENSE.txt and Python\\THIRD-PARTY.txt)

{python}

Inside Qt (license texts: Qt\\THIRD-PARTY.txt)

{qt}

From Microsoft (redistributable files, under Microsoft's own terms)

Microsoft Visual C++ Runtime, used by Python and Qt
Microsoft Universal C Runtime

Only in the Linux version (license texts: Linux\\THIRD-PARTY.txt and Qt\\THIRD-PARTY.txt)

{linux}

The Linux version does not contain zlib-ng, the three parts from Microsoft, or the parts of Qt for Windows.

Changes made to third-party code
  OpenCC character tables: in core/hanzi_data.py, trimmed and edited.
  keiyoushi/extensions-source: decode() in plugins/goda.py, rewritten in Python
  from its Kotlin code. Copyright 2015 Javier Tomás. Same license text as
  OpenCC\\LICENSE.

PyInstaller is GPLv2-or-later with a special exception which allows to use
PyInstaller to build and distribute non-free programs (including commercial ones).

PySide6 / Qt for Python is used under the LGPLv3. Its libraries are included
unmodified as separate files in _internal/PySide6 and _internal/shiboken6, so you
can replace them with your own build.
  License text: PySide6\\LGPL-3.0.txt and PySide6\\GPL-3.0.txt
  Source code:  https://code.qt.io/cgit/pyside/pyside-setup.git/
                https://download.qt.io/official_releases/QtForPython/
"""


def notices(parts: dict) -> str:
    fixed = pins()

    def lines(group: str) -> str:
        return listed(p for p in parts.values() if p["group"] == group and p.get("only") != "linux")

    def listed(some) -> str:
        return "\n".join(f"{p['name']}{' ' + v if (v := p.get('version') or fixed.get(p.get('pypi', '').lower())) else ''} - {p['license']}" for p in some)
    python_, *inside = lines("Inside Python").splitlines()
    return NOTICES.format(app=python_ + "\n" + lines("MangaGet"), python="\n".join(inside), qt=lines("Inside Qt"),
                          linux=listed({**p, **p.get("linux", {})} for p in parts.values() if p.get("only") == "linux" or "linux" in p))


def main() -> None:
    parts = {p["id"]: p for p in PARTS["parts"]}
    PARTS["python"] = re.search(r'python-version: "([\d.]+)"', (ROOT / ".github/workflows/windows.yml").read_text(encoding="utf-8"))[1]
    PARTS["qt"] = pins()["pyside6"]
    texts = {"Python/THIRD-PARTY.txt": python(PARTS["python"], parts), "Qt/THIRD-PARTY.txt": qt(PARTS["qt"], parts)}
    texts["Linux/THIRD-PARTY.txt"] = linux(PARTS["python_build"], parts)
    texts |= {"THIRD-PARTY-NOTICES.txt": notices(parts), "PyYAML/LIBYAML-LICENSE.txt": fetch(f"yaml/libyaml/{parts['libyaml']['version']}/License")}
    for name, text in texts.items():
        (LICENSES / name).parent.mkdir(exist_ok=True)
        (LICENSES / name).write_text(text, encoding="utf-8", newline="\n")
    rows = ",\n".join("  " + json.dumps(p, ensure_ascii=False) for p in parts.values())
    head = "".join(f" {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)},\n" for k, v in PARTS.items() if k != "parts")
    (ROOT / "tools/parts.json").write_text(f'{{\n{head} "parts": [\n{rows}\n ]\n}}\n', encoding="utf-8", newline="\n")
    print(f"Python {PARTS['python']}、Qt {PARTS['qt']}：{len(parts)} 個元件")


if __name__ == "__main__":
    main()
