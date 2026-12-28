"""
測試不能悄悄不見。AI 改程式改不過時，最省事的做法就是把測試刪掉或放寬，總數看不出來。

跟上一個版本的標籤比：每個測試的名稱要還在，裡面的檢查（assert…）不能變少。真的要拿掉的，在 tests/REMOVED.md 寫一行原因：
    - `test_名稱`：為什麼可以拿掉
AI 工具和指令也一樣（v68）：上一版收的參數，這一版還要收。寫原因時用 `工具.參數`。
搬到別的檔案或類別不算；改名算拿掉一個。看不出來的：迴圈裡少列幾種情況、把檢查改鬆但個數一樣，所以改測試時還是要看過。
"""

import ast
import importlib
import re
import subprocess
import types
import unittest
from collections import Counter

from tests.helper import ROOT
from core import ai_tools, cli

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


def misplaced(module, source: str) -> list[str]:
    """寫了、但不會被執行到的測試：放在不是 TestCase 的類別裡、放在類別外面、同一個類別裡名稱重複（前面的被蓋掉）。"""
    out = []

    def walk(body, where: str, runs: bool) -> None:
        names = Counter(n.name for n in body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test"))
        out.extend(f"{where}.{k}" for k, n in names.items() if not runs or n > 1)
        for node in body:
            if isinstance(node, ast.ClassDef):
                here = getattr(module, node.name, None) if where == module.__name__ else None
                walk(node.body, f"{where}.{node.name}", isinstance(here, type) and issubclass(here, unittest.TestCase))
    walk(ast.parse(source).body, module.__name__, False)
    return out


def reasons(text: str) -> dict[str, str]:
    return {m[1]: m[2].strip() for m in re.finditer(r"(?m)^- `([\w.]+)`：(.*)$", text)}


def broken(old: dict, new: dict, where: str) -> dict[str, str]:
    """照舊說明寫的參數，新版會不會不收。{哪一個: 怎麼了}。放寬、多一個不用填的都沒關係。"""
    out = {}
    if old.get("type") != new.get("type"):
        out[where] = "型別變了"
    if "enum" in new and "enum" not in old:
        out[where] = "只收幾種了"
    elif gone := [v for v in old.get("enum", ()) if v not in new.get("enum", old.get("enum"))]:
        out[where] = f"不收 {gone} 了"
    for k, tighter in (("maximum", min), ("maxItems", min), ("minimum", max), ("minItems", max)):
        if k in new and (k not in old or tighter(old[k], new[k]) != old[k]):
            out[where] = f"{k} 變嚴了"
    if "properties" in old:
        for k, v in old["properties"].items():
            if k in new.get("properties", {}):
                out |= broken(v, new["properties"][k], f"{where}.{k}")
            else:
                out[f"{where}.{k}"] = "不見了"
        out |= {f"{where}.{k}": "變成一定要填" for k in new.get("required", ()) if k not in old.get("required", ())}
    if "items" in old:
        out |= broken(old["items"], new.get("items", {}), where)
    return out


def tools(source: str) -> dict[str, dict]:
    space: dict = {}
    exec(compile(source, "ai_tools.py", "exec"), space)         # 自己以前的程式，只有資料
    return {t["name"]: t["inputSchema"] for t in space["TOOLS"]}


def table(source: str, name: str) -> dict:
    return next(ast.literal_eval(n.value) for n in ast.parse(source).body
                if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == name)


def typed(schemas: dict[str, dict], short: dict, first: dict) -> dict[str, list[str]]:
    """{工具: 使用者怎麼打}：指令，後面照順序直接打的參數。跟 core/cli.py 的 parser() 一樣。"""
    return {k: [short.get(k, k.replace("_", "-")), *s["required"], *first.get(k, ())] for k, s in schemas.items()}


def retyped(old: dict[str, list[str]], new: dict[str, list[str]]) -> dict[str, str]:
    """照舊的打法，還會不會是同一個意思。後面多一個沒關係；順序對調最糟：不會報錯，但會做錯。"""
    return {k: f"以前打 {' '.join(v)}，現在是 {' '.join(new[k])}" for k, v in old.items() if k in new and new[k][:len(v)] != v}


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, encoding="utf-8", check=True).stdout


class KeptTest(unittest.TestCase):
    def last(self) -> str:
        try:
            return git("describe", "--tags", "--abbrev=0", "--match", "v*", "HEAD^").strip()
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("不是完整的 git 專案，沒有上一版可以比")

    def test_old_calls_still_work(self):
        """別人的排程、Skill、還沒重開的 AI 程式，用的是上一版的工具、參數和指令。"""
        tag, now = self.last(), {t["name"]: t["inputSchema"] for t in ai_tools.TOOLS}
        old = tools(git("show", f"{tag}:core/ai_tools.py"))
        self.assertGreater(len(old), 20, "上一版的工具沒有讀到")
        bad = {k: "不見了" for k in old if k not in now}
        for k in old.keys() & now.keys():
            bad |= broken(old[k], now[k], k)
        source = git("show", f"{tag}:core/cli.py")
        bad |= retyped(typed(old, table(source, "SHORT"), table(source, "FIRST")), typed(now, cli.SHORT, cli.FIRST))
        why = reasons(WHY.read_text(encoding="utf-8"))
        self.assertEqual([f"{k}：{what}" for k, what in sorted(bad.items()) if len(why.get(k, "")) < 8], [],
                         f"跟 {tag} 比，以前的用法會壞掉。改回來，或在 tests/REMOVED.md 寫原因")

    def test_it_notices_what_people_type(self):
        s = {"download": {"required": ["id", "chapters"]}, "list_shelf": {"required": []}}
        old = typed(s, {"list_shelf": "shelf"}, {"list_shelf": ("text",)})
        self.assertEqual(old, {"download": ["download", "id", "chapters"], "list_shelf": ["shelf", "text"]})

        def new(short=None, first=None, **need) -> set:
            return set(retyped(old, typed(s | {k: {"required": v} for k, v in need.items()}, {"list_shelf": "shelf"} | (short or {}),
                                          {"list_shelf": ("text",)} if first is None else first)))
        self.assertEqual(new(first={"list_shelf": ("text", "show")}), set(), "後面多一個沒關係")
        self.assertEqual(new({"download": "dl"}), {"download"}, "本來沒有短名字的，也算改名")
        self.assertEqual(new(download=["chapters", "id"]), {"download"}, "對調")
        self.assertEqual(new(download=["id"]), {"download"}, "變成要用 -- 打")
        self.assertEqual(new(first={}), {"list_shelf"}, "可以不填、但能直接打的")
        for t in ai_tools.TOOLS:                            # typed() 跟真的 parser 要一致
            word, *names = typed({t["name"]: t["inputSchema"]}, cli.SHORT, cli.FIRST)[t["name"]]
            sub = next(a for a in cli.parser()._actions if a.dest == "tool").choices[word]
            self.assertEqual([a.dest for a in sub._actions if not a.option_strings], names)

    def test_it_notices_broken_calls(self):
        text, some = {"type": "string"}, {"type": "array", "items": {"type": "string", "enum": ["a", "b"]}, "maxItems": 9}
        old = {"type": "object", "properties": {"id": text, "n": {"type": "integer", "maximum": 50}, "ids": some}, "required": ["id"]}

        def new(required=("id",), **props) -> dict:
            return broken(old, {"type": "object", "properties": {k: v for k, v in (old["properties"] | props).items() if v}, "required": list(required)}, "t")
        self.assertEqual(new(more=text, n={"type": "integer", "maximum": 99}), {}, "多一個不用填的、放寬，都沒關係")
        self.assertEqual(new(id=None), {"t.id": "不見了"})
        self.assertEqual(new(("id", "n")), {"t.n": "變成一定要填"})
        self.assertEqual(new(("id", "x"), x=text), {"t.x": "變成一定要填"})
        self.assertEqual(new(id={"type": "integer"}), {"t.id": "型別變了"})
        self.assertEqual(new(n={"type": "integer", "maximum": 20}), {"t.n": "maximum 變嚴了"})
        self.assertEqual(new(id=text | {"minItems": 1}), {"t.id": "minItems 變嚴了"})
        self.assertEqual(new(ids=some | {"items": {"type": "string", "enum": ["a"]}}), {"t.ids": "不收 ['b'] 了"})
        self.assertEqual(new(id=text | {"enum": ["a"]}), {"t.id": "只收幾種了"})

    def test_nothing_was_quietly_removed(self):
        tag = self.last()
        before: Counter = Counter()
        for name in git("ls-tree", "-r", "--name-only", tag, "tests").splitlines():
            if name.endswith(".py"):
                before += checks(git("show", f"{tag}:{name}"))
        now = sum((checks(f.read_text(encoding="utf-8")) for f in (ROOT / "tests").rglob("*.py")), Counter())
        self.assertGreater(len(before), 500, "上一版的測試沒有讀到")
        why = reasons(WHY.read_text(encoding="utf-8"))
        bad = [f"{k}：{what}" for k, what in lost(before, now).items() if len(why.get(k, "")) < 8]
        self.assertEqual(bad, [], f"跟 {tag} 比，這些測試變少了。放回去，或在 tests/REMOVED.md 寫原因")

    def test_every_test_is_run(self):
        """v69 有一個測試放錯類別，從來沒跑過，畫面上卻是「全部通過」。"""
        bad = []
        for f in sorted((ROOT / "tests").glob("test_*.py")):
            bad += misplaced(importlib.import_module(f"tests.{f.stem}"), f.read_text(encoding="utf-8"))
        self.assertEqual(bad, [], "這些測試不會被執行到")

    def test_it_notices_misplaced_tests(self):
        source = ("import unittest\nclass Fake:\n def test_a(self): pass\n def ok(self): pass\nclass T(unittest.TestCase):\n"
                  " def test_b(self): pass\n def test_c(self): pass\n def test_c(self): pass\n class In:\n  def test_d(self): pass\n"
                  "class Sub(T):\n def test_e(self): pass\ndef test_f(): pass\n")
        module = types.ModuleType("m")
        exec(source, vars(module))
        self.assertEqual(sorted(misplaced(module, source)), ["m.Fake.test_a", "m.T.In.test_d", "m.T.test_c", "m.test_f"])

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
