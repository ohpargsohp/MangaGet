"""
python -m tests：好幾組測試同時跑，比 unittest discover 一項一項排隊快很多。
每個測試類別自己一個程式，互不影響；其中一個整個當掉，也看得出是哪一組、停在哪一行。
只跑某些：python -m tests test_bulk test_window
有裝 ruff 的話，會先檢查程式碼有沒有明顯寫錯的地方。
"""

import importlib.util
import os
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def groups(names: list[str]) -> list[str]:
    found: dict[str, int] = {}

    def walk(suite) -> None:
        for t in suite:
            if isinstance(t, unittest.TestSuite):
                walk(t)
            else:
                # 檔案匯入失敗時 unittest 會給一個 _FailedTest，直接用檔名跑，才看得到原因
                name = "tests." + t.id().split("loader._FailedTest.")[-1].removeprefix("tests.") if "_FailedTest" in t.id() else t.id().rsplit(".", 1)[0]
                found[name] = found.get(name, 0) + 1
    names = names or sorted(f.stem for f in (ROOT / "tests").glob("test_*.py"))
    walk(unittest.defaultTestLoader.loadTestsFromNames([n if n.startswith("tests.") else f"tests.{n}" for n in names]))
    return sorted(found, key=found.get, reverse=True)       # 多的先跑，最後才不會剩一個大的


def run(name: str) -> tuple[str, int, str, float]:
    start = time.monotonic()
    env = dict(os.environ, PYTHONUTF8="1", PYTHONFAULTHANDLER="1")
    p = subprocess.run([sys.executable, "-m", "unittest", "-v", name], cwd=ROOT, env=env, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, encoding="utf-8", errors="replace")
    return name, p.returncode, p.stdout, time.monotonic() - start


def lint() -> bool:
    """用 ruff 看有沒有明顯寫錯的地方。沒裝就跳過（pip install ruff）。回傳有沒有過。"""
    if not importlib.util.find_spec("ruff"):
        print("略過 ruff 檢查：沒有安裝（pip install ruff）", flush=True)
        return True
    p = subprocess.run([sys.executable, "-m", "ruff", "check", "."], cwd=ROOT, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, encoding="utf-8", errors="replace")
    print("ok           ruff 檢查" if p.returncode == 0 else f"FAIL         ruff 檢查\n{p.stdout}", flush=True)
    return p.returncode == 0


def main() -> int:
    bad = [] if lint() else ["ruff 檢查"]
    todo, start = groups(sys.argv[1:]), time.monotonic()
    with ThreadPoolExecutor(max(2, os.cpu_count() or 2)) as pool:
        for job in as_completed([pool.submit(run, n) for n in todo]):
            name, code, out, took = job.result()
            print(f"{'ok  ' if code == 0 else 'FAIL'} {took:5.0f}s  {name}", flush=True)
            if code:
                bad.append(name)
                print(f"（結束代碼 {code}）\n{out}", flush=True)
    print(f"\n{len(todo)} 組，{time.monotonic() - start:.0f} 秒" + ("，沒過的：" + "、".join(bad) if bad else "，全部通過"))
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
