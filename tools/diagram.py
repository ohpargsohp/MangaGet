"""
tools/diagram.py — 產生 README 的架構圖：docs/agent-*.svg，三種語言、深淺兩色

    python tools/diagram.py

六張圖從這裡產生，不要直接改 SVG，不然下次會被蓋掉。架構改了就改 WORDS 和 draw()，再跑一次。
"""

from __future__ import annotations

import sys
from html import escape
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs"
FONTS = {"tw": "'Segoe UI','Microsoft JhengHei UI','PingFang TC','Noto Sans CJK TC','Noto Sans TC',Helvetica,Arial,sans-serif",
         "cn": "'Segoe UI','Microsoft YaHei UI','PingFang SC','Noto Sans CJK SC','Noto Sans SC',Helvetica,Arial,sans-serif",
         "en": "'Segoe UI',Helvetica,Arial,'Noto Sans',sans-serif"}
MONO = "Consolas,Menlo,'DejaVu Sans Mono',monospace"
#          淺色       深色
COLORS = {"back": ("#f4f6f9", "#15181d"), "card": ("#ffffff", "#1e222a"), "edge": ("#d5dbe4", "#363d49"), "text": ("#14181f", "#e8ecf1"),
          "soft": ("#566070", "#a3aebc"), "arrow": ("#8a97a8", "#7d8998"), "plain": ("#eef1f5", "#2a303a"), "off": ("#b9c4d1", "#4a5361"),
          "blue": ("#1170b4", "#63b7ee"), "sky": ("#e1eff9", "#1c3c53"), "green": ("#1b7047", "#74d3a4"), "mint": ("#dcf1e6", "#173a2a"),
          "red": ("#b3261e", "#f2a199"), "rose": ("#fbe6e4", "#4a2422"), "on": ("#ffffff", "#0a1a27")}

WORDS = {
    "tw": {
        "about": "MangaGet 架構：AI 程式透過 MCP、指令透過 mangaget-cli 提出要求，先通過連線驗證、分級權限、累計上限與本人確認四道關卡；"
                 "本人在視窗操作則直接執行。MangaGet 依序排隊、調度、下載、核對，每個網站各走各的連線或代理，AI 的操作寫入稽核紀錄",
        "ai": "AI 程式", "ai2": "理解需求，規劃步驟", "cli": "指令與排程", "cli2": "腳本、每日自動下載", "win": "視窗", "win2": "搜尋、書架、下載、設定",
        "back": "回報結果", "same": "共用同一套權限", "self": ("本人操作", "直接執行"),
        "gate": "安全關卡", "gate2": "AI 無法修改",
        "gates": (("連線驗證", "僅限本機，須有通關碼"), ("分級權限", "不開放・先問我・直接做"), ("累計上限", "以一小時合計"), ("本人確認", "須詢問時由你允許")),
        "engine": "執行核心", "engine2": "視窗、AI 與指令共用同一個佇列",
        "steps": (("排隊", "一部漫畫一個任務"), ("調度", "各網站獨立，互不等待"), ("下載", "多個網站同時進行"), ("核對", "逐張檢查")),
        "queue": ("順序可調整", "中斷後自動接續"), "plan": ("限制同時下載數", "忙線時自動暫停"), "check": ("圖片完整、頁數齊全", "收進書架"),
        "again": "只補缺頁",
        "net": "連線與代理", "net2": "每個網站各有一份優先順序", "a": "代理 A", "b": "代理 B", "c": "代理 C", "direct": "直接連線",
        "ways": ("使用第一順位", "中斷時換用下一個", "可個別指定"), "down": "中斷",
        "rule": "代理全部中斷時暫停等待，不會自行改為直接連線",
        "log": "AI 稽核紀錄", "log2": "AI 頁與 mangaget.log 各一份", "logs": ("操作者與對象", "放行方式", "失敗與拒絕的原因"),
    },
    "cn": {
        "about": "MangaGet 架构：AI 程序通过 MCP、命令通过 mangaget-cli 提出请求，先通过连接验证、分级权限、累计上限与本人确认四道关卡；"
                 "本人在窗口操作则直接执行。MangaGet 依次排队、调度、下载、核对，每个网站各走各的连接或代理，AI 的操作写入审计日志",
        "ai": "AI 程序", "ai2": "理解需求，规划步骤", "cli": "命令与计划任务", "cli2": "脚本、每日自动下载", "win": "窗口", "win2": "搜索、书架、下载、设置",
        "back": "汇报结果", "same": "共用同一套权限", "self": ("本人操作", "直接执行"),
        "gate": "安全关卡", "gate2": "AI 无法修改",
        "gates": (("连接验证", "仅限本机，须有令牌"), ("分级权限", "不开放・先问我・直接做"), ("累计上限", "按一小时合计"), ("本人确认", "需询问时由你允许")),
        "engine": "执行核心", "engine2": "窗口、AI 与命令共用同一个队列",
        "steps": (("排队", "一部漫画一个任务"), ("调度", "各网站独立，互不等待"), ("下载", "多个网站同时进行"), ("核对", "逐张检查")),
        "queue": ("顺序可调整", "中断后自动继续"), "plan": ("限制同时下载数", "繁忙时自动暂停"), "check": ("图片完整、页数齐全", "收进书架"),
        "again": "只补缺页",
        "net": "连接与代理", "net2": "每个网站各有一份优先级", "a": "代理 A", "b": "代理 B", "c": "代理 C", "direct": "直连",
        "ways": ("使用第一顺位", "中断时换用下一个", "可单独指定"), "down": "中断",
        "rule": "代理全部中断时暂停等待，不会自行改为直连",
        "log": "AI 审计日志", "log2": "AI 页与 mangaget.log 各一份", "logs": ("操作者与对象", "放行方式", "失败与拒绝的原因"),
    },
    "en": {
        "about": "MangaGet architecture: AI apps send requests over MCP and commands over mangaget-cli. Both pass four checks: connection, permissions, "
                 "cumulative limits, and your approval. What you do in the window runs directly. MangaGet then queues, schedules, downloads, and verifies, "
                 "each site uses its own connection or proxy, and AI actions go to the audit log",
        "ai": "AI apps", "ai2": "Understand the request and plan the steps", "cli": "Commands", "cli2": "Scripts and daily schedules",
        "win": "Window", "win2": "Search, shelf, downloads, settings",
        "back": "Results", "same": "Same permissions", "self": ("Your own clicks", "run directly"),
        "gate": "Safeguards", "gate2": "AI can't change them",
        "gates": (("Connection", "This PC only, with a token"), ("Permissions", "Off · Ask me · Allow"), ("Limits", "Added up over an hour"), ("Your approval", "Asked when required")),
        "engine": "Engine", "engine2": "One queue for the window, AI, and commands",
        "steps": (("Queue", "One task per manga"), ("Schedule", "Sites never wait on others"), ("Download", "Several sites at once"), ("Verify", "Every page checked")),
        "queue": ("Order can be changed", "Resumes after a break"), "plan": ("Limited downloads", "Pauses for busy sites"), "check": ("Whole images, all pages", "Added to the shelf"),
        "again": "Missing pages only",
        "net": "Connections and proxies", "net2": "A separate order for each site", "a": "Proxy A", "b": "Proxy B", "c": "Proxy C", "direct": "Direct",
        "ways": ("Uses its first choice", "Switches to the next", "Set for one site"), "down": "Down",
        "rule": "If every proxy is down, downloads wait. They never switch to a direct connection",
        "log": "AI audit log", "log2": "On the AI page and in mangaget.log", "logs": ("Who did what, and to which manga", "How it was approved", "Why it failed or was refused"),
    },
}


class Picture:
    def __init__(self, lang: str, dark: bool):
        self.dark, self.out = dark, []
        self.lang = lang

    def color(self, name: str) -> str:
        return COLORS[name][self.dark]

    def box(self, x, y, w, h, fill="card", edge="", r=10) -> None:
        line = f' stroke="{self.color(edge)}"' if edge else ""
        self.out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{self.color(fill)}"{line}/>')

    def text(self, x, y, words, size=13, color="text", bold=False, at="start", mono=False) -> None:
        font = f' font-family="{MONO}"' if mono else ""
        self.out.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{self.color(color)}" font-weight="{700 if bold else 400}" text-anchor="{at}"{font}>'
                        f'{escape(words)}</text>')

    def chip(self, x, y, w, words, fill="card", color="text", h=30, bold=True, size=12.5, mono=False, r=8) -> None:
        self.box(x, y, w, h, fill, r=r)
        self.text(x + w / 2, y + h / 2 + 4.5, words, size, color, bold, "middle", mono)

    def arrow(self, path: str, green=False) -> None:
        self.out.append(f'<path d="{path}" fill="none" stroke="{self.color("green" if green else "arrow")}" stroke-width="2" stroke-linecap="round" '
                        f'stroke-linejoin="round" marker-end="url(#{"g" if green else "h"})"/>')

    def save(self, name: str, height: int, about: str) -> None:
        head = "".join(f'<marker id="{i}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">'
                       f'<path d="M1 1 9 5 1 9" fill="none" stroke="{self.color(c)}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></marker>'
                       for i, c in (("h", "arrow"), ("g", "green")))
        (DOCS / name).write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 {height}" width="960" height="{height}" role="img" aria-label="{escape(about)}" '
            f'font-family="{FONTS[self.lang]}">\n<title>{escape(about)}</title><defs>{head}</defs>\n' + "\n".join(self.out) + "\n</svg>\n",
            encoding="utf-8", newline="\n")


def draw(lang: str, dark: bool) -> None:
    t, p = WORDS[lang], Picture(lang, dark)
    p.box(0.5, 0.5, 959, 801, "back", "edge", 14)

    # 三個入口
    for x, w, key, edge in ((18, 420, "ai", "blue"), (456, 226, "cli", "edge"), (700, 242, "win", "edge")):
        p.box(x, 18, w, 122, "card", edge, 12)
        p.text(x + 16, 47, t[key], 17, bold=True)
        p.text(x + 16, 68, t[key + "2"], 12.5, "soft")
    x = 34
    for name, w in (("Claude Desktop", 112), ("Claude Code", 96), ("Antigravity", 92), ("ChatGPT", 70)):
        p.chip(x, 90, w, name, "sky", size=12, r=15)
        x += w + 6
    p.chip(472, 90, 194, "mangaget-cli", "plain", mono=True)
    p.chip(716, 90, 210, "MangaGet.exe", "plain", mono=True)

    # 入口 → 關卡
    p.arrow("M190 146V176")
    p.text(180, 166, "MCP", 12.5, "blue", True, "end")
    p.arrow("M216 176V146", True)
    p.text(226, 166, t["back"], 12, "green", True)
    p.arrow("M569 146V176")
    p.text(579, 166, t["same"], 12, "soft")
    p.arrow("M821 146V346")
    for i, words in enumerate(t["self"]):
        p.text(833, 240 + i * 18, words, 12.5, "soft")

    # 關卡
    p.box(18, 182, 664, 126, "card", "green", 12)
    p.text(34, 211, t["gate"], 17, bold=True)
    p.text(666, 210, t["gate2"], 12.5, "soft", at="end")
    for i, (name, what) in enumerate(t["gates"]):
        x = 34 + i * 161
        p.box(x, 226, 149, 66, "mint")
        p.text(x + 74.5, 253, name, 14, "green", True, "middle")
        p.text(x + 74.5, 275, what, 11.5, "text", at="middle")
        if i:
            p.arrow(f"M{x - 10} 259H{x - 3}")
    p.arrow("M190 314V346")
    p.arrow("M216 346V314", True)

    # 執行核心
    p.box(18, 352, 924, 212, "card", "edge", 14)
    p.text(34, 382, t["engine"], 17, bold=True)
    p.text(926, 381, t["engine2"], 12.5, "soft", at="end")
    spots = ((34, 206), (254, 206), (474, 232), (720, 206))
    for i, ((x, w), (name, what)) in enumerate(zip(spots, t["steps"], strict=True)):
        last = i == 3
        p.box(x, 398, w, 126, "mint" if last else "sky")
        p.out.append(f'<circle cx="{x + 22}" cy="421" r="11" fill="{p.color("green" if last else "blue")}"/>')
        p.text(x + 22, 425.5, str(i + 1), 12.5, "on", True, "middle")
        p.text(x + 41, 420, name, 14.5, bold=True)
        p.text(x + 41, 437, what, 11.5, "soft")
        if i:
            p.arrow(f"M{x - 12} 461H{x - 4}")
    for (x, w), key in ((spots[0], "queue"), (spots[1], "plan"), (spots[3], "check")):
        for i, words in enumerate(t[key]):
            done = key == "check" and i
            p.chip(x + 10, 450 + i * 34, w - 20, words, "green" if done else "card", "on" if done else "text", 28)
    for i, (site, part) in enumerate((("DM5", 1.0), ("8comic", 0.62), ("Mangabz", 0.4))):
        y = 452 + i * 22
        p.text(486, y + 11, site, 12, bold=True)
        p.box(546, y, 148, 14, "card", r=7)
        p.box(546, y, round(148 * part), 14, "green" if part == 1 else "blue", r=7)
    p.arrow("M823 528V545H590V530", True)
    p.text(706, 558, t["again"], 12, "green", True, "middle")

    # 核心 → 連線、紀錄
    p.arrow("M300 570V600")
    p.arrow("M326 600V570", True)
    p.arrow("M795 570V600")

    # 連線與代理
    p.box(18, 606, 612, 178, "card", "edge", 12)
    p.text(34, 635, t["net"], 17, bold=True)
    p.text(614, 634, t["net2"], 12.5, "soft", at="end")
    lanes = (("DM5", ((t["a"], "use"), (t["b"], "wait"))), ("8comic", ((t["c"], "down"), (t["a"], "use"))), ("Mangabz", ((t["direct"], "use"),)))
    looks = {"use": ("blue", "on"), "wait": ("plain", "soft"), "down": ("rose", "red")}
    for i, (site, line) in enumerate(lanes):
        y = 650 + i * 33
        p.chip(34, y, 92, site, "sky", h=27)
        x = 146
        for name, state in line:
            p.arrow(f"M{x - 16} {y + 13.5}H{x - 4}")
            fill, color = looks[state]
            words, w = (f"{name}  {t['down']}", 116) if state == "down" else (name, 92)
            p.chip(x, y, w, words, fill, color, 27)
            x += w + 20
        p.text(614, y + 18, t["ways"][i], 12.5, "soft", at="end")
    p.text(34, 770, t["rule"], 12.5, "text", True)

    # 稽核紀錄
    p.box(648, 606, 294, 178, "card", "edge", 12)
    p.text(664, 635, t["log"], 17, bold=True)
    p.text(664, 655, t["log2"], 12.5, "soft")
    for i, words in enumerate(t["logs"]):
        p.box(664, 668 + i * 34, 262, 28, "plain", r=8)
        p.text(676, 686.5 + i * 34, words, 12.5, bold=True)
    p.save(f"agent-{lang}{'-dark' if dark else ''}.svg", 802, t["about"])


def main() -> int:
    for lang in WORDS:
        for dark in (False, True):
            draw(lang, dark)
    print(f"{len(WORDS) * 2} pictures in {DOCS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
