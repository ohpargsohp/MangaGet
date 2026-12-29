"""發布用的工具：查漏洞、成分表、授權說明。不連網路，查到什麼都是假的。"""

import contextlib
import hashlib
import io
import json
import re
import tarfile
import unittest
import zipfile
from unittest import mock

from tests.helper import ROOT, Case
from tools import connector, push, sbom, ubuntu, vulns

QT_BUG = {"containers": {"cna": {"title": "SVG", "descriptions": [{"value": "x"}], "affected": [
    {"modules": ["qtsvg"], "versions": [{"status": "affected", "version": "6.9.0", "lessThan": "6.11.2"}, {"status": "unknown", "version": "0"}]}]}}}


class VulnsTest(Case):
    """假的 OSV、NVD、CVE、PyPI。osv 的鍵是（名稱, 版本）。"""

    def ask(self, osv: dict, *, nvd: tuple = ("CVE-2023-4863",)):
        def answer(url, body=None):
            if "osv.dev" in url:
                return {"vulns": osv.get((body["package"]["name"], body["version"]), [])}
            if "sourceIdentifier" in url:
                return {"vulnerabilities": [{"cve": {"id": "CVE-2026-8168"}}]}
            if "nvd" in url:
                hits = nvd if url.endswith("1.3.0") else ()
                return {"vulnerabilities": [{"cve": {"id": i, "descriptions": [{"value": "x"}]}} for i in hits]}
            return QT_BUG if "cveawg" in url else {"info": {"version": "9.9"}}
        return mock.patch.object(vulns, "ask", answer)

    PROBED = {("urllib3", "2.6.3"): [{"id": "GHSA-1"}], ("https://github.com/openssl/openssl", "openssl-3.0.18"): [{"id": "CVE-1"}],
              ("openssl", "3.0.2-0ubuntu1"): [{"id": "UBUNTU-1"}]}
    PART = {"id": "idna", "name": "idna", "version": "3.22", "pypi": "idna"}

    def setUp(self):
        super().setUp()
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def test_a_new_problem_stops_the_release(self):
        found = {**self.PROBED, ("idna", "3.22"): [{"id": "GHSA-9", "aliases": ["CVE-9"]}, {"id": "PYSEC-9", "aliases": ["CVE-9"]}]}
        with self.ask(found), mock.patch.object(vulns, "KNOWN", []):
            self.assertEqual(len(vulns.look_up([self.PART])["idna"]["bad"]), 1, "同一個漏洞兩個編號，只算一個")
            with self.assertRaisesRegex(SystemExit, "還沒處理"):
                vulns.check([self.PART])
        why = [{"part": "idna", "version": "3.22", "ids": ["CVE-9"], "why": "碰不到"}]
        with self.ask(found), mock.patch.object(vulns, "KNOWN", why):
            self.assertEqual(vulns.check([self.PART])["idna"]["known"][0]["why"], "碰不到")
            newer = {**self.PART, "version": "3.23"}
        with self.ask({**found, ("idna", "3.23"): [{"id": "CVE-9"}]}), mock.patch.object(vulns, "KNOWN", why), self.assertRaises(SystemExit):
            vulns.check([newer])                            # 原因只對寫的那一版有效

    def test_finding_nothing_must_mean_it_was_really_checked(self):
        with self.ask({}), self.assertRaisesRegex(SystemExit, "查漏洞的方法壞了"):
            vulns.check([self.PART])
        with self.ask(self.PROBED, nvd=()), self.assertRaisesRegex(SystemExit, "查漏洞的方法壞了"):
            vulns.check([self.PART])
        for gone in self.PROBED:
            with self.ask({k: v for k, v in self.PROBED.items() if k != gone}), self.assertRaisesRegex(SystemExit, "查漏洞的方法壞了"):
                vulns.check([self.PART])
        with mock.patch.object(vulns.urllib.request, "urlopen", side_effect=OSError("no")), mock.patch.object(vulns.time, "sleep"), \
                self.assertRaisesRegex(SystemExit, "沒有查成功"):
            vulns.ask("https://api.osv.dev/v1/query", {})

    def test_ranges_in_qt_reports(self):
        affected = QT_BUG["containers"]["cna"]["affected"]
        for version, modules, want in (("6.11.1", ["qtsvg"], True), ("6.11.2", ["qtsvg"], False), ("6.12.1", ["qtsvg"], False),
                                       ("6.8.0", ["qtsvg"], False), ("6.11.1", ["qtbase"], False)):
            self.assertEqual(vulns.hit(affected, modules, version), want, (version, modules))
        upto = [{"versions": [{"status": "affected", "version": "6.9.0", "lessThanOrEqual": "6.12.1"}]}]
        self.assertEqual([vulns.hit(upto, ["qtbase"], v) for v in ("6.12.1", "6.12.2", "6.10")], [True, False, True])
        self.assertTrue(vulns.hit([{"versions": [{"status": "affected", "version": "6.9.0", "lessThan": "*"}]}], [], "7.0"))


def _sized(info: tarfile.TarInfo, data: bytes) -> tarfile.TarInfo:
    info.size = len(data)
    return info


class SbomTest(Case):
    def test_every_file_belongs_to_someone(self):
        parts = sbom.components(windows=True)
        names = ["MangaGet.exe", "licenses/Qt/THIRD-PARTY.txt", "_internal/plugins/dm5.py", "_internal/PySide6/Qt6Core.dll", "_internal/PySide6/QtCore.pyd",
                 "_internal/PySide6/VCRUNTIME140.dll", "_internal/VCRUNTIME140.dll", "_internal/_ssl.pyd", "_internal/libssl-3.dll",
                 "_internal/PySide6/plugins/imageformats/qwebp.dll", "_internal/81d2__mypyc.cp314-win_amd64.pyd", "_internal/base_library.zip"]
        files, mine = sbom.sort_files(names, parts)
        self.assertEqual(len(mine), 3)
        whose = {n: who for who, own in files.items() for n in own}
        self.assertEqual([whose[n] for n in names[3:]], ["qt", "pyside6", "msvc-qt", "msvc-python", "python", "openssl", "qt", "charset-normalizer", "python"])
        with self.assertRaisesRegex(SystemExit, "new.dll"):
            sbom.sort_files(["_internal/new.dll"], parts)

    def test_every_linux_file_belongs_to_someone(self):
        whose = {"_internal/PySide6/Qt/lib/libQt6Core.so.6": "qt", "_internal/PySide6/Qt/plugins/platforms/libqxcb.so": "qt",
                 "_internal/PySide6/Qt/lib/libicudata.so.73": "icu", "_internal/PySide6/QtCore.abi3.so": "pyside6",
                 "_internal/PySide6/libpyside6.abi3.so.6.12": "pyside6", "_internal/shiboken6/Shiboken.abi3.so": "shiboken6",
                 "_internal/libpython3.14.so.1.0": "python", "_internal/python3.14/lib-dynload/math.cpython-314-x86_64-linux-gnu.so": "python",
                 "_internal/base_library.zip": "python", "_internal/yaml/_yaml.cpython-314-x86_64-linux-gnu.so": "pyyaml",
                 "_internal/libxcb-cursor.so.0": "xcb-util-cursor", "_internal/libxcb-shape.so.0": "libxcb", "_internal/libxkbcommon-x11.so.0": "libxkbcommon"}
        files, mine = sbom.sort_files([*whose, "MangaGet", "mangaget-cli", "LICENSE.txt"], sbom.components(windows=False))
        self.assertEqual({n: who for who, own in files.items() for n in own}, whose)
        self.assertEqual(len(mine), 3)

    def test_the_two_systems_differ_only_where_written(self):
        win, linux = ({p["id"]: p for p in sbom.components(w)} for w in (True, False))
        self.assertTrue({"ucrt", "zlib-ng"} <= win.keys() - linux.keys() and {"icu", "libxcb"} <= linux.keys() - win.keys())
        self.assertNotEqual(win["xz"]["version"], linux["xz"]["version"])
        self.assertEqual(win["openssl"], linux["openssl"])
        for p in linux.values():
            self.assertTrue(p["version"] or p["group"] in ("Inside Qt", "MangaGet"), p["id"])

    def test_both_systems_are_checked_for_vulnerabilities(self):
        """兩種是一起發布的。在 Windows 上查的時候，只有 Linux 才有的也要查。"""
        def look(parts):
            seen.extend(parts)
            return {p["id"]: {"version": p["version"]} for p in parts}
        for windows in (True, False):
            seen = []
            with mock.patch.object(vulns, "WINDOWS", windows), mock.patch.object(vulns, "check", look):
                got = vulns.check_all()
            self.assertEqual(set(got), {p["id"] for p in sbom.components(windows)})
            self.assertTrue({p["name"] for p in sbom.components(True) + sbom.components(False)} == {p["name"] for p in seen})
            self.assertEqual(sum(p["name"].startswith("XZ") for p in seen), 2, "兩邊版本不一樣，都要查")

    def test_files_from_ubuntu(self):
        """只收寫好的檔案，內容不一樣就停。"""
        box = io.BytesIO()
        with tarfile.open(fileobj=box, mode="w:xz") as t:
            for name, data in (("./usr/lib/x86_64-linux-gnu/liba.so.1.0.0", b"new"), ("./usr/share/doc/a/copyright", b"MIT")):
                t.addfile(_sized(tarfile.TarInfo(name), data), io.BytesIO(data))
            link = tarfile.TarInfo("./usr/lib/x86_64-linux-gnu/liba.so.1")
            link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
            t.addfile(link)
        deb = b"!<arch>\n" + b"".join(f"{n:<16}{0:<12}{0:<6}{0:<6}{0:<8}{len(d):<10}`\n".encode() + d + b"\n" * (len(d) % 2)
                                      for n, d in (("debian-binary", b"2.0\n"), ("control.tar.xz", b"abc"), ("data.tar.xz", box.getvalue())))
        self.assertEqual(ubuntu.inside(deb), {"usr/lib/x86_64-linux-gnu/liba.so.1.0.0": b"new", "usr/share/doc/a/copyright": b"MIT"})
        part = {"id": "a", "files": ["_internal/liba.so.1"], "deb": [{"path": "a.deb", "sha256": hashlib.sha256(deb).hexdigest()}]}
        with mock.patch.object(ubuntu.urllib.request, "urlopen", lambda *_a, **_k: io.BytesIO(deb)):
            (self.dir / "to").mkdir()
            (self.dir / "to/old.so.1").write_bytes(b"old")
            ubuntu.take([part, {"id": "b"}], self.dir / "to")
            self.assertEqual({f.name: f.read_bytes() for f in (self.dir / "to").iterdir()}, {"liba.so.1": b"new"})
            part["deb"][0]["sha256"] = "0" * 64
            with self.assertRaisesRegex(SystemExit, "不一樣"):
                ubuntu.take([part], self.dir / "to")

    def test_report(self):
        """兩份成分表真的做得出來，數字對得起來，有漏洞的排最上面。"""
        from importlib.util import find_spec
        app = self.dir / "MangaGet"
        (app / "_internal/certifi").mkdir(parents=True)
        for name in ("MangaGet.exe", "_internal/certifi/cacert.pem"):
            (app / name).write_bytes(b"x")
        package = self.dir / "MangaGet-v1-windows-x64.zip"
        package.write_bytes(b"zip")
        parts = sbom.components()
        none = {"checked": True, "bad": [], "known": [], "newest": ""}
        found = {p["id"]: dict(none) for p in parts}
        found["idna"] = {**none, "bad": [{"ids": {"CVE-9", "GHSA-9"}, "about": "bad", "why": ""}]}
        bom = sbom.cyclonedx("1.0.0", app, package, parts, found)
        json.dumps(bom)
        refs = {c["bom-ref"] for c in bom["components"]} | {"mangaget"}
        self.assertEqual(len(refs), len(parts) + 1)
        self.assertEqual({d["ref"] for d in bom["dependencies"]}, refs)
        below = [r for d in bom["dependencies"] for r in d.get("dependsOn", ())]
        self.assertEqual(sorted(below), sorted(refs - {"mangaget"}), "每個元件剛好在一個元件底下")
        self.assertEqual([(v["id"], v["affects"][0]["ref"]) for v in bom["vulnerabilities"]], [("CVE-9", "idna")])
        table = sbom.rows(parts, found)
        self.assertEqual((table[0][0], table[0][1], len(table)), (sbom.BAD, "idna", len(parts)))
        self.assertTrue(all(cell.isascii() for row in table for cell in row) and all(k["why"].isascii() for k in vulns.KNOWN), "公開的報表內容是英文")
        if find_spec("openpyxl"):                       # 只有打包的環境會裝
            sbom.sheet("1.0.0", parts, found, self.dir / "a.xlsx")
            self.assertGreater((self.dir / "a.xlsx").stat().st_size, 5000)

    def test_versions_agree(self):
        """換了版本卻忘了更新授權說明，這裡會擋。做法：python tools/third_party.py。"""
        fixed, parts = sbom.pins(), sbom.components(True) + sbom.components(False)
        workflow = (ROOT / ".github/workflows/windows.yml").read_text(encoding="utf-8")
        self.assertIn(f'python-version: "{sbom.PARTS["python"]}"', workflow)
        self.assertIn(f"uv venv --managed-python --python {sbom.PARTS['python']} ", workflow, "Linux 要用同一版 Python")
        self.assertEqual(sbom.PARTS["qt"], fixed["pyside6"])
        notices = (ROOT / "licenses/THIRD-PARTY-NOTICES.txt").read_text(encoding="utf-8")
        for p in parts:
            if p["group"] != "Microsoft":
                self.assertIn(f"{p['name']}{' ' + p['version'] if p['version'] else ''} - {p['license']}\n", notices)
        qt = (ROOT / "licenses/Qt/THIRD-PARTY.txt").read_text(encoding="utf-8")
        self.assertIn(f"inside Qt {fixed['pyside6']}\n", qt)
        linux = (ROOT / "licenses/Linux/THIRD-PARTY.txt").read_text(encoding="utf-8")
        for p in parts:
            if (p.get("only") == "linux" and not p["id"].startswith("qt/")) or ("linux" in p and p["version"] == p["linux"]["version"]):
                self.assertIn(f"\n{p['name']} {p['version']}\n", linux)
        ids = {(p["id"], p["version"]) for p in parts}
        for k in vulns.KNOWN:
            self.assertIn((k["part"], k["version"]), ids, f"{k['ids']}：元件換版了，要重新看過")
            self.assertTrue(k["why"] and k["ids"])
        used = re.findall(r"uses: *(\S+) *(.*)", workflow + (ROOT / ".github/workflows/registry.yml").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(used), 8)
        for action, note in used:                       # 標籤可以被改指到別的程式，commit 不行
            self.assertRegex(action, r"^actions/[\w-]+@[0-9a-f]{40}$")
            self.assertRegex(note, r"^# v\d+\.\d+\.\d+", action)
        for name in re.findall(r"dist/(MangaGet-\S+)", workflow):
            self.assertTrue(name.isascii(), name)


class PushTest(Case):
    """推上 main 以前要做哪幾步。把程式當成文件的話，沒測過、打包不起來的東西就推上去了。"""

    def test_only_documents_skip_the_tests_and_the_build(self):
        docs = ["README.md", "docs/GUIDE-TW.md", "docs/demo.webp", "llms.txt", "skills/mangaget/SKILL.md"]
        self.assertEqual(list(push.steps(docs, []).values()), [["-m", "tests", "test_docs"]])
        full, build, guard = ["-m", "tests"], ["tools/release.py"], ["tools/guard_check.py"]
        self.assertEqual(list(push.steps(docs, ["v9.9.9"]).values()), [full, guard, build], "要發布就全部做")
        for code in ("core/proxy.py", "requirements.txt", "sites/dm5.yaml", ".github/workflows/windows.yml", "tests/REMOVED.md",
                     "tests/test_docs.py", "connector/README.txt", "assets/icon.ico", "ruff.toml", "docs/tool.py"):
            self.assertEqual(list(push.steps([*docs, code], []).values()), [full, build], code)


class ConnectorTest(Case):
    """連接包和 MCP 目錄的登記資料。登記過的版本不能改，錯了就收不回來。"""

    def test_bundle_and_entry_fit_together(self):
        bundle, again = connector.pack("1.2.3"), connector.pack("1.2.3")
        self.assertEqual(bundle, again, "同一版每次做都要一樣，SHA-256 才對得上")
        entry = connector.entry("1.2.3", bundle, "MangaGet-v1.2.3-connector.mcpb")
        package = entry["packages"][0]
        self.assertEqual((entry["version"], package["fileSha256"]), ("1.2.3", hashlib.sha256(bundle).hexdigest()))
        self.assertEqual(package["identifier"], "https://github.com/ohpargsohp/MangaGet/releases/download/v1.2.3/MangaGet-v1.2.3-connector.mcpb")
        self.assertLessEqual(len(entry["description"]), 100, "目錄規定的上限")

    def test_bundle_holds_no_program(self):
        """書架存在程式旁邊。把程式包進去的話，移除連接包會連書架一起刪掉。"""
        with zipfile.ZipFile(io.BytesIO(connector.pack("1.2.3"))) as z:
            self.assertEqual(sorted(z.namelist()), ["README.txt", "icon.png", "manifest.json"])
            manifest = json.loads(z.read("manifest.json"))
        self.assertEqual(manifest["version"], "1.2.3")
        self.assertEqual(manifest["server"]["mcp_config"], {"command": "${user_config.program}", "args": ["--mcp"]})
        self.assertTrue(manifest["user_config"]["program"]["required"])
        self.assertIn(manifest["server"]["entry_point"], z.namelist())


if __name__ == "__main__":
    unittest.main()
