"""
tools/vulns.py — 發布前查 MangaGet 用到的元件有沒有已經公開的漏洞

    python tools/vulns.py

查三個地方：OSV（Python 套件、OpenSSL、FreeType 這類，還有 Linux 版從 Ubuntu 拿的檔案）、Qt 自己公布的漏洞、NVD（libwebp）。
查到的漏洞要嘛更新元件，要嘛確認過碰不到，把原因寫進 tools/known_issues.json；兩樣都沒做就不能發布。
原因只對寫的那一版有效，元件更新後要重新看過。連不上、或拿已知有問題的舊版去問卻查不到，也算沒過：沒查成功不能當成沒有漏洞。
"""

from __future__ import annotations

import json
import re
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tools.sbom import WINDOWS, components  # noqa: E402

KNOWN = json.loads((ROOT / "tools/known_issues.json").read_text(encoding="utf-8"))
NVD = "https://services.nvd.nist.gov/rest/json/cves/2.0?"
QT_REPORTS = "a59d8014-47c4-4630-ab43-e1b13cbe58e3"       # Qt 公司在 NVD 的編號
# 這些舊版一定查得到問題。查不到，就是查的方法壞了
PROBES = ({"pypi": "urllib3", "version": "2.6.3"}, {"osv": ["openssl/openssl", "openssl-{v}"], "version": "3.0.18"},
          {"cpe": "webmproject:libwebp", "version": "1.3.0"}, {"ubuntu": "openssl", "version": "3.0.2-0ubuntu1"})
QT_PROBE = ("6.11.1", "CVE-2026-8168")


def ask(url: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    for wait in (3, 10, 30, 0):
        try:
            req = urllib.request.Request(url, data, {"User-Agent": "MangaGet-release", "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except (OSError, ValueError) as exc:
            if not wait:
                raise SystemExit(f"查漏洞時連不上，沒有查成功：{url}\n{exc}") from exc
            time.sleep(wait)
    raise AssertionError


def fill(text: str, version: str) -> str:
    """不同的專案，版本標籤寫法不一樣：1.2 / 1-2 / 1_2。"""
    return text.replace("{v}", version).replace("{v-}", version.replace(".", "-")).replace("{v_}", version.replace(".", "_"))


def from_osv(part: dict) -> list[dict]:
    if "pypi" in part:
        package = {"name": part["pypi"].lower(), "ecosystem": "PyPI"}
        version = part["version"]
    elif "ubuntu" in part:
        package = {"name": part["ubuntu"], "ecosystem": "Ubuntu:22.04:LTS"}
        version = part["version"]
    else:
        package = {"name": "https://github.com/" + part["osv"][0], "ecosystem": "GIT"}
        version = fill(part["osv"][1], part["version"])
    out: list[dict] = []
    for v in ask("https://api.osv.dev/v1/query", {"version": version, "package": package}).get("vulns", []):
        ids = {v["id"], *v.get("aliases", [])}
        about = " ".join((v.get("summary") or v.get("details") or "").split())[:160]
        for one in out:                             # 同一個漏洞，不同單位各有一個編號
            if one["ids"] & ids:
                one["ids"] |= ids
                break
        else:
            out.append({"ids": ids, "about": about})
    return out


def from_nvd(part: dict) -> list[dict]:
    query = urllib.parse.urlencode({"virtualMatchString": f"cpe:2.3:a:{part['cpe']}:{part['version']}"})
    return [{"ids": {c["cve"]["id"]}, "about": c["cve"]["descriptions"][0]["value"][:160]} for c in ask(NVD + query)["vulnerabilities"]]


def number(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", version.split("-", maxsplit=1)[0]))


def hit(affected: list[dict], modules: list[str], version: str) -> bool:
    """CVE 紀錄裡寫的範圍有沒有包含這一版。沒寫模組的，當成有關。"""
    at = number(version)
    for a in affected:
        named = {m.lower().replace(" ", "") for m in a.get("modules", [])}
        if named and not named & set(modules):
            continue
        for v in a.get("versions", []):
            if v.get("status") != "affected":
                continue
            low = number(v["version"])
            if "lessThan" in v and v["lessThan"] != "*":
                inside = low <= at < number(v["lessThan"])
            elif "lessThanOrEqual" in v:
                inside = low <= at <= number(v["lessThanOrEqual"])
            else:
                inside = low <= at if "lessThan" in v else low == at
            if inside:
                return True
    return False


def qt_reports() -> dict[str, dict]:
    ids = [c["cve"]["id"] for c in ask(NVD + urllib.parse.urlencode({"sourceIdentifier": QT_REPORTS}))["vulnerabilities"]]
    with ThreadPoolExecutor(4) as pool:
        return dict(zip(ids, (r["containers"]["cna"] for r in pool.map(lambda i: ask(f"https://cveawg.mitre.org/api/cve/{i}"), ids)), strict=True))


def from_qt(reports: dict[str, dict], modules: list[str], version: str) -> list[dict]:
    return [{"ids": {i}, "about": (r.get("title") or r["descriptions"][0]["value"])[:160]}
            for i, r in reports.items() if hit(r.get("affected", []), modules, version)]


def newest(name: str) -> str:
    return ask(f"https://pypi.org/pypi/{name}/json")["info"]["version"]


def look_up(parts: list[dict]) -> dict[str, dict]:
    """每個元件：checked 查了沒、bad 要處理的、known 確認過碰不到的、newest 最新是哪一版（只有 Python 套件查得到）。"""
    def ways(part: dict) -> list:
        return [fn for key, fn in (("osv", from_osv), ("ubuntu", from_osv), ("cpe", from_nvd)) if key in part] + ([from_osv] if "pypi" in part else [])
    reports = qt_reports()
    for p in PROBES:
        if not any(fn(p) for fn in ways(p)):
            raise SystemExit(f"查漏洞的方法壞了：{p} 應該要查到問題，卻什麼都沒有")
    if not any(QT_PROBE[1] in f["ids"] for f in from_qt(reports, ["qtsvg"], QT_PROBE[0])):
        raise SystemExit(f"查漏洞的方法壞了：Qt {QT_PROBE[0]} 應該要查到 {QT_PROBE[1]}")

    def one(part: dict) -> dict:
        got = [f for fn in ways(part) for f in fn(part)]
        if "qt_modules" in part:
            got += from_qt(reports, part["qt_modules"], part["version"])
        why = {i: k["why"] for k in KNOWN if (k["part"], k["version"]) == (part.get("same", part["id"]), part.get("version")) for i in k["ids"]}
        for f in got:
            f["why"] = next((why[i] for i in sorted(f["ids"]) if i in why), "")
        return {"checked": bool(ways(part)) or "qt_modules" in part, "bad": [f for f in got if not f["why"]], "known": [f for f in got if f["why"]],
                "newest": newest(part["pypi"]) if "pypi" in part else ""}
    with ThreadPoolExecutor(6) as pool:
        return dict(zip((p["id"] for p in parts), pool.map(one, parts), strict=True))


def short(ids: set[str]) -> str:
    """一個漏洞好幾個編號，寫最多人用的那個。"""
    return min(ids, key=lambda i: (not i.startswith("CVE-"), not i.startswith("GHSA-"), i))


def check(parts: list[dict]) -> dict[str, dict]:
    """印出結果。有還沒處理的漏洞就停下來。"""
    found, bad = look_up(parts), 0
    for p in parts:
        r = found[p["id"]]
        for f in r["bad"]:
            bad += 1
            print(f"漏洞  {p['name']} {p['version']}  {short(f['ids'])}  {f['about']}")
        for f in r["known"]:
            print(f"碰不到  {p['name']} {p['version']}  {short(f['ids'])}  {f['why']}")
    here = {(p["id"], p["version"]) for p in parts}
    for k in KNOWN:
        if (k["part"], k["version"]) in here and not any(set(k["ids"]) & f["ids"] for f in found[k["part"]]["known"]):
            print(f"tools/known_issues.json 的這一筆用不到了，可以刪：{k['part']} {k['version']} {k['ids']}")
    checked = sum(r["checked"] for r in found.values())
    print(f"查了 {checked} 個元件，{len(parts) - checked} 個沒辦法自動查，{bad} 個漏洞還沒處理")
    if bad:
        raise SystemExit("有漏洞還沒處理：更新元件，或確認碰不到以後寫進 tools/known_issues.json")
    return found


def check_all() -> dict[str, dict]:
    """這種系統的版本，加上另一種系統才有的元件。兩種是一起發布的，哪一邊有問題都要先知道。回傳這種系統的結果。"""
    here, other = components(WINDOWS), components(not WINDOWS)
    found = check([*here, *({**p, "id": f"{p['id']} (other)", "same": p["id"]} for p in other if p not in here)])
    return {p["id"]: found[p["id"]] for p in here}


if __name__ == "__main__":
    check_all()
