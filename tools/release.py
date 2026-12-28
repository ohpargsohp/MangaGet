"""
tools/release.py — 打包成發布用的 zip（只在 Windows 上執行）

    python tools/release.py

先查用到的元件有沒有已知的漏洞，有還沒處理的就停（tools/vulns.py）。
再做六件事：用 MangaGet.spec 打包、放進授權檔、看執行檔的名稱和版本對不對、把打包好的程式真的打開來檢查、
壓成 dist/MangaGet-vNN-windows-x64.zip、做出成分表（tools/sbom.py）。
自己的電腦和 GitHub 自動打包（.github/workflows/windows.yml）用的是同一支，做出來才會一樣。
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core import VERSION  # noqa: E402
from tools import sbom, vulns  # noqa: E402

APP = ROOT / "dist" / "MangaGet"
ZIP = ROOT / "dist" / f"MangaGet-v{VERSION}-windows-x64.zip"


def check_versions() -> None:
    """查漏洞和成分表看的是寫下來的版本，要跟真的裝著的一樣。"""
    wrong = [f"{name} 裝的是 {have}，要 {want}" for name, want in sbom.pins().items() if (have := metadata.version(name)) != want]
    # 沒寫在 requirements-build.txt 的，每次會裝到當天最新的，不知道換了什麼。PySide6 拆成的那幾個，它自己有固定版本
    loose = {re.sub(r"[-_.]+", "-", d.name).lower() for d in metadata.distributions()} - {re.sub(r"[-_.]+", "-", n) for n in sbom.pins()}
    wrong += [f"{name} 沒有固定版本" for name in sorted(loose - {"pip", "ruff"}) if not name.startswith(("pyside6-", "shiboken6"))]
    if (now := ".".join(map(str, sys.version_info[:3]))) != sbom.PARTS["python"]:
        wrong.append(f"Python 是 {now}，要 {sbom.PARTS['python']}")
    if wrong:
        raise SystemExit("版本不對，請用乾淨的環境跑 pip install -r requirements-build.txt：\n" + "\n".join(wrong))


def build() -> None:
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", str(ROOT / "MangaGet.spec")],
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


def try_it() -> None:
    """在暫存資料夾打開一份，過幾秒還活著、日誌沒有問題才算數。少打包一個檔案，這裡就會抓到。"""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        copy = Path(tmp) / "MangaGet"
        shutil.copytree(APP, copy)
        (copy / "settings.json").write_text(
            json.dumps({"language": "zh", "auto_check": False, "version_check": False}), encoding="utf-8")
        p = subprocess.Popen([str(copy / "MangaGet.exe")])
        time.sleep(12)
        code = p.poll()
        p.kill()
        p.wait()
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
        r = subprocess.run([str(copy / "mangaget-cli.exe"), "settings", "--json"], capture_output=True, text=True, timeout=90, check=False)
        if r.returncode or "dm5" not in r.stdout:
            raise SystemExit(f"指令版有問題，結束碼 {r.returncode}\n{r.stdout}\n{r.stderr}\n" + log.read_text(encoding="utf-8"))
        subprocess.run(["taskkill", "/F", "/T", "/PID", _holder(copy)], capture_output=True, check=False)
        print("指令檢查：正常")


def pack() -> None:
    ZIP.unlink(missing_ok=True)
    with zipfile.ZipFile(ZIP, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(APP.rglob("*")):
            if f.is_file():
                z.write(f, Path("MangaGet") / f.relative_to(APP))
    digest = hashlib.sha256(ZIP.read_bytes()).hexdigest()
    print(f"{ZIP.name}  {ZIP.stat().st_size / 1e6:.1f} MB\nSHA-256 {digest}")
    ZIP.with_suffix(".zip.sha256").write_text(f"{digest}  {ZIP.name}\n", encoding="ascii")


if __name__ == "__main__":
    if sys.platform != "win32":
        raise SystemExit("只能在 Windows 上打包")
    check_versions()
    issues = vulns.check(sbom.components())
    build()
    check_about()
    try_it()
    pack()
    sbom.write(VERSION, APP, ZIP, issues)
