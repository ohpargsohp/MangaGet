"""
tools/push.py — 測過、打包過，才推上 GitHub 的 main。都在自己的電腦上跑，GitHub 上不跑測試

    python tools/push.py             做完就推
    python tools/push.py v1.1.2      發布：連標籤一起推
    python tools/push.py --check     只做，不推

只改文件    檢查文件（tests/test_docs.py，一秒左右）→ 推
改到程式    全部的測試 → 查漏洞、打包、把打包好的程式打開來檢查（tools/release.py）→ 推
發布        全部的測試 → 拿掉防護試試看（tools/guard_check.py）→ 打包 → 連標籤推。
            接著 GitHub 用同一支 release.py 打包、簽名、放進草稿；維護者按下 Publish，MCP 目錄就會自動登記

哪一步沒過就停，不推。每一步的結果留在 dist/push.txt。
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / "dist" / "push.txt"
PICTURES = (".svg", ".webp", ".png")


def is_document(path: str) -> bool:
    """改了它，程式的行為不會變。認不得的一律當成程式。"""
    if path in ("llms.txt", "LICENSE"):
        return True
    if "/" not in path or path.startswith("skills/"):
        return path.endswith(".md")
    return path.startswith("docs/") and path.endswith((".md", *PICTURES))


def steps(changed: list[str], tags: list[str]) -> dict[str, list[str]]:
    """要做哪幾步，照順序。"""
    if changed and not tags and all(map(is_document, changed)):
        return {"檢查文件": ["-m", "tests", "test_docs"]}
    guard = {"拿掉防護試試看": ["tools/guard_check.py"]} if tags else {}
    return {"全部的測試": ["-m", "tests"]} | guard | {"查漏洞、打包、打開檢查": ["tools/release.py"]}


def run(command: list[str], report: list[str]) -> bool:
    """邊跑邊顯示，同時記進報告。回傳有沒有過。"""
    p = subprocess.Popen([sys.executable, *command], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         env=dict(os.environ, PYTHONUTF8="1"), encoding="utf-8", errors="replace")
    for line in p.stdout:
        print(line, end="", flush=True)
        report.append(line)
    return p.wait() == 0


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, encoding="utf-8").stdout.strip()


def main(args: list[str]) -> int:
    only_check, tags = "--check" in args, [a for a in args if a != "--check"]
    if git("status", "--porcelain"):
        print("還有沒提交的修改。先提交，測的和推的才會是同一份。")
        return 1
    if not importlib.util.find_spec("ruff"):
        print("沒有裝 ruff，程式碼檢查會被跳過：pip install ruff")
        return 1
    head = git("rev-parse", "HEAD")
    for tag in tags:
        if git("rev-parse", f"{tag}^{{commit}}") != head:
            print(f"標籤 {tag} 不在現在這一版上。")
            return 1
    git("fetch", "--quiet", "origin", "main")
    changed = git("-c", "core.quotepath=off", "diff", "--name-only", "--no-renames", "FETCH_HEAD", "HEAD").splitlines()
    if not changed and not tags and not only_check:
        print("沒有要推的東西。")
        return 0
    todo = steps(changed, tags)
    if sys.platform != "win32" and any("tools/release.py" in c for c in todo.values()):
        print("改到程式的話，推之前要在 Windows 上打包過。這裡可以先跑 python -m tests 和 python tools/release.py。")
        return 1
    report, results, failed = [], [], ""
    for name, command in todo.items():
        print(f"\n=== {name}", flush=True)
        report.append(f"\n=== {name}\n")
        start, ok = time.monotonic(), run(command, report)
        results.append(f"{'通過' if ok else '沒過'}  {name}  {time.monotonic() - start:.0f} 秒")
        if not ok:
            failed = name
            break
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {head}\n" + "\n".join(results) + "\n" + "".join(report), encoding="utf-8")
    print("\n" + "\n".join(results))
    if failed:
        print(f"「{failed}」沒過，沒有推。")
        return 1
    if git("status", "--porcelain") or git("rev-parse", "HEAD") != head:
        print("做到一半檔案被改了，沒有推。再跑一次。")
        return 1
    if not only_check:
        git("push", "--atomic", "origin", f"{head}:refs/heads/main", *(f"refs/tags/{t}" for t in tags))
        print("推好了：main" + "".join(f"、{t}" for t in tags))
        if tags:
            print("GitHub 正在打包，好了會放進草稿：https://github.com/ohpargsohp/MangaGet/releases")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
