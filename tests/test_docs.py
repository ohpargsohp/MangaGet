"""給 AI 看的 AGENTS.md、llms.txt，和 SECURITY.md：裡面提到的檔案、指令、連結都要是真的。改版後忘了改，這裡會擋。"""

import re
import shlex
import unittest

from tests.helper import ROOT
from core import ai_desk, ai_tools, cli
from core.i18n import use

REPO = "https://github.com/ohpargsohp/MangaGet"
DOCS = {n: (ROOT / n).read_text(encoding="utf-8") for n in ("AGENTS.md", "llms.txt", "SECURITY.md")}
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
        for guide in ("docs/GUIDE.md", "docs/GUIDE-TW.md"):
            text = (ROOT / guide).read_text(encoding="utf-8")
            for line in block.splitlines():
                self.assertIn(line, text, guide)

    def test_readme_points_to_it(self):
        for name in ("README.md", "README-TW.md"):
            self.assertIn(RAW, (ROOT / name).read_text(encoding="utf-8"), name)


if __name__ == "__main__":
    unittest.main()
