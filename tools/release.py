"""
tools/release.py — 打包成發布用的檔案。在 Windows 上做 .zip，在 Linux 上做 .tar.gz

    python tools/release.py

先查用到的元件有沒有已知的漏洞，有還沒處理的就停（tools/vulns.py）。
再做六件事：用 MangaGet.spec 打包、放進授權檔、看執行檔的名稱和版本對不對、把打包好的程式真的打開來檢查、
壓成 dist/MangaGet-vNN-windows-x64.zip 或 dist/MangaGet-vNN-linux-x64.tar.gz、做出成分表（tools/sbom.py）。
Linux 沒有名稱和版本可以看，改看最舊能在哪個系統打開。Linux 的 Python 要用 uv 裝的那一種（見 docs/DEVELOPMENT-TW.md）。
自己的電腦和 GitHub 自動打包（.github/workflows/windows.yml）用的是同一支，做出來才會一樣。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core import VERSION  # noqa: E402
from tools import sbom, ubuntu, vulns  # noqa: E402

APP = ROOT / "dist" / "MangaGet"
WINDOWS = sys.platform == "win32"
ZIP = ROOT / "dist" / f"MangaGet-v{VERSION}-{'windows-x64.zip' if WINDOWS else 'linux-x64.tar.gz'}"
GUI, CLI = ("MangaGet.exe", "mangaget-cli.exe") if WINDOWS else ("MangaGet", "mangaget-cli")
WINDOWS_ONLY = {"pefile", "pywin32-ctypes"}         # 只有在 Windows 打包才會裝
OLDEST = (2, 34)        # Linux 最底層的 glibc 要用系統的，這是最舊的一版：RHEL 9、Ubuntu 22.04、Debian 12 都有。PySide6 本身就要這麼新

# 不帶、要用系統上的。有圖形桌面的 Linux 都有：最底層的、X11 的核心、顯示卡、字型、桌面的溝通管道
FROM_SYSTEM = {"libc", "libm", "libdl", "libpthread", "librt", "libutil", "libstdc++", "libgcc_s", "ld-linux-x86-64", "libz", "libzstd",
               "libX11", "libX11-xcb", "libxcb", "libxcb-glx", "libxcb-randr", "libxcb-render", "libxcb-shm", "libxcb-sync", "libxcb-xfixes",
               "libEGL", "libGL", "libGLX", "libOpenGL", "libfontconfig", "libfreetype", "libdbus-1", "libglib-2.0", "libgthread-2.0"}


def check_versions() -> None:
    """查漏洞和成分表看的是寫下來的版本，要跟真的裝著的一樣。"""
    wrong = [f"{name} 裝的是 {have}，要 {want}" for name, want in sbom.pins().items()
             if (WINDOWS or name not in WINDOWS_ONLY) and (have := metadata.version(name)) != want]
    # 沒寫在 requirements-build.txt 的，每次會裝到當天最新的，不知道換了什麼。PySide6 拆成的那幾個，它自己有固定版本
    loose = {re.sub(r"[-_.]+", "-", d.name).lower() for d in metadata.distributions()} - {re.sub(r"[-_.]+", "-", n) for n in sbom.pins()}
    wrong += [f"{name} 沒有固定版本" for name in sorted(loose - {"pip", "ruff"}) if not name.startswith(("pyside6-", "shiboken6"))]
    if (now := ".".join(map(str, sys.version_info[:3]))) != sbom.PARTS["python"]:
        wrong.append(f"Python 是 {now}，要 {sbom.PARTS['python']}")
    if not WINDOWS:             # 同一版 Python，不同人做的裡面帶的東西不一樣。成分表寫的是這一種
        made = Path(sys.base_prefix) / "BUILD"
        if (tag := made.read_text(encoding="ascii").strip() if made.is_file() else "別的地方來的") != sbom.PARTS["python_build"]:
            wrong.append(f"Python 是 {tag}，要 uv 裝的 {sbom.PARTS['python_build']}")
    if wrong:
        raise SystemExit("版本不對，請用乾淨的環境跑 pip install -r requirements-build.txt：\n" + "\n".join(wrong))


def build() -> None:
    if not WINDOWS:
        ubuntu.take(sbom.components(), ROOT / "build" / "linux-libs")
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", *(["--clean"] if WINDOWS else []), str(ROOT / "MangaGet.spec")],
                   cwd=ROOT, check=True)
    shutil.copy2(ROOT / "LICENSE", APP / "LICENSE.txt")
    shutil.copytree(ROOT / "licenses", APP / "licenses", dirs_exist_ok=True)


def _holder(app: Path) -> str:
    """現在在跑的那一個的程式編號。鎖檔第一行就是。"""
    return (app / ".lock").read_text(encoding="utf-8", errors="replace").splitlines()[0]


def check_about() -> None:
    """執行檔的「內容」要有名稱和版本，而且是這一版的。空白的程式看起來很可疑。"""
    from PyInstaller.utils.win32.versioninfo import read_version_info_from_executable
    for name in ("MangaGet.exe", "mangaget-cli.exe"):
        info = str(read_version_info_from_executable(str(APP / name)) or "")
        if "'ProductName', 'MangaGet'" not in info.replace('"', "'").replace("u'", "'") or f"'{VERSION}.0'" not in info.replace('"', "'").replace("u'", "'"):
            raise SystemExit(f"{name} 的名稱或版本不對：\n{info}")
    print("名稱和版本：正常")


def check_linux() -> None:
    """在這台打得開，不代表別人的 Linux 也打得開。看兩件事：要不要比較新的系統、有沒有缺了沒帶的檔案。"""
    files = [f for f in APP.rglob("*") if f.is_file() and not f.is_symlink() and (".so" in f.name or f.name in (GUI, CLI))]
    ours, new, missing = {f.name for f in APP.rglob("*.so*")}, [], set()
    for f in files:
        needs = subprocess.run(["objdump", "-p", "-T", str(f)], capture_output=True, text=True, check=False).stdout
        if (most := max((tuple(map(int, v.split("."))) for v in re.findall(r"GLIBC_(\d+\.\d+)", needs)), default=(0, 0))) > OLDEST:
            new.append(f"{f.relative_to(APP)} 要 glibc {most[0]}.{most[1]}")
        missing |= {f"{n}（{f.name} 要用）" for n in re.findall(r"NEEDED +(\S+)", needs) if n not in ours and n.split(".so")[0] not in FROM_SYSTEM}
    if new or missing:
        raise SystemExit("這些檔案在別的 Linux 上會打不開：\n" + "\n".join([*new, *sorted(missing)]))
    print(f"最舊能用的系統是 glibc {OLDEST[0]}.{OLDEST[1]}，沒有缺檔案")


def start(exe: Path) -> subprocess.Popen:
    """打開打包好的程式。Linux 沒有螢幕的話（例如 GitHub）用假的螢幕，要跟真的一樣走 X11。"""
    if WINDOWS:
        return subprocess.Popen([str(exe)])
    if not os.environ.get("DISPLAY") and not shutil.which("xvfb-run"):
        raise SystemExit("沒有螢幕可以打開來檢查，請先裝 xvfb")
    return subprocess.Popen([*([] if os.environ.get("DISPLAY") else ["xvfb-run", "-a"]), str(exe)], start_new_session=True)


def stop(p: subprocess.Popen) -> None:
    if WINDOWS:
        p.kill()
    else:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    p.wait()


def try_it() -> None:
    """在暫存資料夾打開一份，過幾秒還活著、日誌沒有問題才算數。少打包一個檔案，這裡就會抓到。"""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        copy = Path(tmp) / "MangaGet"
        shutil.copytree(APP, copy)
        (copy / "settings.json").write_text(
            json.dumps({"language": "zh", "auto_check": False, "version_check": False}), encoding="utf-8")
        p = start(copy / GUI)
        time.sleep(12)
        code = p.poll()
        stop(p)
        log = copy / "mangaget.log"
        text = log.read_text(encoding="utf-8") if log.exists() else ""
        if code is not None:
            raise SystemExit(f"打包好的程式自己關掉了，結束碼 {code}\n{text}")
        bad = [line for line in text.splitlines() if any(k in line for k in ("[WARNING]", "[ERROR]", "[CRITICAL]"))]
        if bad or f"MangaGet v{VERSION} 啟動" not in text or "載入站台設定: dm5" not in text:
            raise SystemExit("打包好的程式打得開，但日誌有問題：\n" + text)
        print("打開檢查：正常")
        # 沒有視窗的那一條路：指令 → 無頭版 → 回答
        (copy / "settings.json").write_text(json.dumps({"language": "zh", "auto_check": False, "ai": {"on": True}}), encoding="utf-8")
        (copy / "ai_allow.json").unlink(missing_ok=True)    # 不然會當成有人在外面打開 AI 的開關，不理它
        r = subprocess.run([str(copy / CLI), "settings", "--json"], capture_output=True, text=True, timeout=90, check=False)
        if r.returncode or "dm5" not in r.stdout:
            raise SystemExit(f"指令版有問題，結束碼 {r.returncode}\n{r.stdout}\n{r.stderr}\n" + log.read_text(encoding="utf-8"))
        if WINDOWS:
            subprocess.run(["taskkill", "/F", "/T", "/PID", _holder(copy)], capture_output=True, check=False)
        else:
            os.kill(int(_holder(copy)), signal.SIGKILL)
        print("指令檢查：正常")


def pack() -> None:
    ZIP.unlink(missing_ok=True)
    if WINDOWS:
        with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for f in sorted(APP.rglob("*")):
                if f.is_file():
                    z.write(f, Path("MangaGet") / f.relative_to(APP))
    else:                       # tar 會記住「可以執行」，解開就能開；打包的人是誰不用寫進去
        def plain(t: tarfile.TarInfo) -> tarfile.TarInfo:
            t.uid = t.gid = 0
            t.uname = t.gname = ""
            t.mode = 0o755 if t.isdir() or t.mode & 0o100 else 0o644
            return t
        with tarfile.open(ZIP, "w:gz", compresslevel=9) as t:
            t.add(APP, "MangaGet", filter=plain)
    digest = hashlib.sha256(ZIP.read_bytes()).hexdigest()
    print(f"{ZIP.name}  {ZIP.stat().st_size / 1e6:.1f} MB\nSHA-256 {digest}")
    ZIP.with_name(ZIP.name + ".sha256").write_text(f"{digest}  {ZIP.name}\n", encoding="ascii")


if __name__ == "__main__":
    if not WINDOWS and not sys.platform.startswith("linux"):
        raise SystemExit("只能在 Windows 或 Linux 上打包")
    check_versions()
    issues = vulns.check_all()
    build()
    (check_about if WINDOWS else check_linux)()
    try_it()
    pack()
    sbom.write(VERSION, APP, ZIP, issues)
