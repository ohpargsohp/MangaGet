"""
測試不能悄悄不見。AI 改程式改不過時，最省事的做法就是把測試刪掉或放寬，總數看不出來。

跟上一個版本的標籤比：每個測試的名稱要還在，裡面的檢查（assert…）不能變少。真的要拿掉的，在 tests/REMOVED.md 寫一行原因：
    - `test_名稱`：為什麼可以拿掉
搬到別的檔案或類別不算；改名算拿掉一個。看不出來的：迴圈裡少列幾種情況、把檢查改鬆但個數一樣，所以改測試時還是要看過。
"""

import ast
import re
import subprocess
import unittest
from collections import Counter

from tests.helper import ROOT

WHY = ROOT / "tests" / "REMOVED.md"


def checks(source: str) -> Counter:
    """{函式名稱: 裡面有幾個檢查}。同名的加在一起；測試就算沒有檢查也算一個，才看得出不見了。"""
    out: Counter = Counter()

    def walk(body) -> None:
        for node in body:
            if isinstance(node, ast.ClassDef):
                walk(node.body)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                n = sum(isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and bool(re.match(r"assert|fail$", c.func.attr))
                        for c in ast.walk(node)) + sum(isinstance(c, ast.Assert) for c in ast.walk(node))
                if n or node.name.startswith("test"):
                    out[node.name] += n + node.name.startswith("test")
    walk(ast.parse(source).body)
    return out


def lost(before: Counter, now: Counter) -> dict[str, str]:
    return {k: "不見了" if k not in now else f"少了 {n - now[k]} 個檢查" for k, n in before.items() if now[k] < n}


def reasons(text: str) -> dict[str, str]:
    return {m[1]: m[2].strip() for m in re.finditer(r"(?m)^- `(\w+)`：(.*)$", text)}


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, encoding="utf-8", check=True).stdout


class KeptTest(unittest.TestCase):
    def test_nothing_was_quietly_removed(self):
        try:
            tag = git("describe", "--tags", "--abbrev=0", "--match", "v*", "HEAD^").strip()
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("不是完整的 git 專案，沒有上一版可以比")
        before: Counter = Counter()
        for name in git("ls-tree", "-r", "--name-only", tag, "tests").splitlines():
            if name.endswith(".py"):
                before += checks(git("show", f"{tag}:{name}"))
        now = sum((checks(f.read_text(encoding="utf-8")) for f in (ROOT / "tests").rglob("*.py")), Counter())
        self.assertGreater(len(before), 500, "上一版的測試沒有讀到")
        why = reasons(WHY.read_text(encoding="utf-8"))
        bad = [f"{k}：{what}" for k, what in lost(before, now).items() if len(why.get(k, "")) < 8]
        self.assertEqual(bad, [], f"跟 {tag} 比，這些測試變少了。放回去，或在 tests/REMOVED.md 寫原因")

    def test_it_notices(self):
        old = checks("class A:\n def test_a(self):\n  self.assertEqual(1, 1)\n  self.assertTrue(1)\n def test_b(self): pass\n def ok(self): self.assertIn(1, [1])\n")
        self.assertEqual(old, {"test_a": 3, "test_b": 1, "ok": 1})
        moved = "class B:\n def test_b(self): pass\n def ok(self): self.assertIn(1, [1])\nclass C:\n def test_a(self):\n  self.assertEqual(1, 1)\n  self.assertTrue(1)\n"
        self.assertEqual(lost(old, checks(moved)), {}, "搬家不算")
        self.assertEqual(lost(old, checks("class A:\n def test_a(self): self.assertTrue(1)\n def test_c(self): self.assertTrue(1)\n")),
                         {"test_a": "少了 1 個檢查", "test_b": "不見了", "ok": "不見了"}, "補一個新的，不能抵掉舊的")
        self.assertEqual(reasons("- `test_a`：功能整個拿掉了\n- test_b：沒有寫對\n"), {"test_a": "功能整個拿掉了"})


if __name__ == "__main__":
    unittest.main()
