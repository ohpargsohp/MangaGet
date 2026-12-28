"""給 AI 看的 AGENTS.md、llms.txt，和 SECURITY.md：裡面提到的檔案、指令、連結都要是真的。改版後忘了改，這裡會擋。
docs/AI-SECURITY 的對照表也是：編號、測試、程式，都要跟 tools/guard_check.py 對得上。"""

import re
import shlex
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

import yaml

from core import ai_desk, ai_tools, cli
from core.hanzi import simplified
from core.i18n import use
from core.lang_cn import SIMPLIFIED
from tests.helper import ROOT
from tests.test_i18n import TAIWAN
from tools import diagram, guard_check

REPO = "https://github.com/ohpargsohp/MangaGet"
DOCS = {n: (ROOT / n).read_text(encoding="utf-8") for n in ("AGENTS.md", "llms.txt", "SECURITY.md", "CONTRIBUTING.md")}
RAW = "https://raw.githubusercontent.com/ohpargsohp/MangaGet/main/llms.txt"


def anchors(text: str) -> set[str]:
    """GitHub 幫標題取的錨點。"""
    heads = re.findall(r"(?m)^#+ (.+)$", re.sub(r"(?s)```.*?```", "", text))
    return {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in heads}


class AiDocsTest(unittest.TestCase):
    def test_files_are_real(self):
        for word in re.findall(r"`([\w./-]+)`", DOCS["AGENTS.md"]):
            if "/" in word or word.endswith((".py", ".md", ".txt", ".yaml")):
                self.assertTrue((ROOT / word).exists(), word)

    def test_links_are_real(self):
        for name, text in DOCS.items():
            for path, at in re.findall(r"(?:" + re.escape(REPO) + r"/blob/main/|\]\()(?!http)([\w./-]+)(?:#([\w-]+))?", text):
                self.assertTrue((ROOT / path).is_file(), f"{name}：{path}")
                if at:
                    self.assertIn(at, anchors((ROOT / path).read_text(encoding="utf-8")), f"{name}：{path}#{at}")

    def test_commands_are_real(self):
        self.addCleanup(use, "zh")
        found = [line for line in DOCS["llms.txt"].splitlines() if line.startswith("mangaget-cli ") and "--help" not in line]
        self.assertGreater(len(found), 2)
        for line in found:
            cli.parser().parse_args(shlex.split(line)[1:])
        for module in re.findall(r"(?m)^python -m tests (\w.*?)\s+#", DOCS["AGENTS.md"]):
            for one in module.split():
                self.assertTrue((ROOT / "tests" / f"{one}.py").is_file(), one)
        for path in re.findall(r"(?m)^python -m ruff check (\S+)", DOCS["AGENTS.md"]):
            self.assertTrue((ROOT / path).is_file(), path)
        cls = re.search(r"unittest tests\.test_ai\.(\w+)", DOCS["AGENTS.md"])[1]
        self.assertIn(f"class {cls}(", (ROOT / "tests/test_ai.py").read_text(encoding="utf-8"))

    def test_names_in_the_code_are_real(self):
        for owner, name in ((ai_desk.AiDesk, "act"), (ai_desk.AiDesk, "confirm"), (ai_desk, "one_line"), (ai_tools, "SITE_WORDS")):
            self.assertTrue(hasattr(owner, name) and name in DOCS["AGENTS.md"], name)
        self.assertIn("get_status", ai_tools.NAMES)
        self.assertEqual((cli.OK, cli.FAILED, cli.USAGE, cli.ASKING, cli.PARTLY), (0, 1, 2, 3, 4), "llms.txt 的結束碼也要改")

    def test_linux_steps_match_the_guides(self):
        block = re.search(r"(?s)## Install on Linux.*?```\n(.*?)```", DOCS["llms.txt"])[1]
        for guide in ("docs/GUIDE.md", "docs/GUIDE-TW.md", "docs/GUIDE-CN.md"):
            text = (ROOT / guide).read_text(encoding="utf-8")
            for line in block.splitlines():
                self.assertIn(line, text, guide)

    def test_user_documents(self):
        """三種語言的首頁、使用說明和分工：連結都通，簡體的沒有混進繁體字，按鈕的名字跟畫面上一樣。"""
        texts = {n: (ROOT / n).read_text(encoding="utf-8") for g in ("README*.md", "docs/GUIDE*.md", "docs/CREDITS*.md") for n in
                 (p.relative_to(ROOT).as_posix() for p in ROOT.glob(g))}
        self.assertEqual(len(texts), 9)
        for name, text in texts.items():
            for path, at in re.findall(r"(?:\]\(|src=\"|srcset=\")(?!http)([\w./-]*)(?:#([^)\"]+))?", text):
                to = ((ROOT / name).parent / path).resolve() if path else ROOT / name
                self.assertTrue(to.is_file(), f"{name}：{path}")
                if at:
                    self.assertIn(at, anchors(to.read_text(encoding="utf-8")), f"{name}：{path}#{at}")
        shown = set(SIMPLIFIED.values())
        for name in ("README-CN.md", "docs/GUIDE-CN.md", "docs/CREDITS-CN.md"):
            for line in re.sub(r"(DEVELOPMENT-TW\.md)#[^)]+", r"\1", texts[name]).splitlines():       # 連到繁體文件的標題不算
                if not any(w in line for w in ("繁體", "鬼滅")):      # 語言按鈕、舉例
                    self.assertEqual(simplified(line), line, name)
                self.assertEqual([w for w in TAIWAN if w in line.replace("文档", "")], [], f"{name}：{line}")
            for label in re.findall(r"(?:点|到)\*\*([^*]+)\*\*", texts[name]):
                self.assertTrue(label in shown or label == "回收站" or re.search("→| N ", label), f"{name}：畫面上沒有「{label}」")

    def test_skill(self):
        """給 AI 的技能檔：格式符合 agentskills.io 的規定，裡面的指令都打得出來，工具和指令的對照沒有漏。"""
        self.addCleanup(use, "zh")
        f = ROOT / "skills" / "mangaget" / "SKILL.md"
        _, head, body = f.read_text(encoding="utf-8").split("---\n", 2)
        meta = yaml.safe_load(head)
        self.assertEqual(meta["name"], f.parent.name)
        self.assertTrue(0 < len(meta["description"]) <= 1024 and len(meta["compatibility"]) <= 500)
        lines = [x for block in re.findall(r"(?s)```\n(.*?)```", body) for x in block.splitlines()]
        self.assertGreater(len(lines), 10)
        for line in lines:
            args = cli.parser().parse_args(shlex.split(line)[1:])
            self.assertTrue(line.startswith("mangaget-cli ") and args._json, line)
        table = dict(re.findall(r"(?m)^\| `(\w+)` \| `([\w-]+)` \|$", body))
        self.assertEqual(table, {t["name"]: cli.SHORT.get(t["name"], t["name"].replace("_", "-")) for t in ai_tools.TOOLS})
        for code in range(5):
            self.assertRegex(body, rf"(?m)^\| {code} \| ")
        self.assertIn("MangaGet folder: NOT SET", body, "公開的這一份不能有誰的路徑")
        for name in ("README.md", "README-TW.md", "README-CN.md"):
            self.assertIn("raw.githubusercontent.com/ohpargsohp/MangaGet/main/skills/mangaget/SKILL.md", (ROOT / name).read_text(encoding="utf-8"))

    def test_decisions_in_both_languages(self):
        """中英文兩份要一樣多項、編號連續；別的地方會用編號指過來。"""
        both = [re.findall(r"(?m)^(\d+)\. \*\*", (ROOT / "docs" / n).read_text(encoding="utf-8")) for n in ("DECISIONS.md", "DECISIONS-TW.md")]
        self.assertEqual(both[0], both[1])
        self.assertEqual(both[0], [str(i + 1) for i in range(len(both[0]))])
        self.assertGreaterEqual(len(both[0]), 19)

    def test_security_pages(self):
        """拿來給別人看的證據，不能是舊的：提到的測試要真的有，防護的原文要真的還在。"""
        tests = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "tests").glob("test_*.py"))
        for g in guard_check.GUARDS:
            self.assertEqual((ROOT / g.file).read_text(encoding="utf-8").count(g.old), 1, f"{g.id}：防護改過了，tools/guard_check.py 也要改")
            self.assertNotEqual(g.old, g.new, g.id)
            self.assertIn(f"class {g.test.split('.')[2]}(", tests, g.id)
        for name in ("docs/AI-SECURITY.md", "docs/AI-SECURITY-TW.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertEqual(re.findall(r"(?m)^\| ([A-I]\d) \|", text), [g.id for g in guard_check.GUARDS], name)
            for test in re.findall(r"`(test_\w+)`", text):
                self.assertIn(f"def {test}(", tests, name)
            for path in re.findall(r"`([\w-]+/[\w./-]+)`", text):
                self.assertTrue((ROOT / path).is_file(), f"{name}：{path}")
            for path, at in re.findall(r"\]\((?!http)([\w./-]*)(?:#([^)]+))?\)", text):
                to = (ROOT / "docs" / path).resolve() if path else ROOT / name
                self.assertTrue(to.is_file(), f"{name}：{path}")
                if at:
                    self.assertIn(at, anchors(to.read_text(encoding="utf-8")), f"{name}#{at}")
            cis = text[text.index("CIS MCP Server Benchmark\n"):text.index("CoSAI MCP Security\n")]
            rows = re.findall(r"(?m)^\| (\d+\.[\d.]+) \| [12] \| \**([^|*]+?)\** \|", cis)
            none = re.findall(r"\d+\.\d+(?:\.\d+)?", " ".join(re.findall(r"(?m)^\| (\d[\d.、, ]*) \| [^|]+ \|$", cis)))
            self.assertEqual(len({i for i, _s in rows} | set(none)), 55, "CIS 有 55 條，不能漏")
            told = re.findall(r"(?m)^\| ([^|\d]+) \| (\d+) \|$", cis)
            self.assertEqual(told[-1][1], str(len(none)))
            self.assertEqual({k: int(n) for k, n in told[:-1]}, Counter(state for _i, state in rows), "數字要跟下面的表一樣")
            for g in re.findall(r"[A-I]\d", cis):
                self.assertIn(g, [x.id for x in guard_check.GUARDS])
            for module in re.search(r"(?m)^python -m tests (.+)$", text)[1].split():
                self.assertTrue((ROOT / "tests" / f"{module}.py").is_file(), module)
            self.assertIn(f"{len(ai_tools.TOOLS)} ", text, "工具數改了")
            self.assertIn("九種" if name.endswith("TW.md") else "nine permissions", text)
        self.assertEqual(len(ai_desk.PERMITS), 9, "權限數改了，上面兩份也要改")

    def test_diagrams_come_from_the_tool(self):
        """直接改 SVG 的話，下次重畫就不見了；改了工具忘了重畫，圖就是舊的。"""
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(diagram, "DOCS", Path(tmp)):
            for lang in diagram.WORDS:
                for dark in (False, True):
                    diagram.draw(lang, dark)
                    diagram.draw_site(lang, dark)
            made = {p.name: p.read_bytes() for p in Path(tmp).iterdir()}
        self.assertEqual(len(made), 12)
        for name, data in made.items():
            self.assertEqual((ROOT / "docs" / name).read_text("utf-8"), data.decode("utf-8"), f"{name}：再跑一次 python tools/diagram.py")
        for words in (*diagram.WORDS["cn"].values(), *diagram.SITE_WORDS["cn"].values()):
            self.assertEqual(simplified(str(words)), str(words))

    def test_readme_points_to_it(self):
        for name in ("README.md", "README-TW.md", "README-CN.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn(RAW, text, name)
            self.assertIn(f"badge/MCP-{len(ai_tools.TOOLS)}_tools", text, "工具數改了，徽章也要改")


if __name__ == "__main__":
    unittest.main()
