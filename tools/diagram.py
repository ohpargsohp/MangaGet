"""
tools/diagram.py — 產生 README 的兩張圖，三種語言、深淺兩色：
    docs/agent-*.svg       整體架構（WORDS、draw）
    docs/add-site-*.svg    怎麼新增網站（SITE_WORDS、draw_site）

    python tools/diagram.py

圖都從這裡產生，不要直接改 SVG，不然下次會被蓋掉。改了文字或畫法，再跑一次。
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

SITE_WORDS = {
    "tw": {
        "about": "新增網站的步驟：先確認網站規定，再查看網頁原始碼。圖片網址寫在網頁裡只需設定檔 sites/mysite.yaml，被隱藏時再加上外掛 plugins/mysite.py。"
                 "接著試跑，有誤則修正；完成後可自己使用，或補上測試、翻譯與說明後加入正式版。讀取時依序為網址路由、章節清單、圖片網址，再交給共用的下載核心",
        "rules": ("確認網站規定", "任一項不符，就不加入"), "rule": ("robots.txt 允許讀取", "不需登入或付費", "沒有真人驗證"),
        "look": ("查看網頁原始碼", "按 Ctrl+U；程式不會執行網頁的 JavaScript"), "find": ("章節清單在哪裡", "圖片網址在哪裡"),
        "open": "圖片網址寫在網頁裡", "hidden": "圖片網址被隱藏或加密",
        "yaml": "只寫設定檔", "plugin": "設定檔加外掛",
        "keys": (("url_patterns", "哪些網址屬於這個網站"), ("list_container", "章節清單的範圍"), ("list_item", "每一話的連結"), ("image_selector", "漫畫圖片")),
        "calls": (("resolve", "一話的圖片網址（必要）"), ("list_chapters", "章節清單"), ("search", "以名稱搜尋"), ("about", "說明與封面")),
        "try": ("試跑", "確認話數齊全、順序正確、圖片能下載"), "window": "網站頁按「重新載入」，再貼上漫畫網址", "url": "網址", "fix": "有誤則修正",
        "own": ("自己使用", "放在 MangaGet 資料夾即可", "不需重新打包"),
        "ship": ("加入正式版", "再補上這些"), "parts": (("預設順序", "site_registry.py"), ("測試", "test_sites.py"), ("翻譯", "lang_en／lang_cn"), ("三語說明", "README、GUIDE")),
        "run": ("程式如何讀取", "新網站只需提供前三步"),
        "steps": (("網址路由", "判斷屬於哪個網站"), ("章節清單", "設定檔或 list_chapters"), ("圖片網址", "設定檔或 resolve")),
        "core": ("共用下載核心", "速度上限・代理・核對・CBZ"),
    },
    "cn": {
        "about": "添加网站的步骤：先确认网站规定，再查看网页源代码。图片网址写在网页里只需配置文件 sites/mysite.yaml，被隐藏时再加上插件 plugins/mysite.py。"
                 "接着试运行，有误则修正；完成后可自己使用，或补上测试、翻译与说明后加入正式版。读取时依次为网址路由、章节列表、图片网址，再交给共用的下载核心",
        "rules": ("确认网站规定", "任一项不符，就不加入"), "rule": ("robots.txt 允许读取", "无需登录或付费", "没有真人验证"),
        "look": ("查看网页源代码", "按 Ctrl+U；程序不会执行网页的 JavaScript"), "find": ("章节列表在哪里", "图片网址在哪里"),
        "open": "图片网址写在网页里", "hidden": "图片网址被隐藏或加密",
        "yaml": "只写配置文件", "plugin": "配置文件加插件",
        "keys": (("url_patterns", "哪些网址属于这个网站"), ("list_container", "章节列表的范围"), ("list_item", "每一话的链接"), ("image_selector", "漫画图片")),
        "calls": (("resolve", "一话的图片网址（必需）"), ("list_chapters", "章节列表"), ("search", "按名称搜索"), ("about", "简介与封面")),
        "try": ("试运行", "确认话数齐全、顺序正确、图片能下载"), "window": "网站页点「重新加载」，再粘贴漫画网址", "url": "网址", "fix": "有误则修正",
        "own": ("自己使用", "放在 MangaGet 文件夹即可", "无需重新打包"),
        "ship": ("加入正式版", "再补上这些"), "parts": (("默认顺序", "site_registry.py"), ("测试", "test_sites.py"), ("翻译", "lang_en／lang_cn"), ("三语说明", "README、GUIDE")),
        "run": ("程序如何读取", "新网站只需提供前三步"),
        "steps": (("网址路由", "判断属于哪个网站"), ("章节列表", "配置文件或 list_chapters"), ("图片网址", "配置文件或 resolve")),
        "core": ("共用下载核心", "速度上限・代理・核对・CBZ"),
    },
    "en": {
        "about": "Adding a site: check the site's rules, then read the page source. If image addresses are in the page, a settings file, sites/mysite.yaml, is enough. "
                 "If they are hidden, add a plugin, plugins/mysite.py. Try it and fix what is wrong. Then use it yourself, or add tests, translations, and documents "
                 "to include it in MangaGet. The app reads a site in three steps, address, chapters, and images, and hands the rest to the shared download engine",
        "rules": ("Check the site's rules", "If any of these fails, stop here"), "rule": ("robots.txt allows it", "No login or payment", "No human check"),
        "look": ("Read the page source", "Press Ctrl+U. Page scripts are not run"), "find": ("Where chapters are listed", "Where image addresses are"),
        "open": "Image addresses are in the page", "hidden": "Image addresses are hidden",
        "yaml": "Settings file only", "plugin": "Settings and a plugin",
        "keys": (("url_patterns", "Addresses that belong to the site"), ("list_container", "The part that lists chapters"), ("list_item", "The link to each chapter"), ("image_selector", "The manga images")),
        "calls": (("resolve", "Images of a chapter (required)"), ("list_chapters", "The chapter list"), ("search", "Search by name"), ("about", "Summary and cover")),
        "try": ("Try it", "All chapters listed, in the right order, and images download"), "window": "Sites page > Reload, then paste a manga URL", "url": "URL", "fix": "Fix and retry",
        "own": ("Use it yourself", "Keep it in the MangaGet folder", "No need to rebuild the app"),
        "ship": ("Include it in MangaGet", "Add these as well"), "parts": (("Default order", "site_registry.py"), ("Tests", "test_sites.py"), ("Translations", "lang_en, lang_cn"), ("Documents", "README, GUIDE")),
        "run": ("How a site is read", "A new site supplies only the first three steps"),
        "steps": (("Address", "Finds the matching site"), ("Chapters", "Settings or list_chapters"), ("Images", "Settings or resolve")),
        "core": ("Shared download engine", "Speed limits, proxies, checks, CBZ"),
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


def draw_site(lang: str, dark: bool) -> None:
    t, p = SITE_WORDS[lang], Picture(lang, dark)
    p.box(0.5, 0.5, 959, 829, "back", "edge", 14)

    def head(x, y, number, words, green=False) -> None:
        p.out.append(f'<circle cx="{x + 12}" cy="{y - 6}" r="12" fill="{p.color("green" if green else "blue")}"/>')
        p.text(x + 12, y - 1.5, number, 13, "on", True, "middle")
        p.text(x + 32, y, words, 16.5, bold=True)

    # 1 規定、2 原始碼
    for x, number, key in ((18, "1", "rules"), (490, "2", "look")):
        p.box(x, 18, 452, 116, "card", "edge", 12)
        head(x + 16, 48, number, t[key][0])
        p.text(x + 16, 73, t[key][1], 12.5, "red" if key == "rules" else "soft", key == "rules")
    for i, words in enumerate(t["rule"]):
        p.chip(34 + i * 142, 88, 136, words, "mint", "green", size=11.5)
    for i, words in enumerate(t["find"]):
        p.chip(506 + i * 213, 88, 207, words, "sky")
    p.arrow("M472 76H486")

    # 3 兩種做法
    p.arrow("M716 138V190")
    p.arrow("M716 158H244V190")
    p.text(256, 180, t["open"], 12.5, "green", True)
    p.text(728, 180, t["hidden"], 12.5, "blue", True)
    for x, key, file, rows, fill, color in ((18, "yaml", "sites/mysite.yaml", "keys", "mint", "green"), (490, "plugin", "plugins/mysite.py", "calls", "sky", "blue")):
        p.box(x, 196, 452, 188, "card", color, 12)
        head(x + 16, 226, "3", t[key], color == "green")
        p.text(x + 436, 226, file, 12.5, color, True, "end", True)
        for i, (name, what) in enumerate(t[rows]):
            y = 244 + i * 33
            p.box(x + 16, y, 420, 28, fill, r=7)
            p.text(x + 28, y + 18.5, name, 12.5, color, True, mono=True)
            p.text(x + 160, y + 18.5, what, 12.5)

    # 4 試跑
    p.arrow("M244 390V420")
    p.arrow("M716 390V420")
    p.arrow("M742 420V390", True)
    p.text(752, 410, t["fix"], 12, "green", True)
    p.box(18, 426, 924, 100, "card", "edge", 12)
    head(34, 456, "4", t["try"][0])
    p.text(926, 455, t["try"][1], 12.5, "soft", at="end")
    p.chip(34, 474, 440, t["window"], "plain")
    p.chip(486, 474, 440, f"python smoke_test.py <{t['url']}> --images", "plain", mono=True)

    # 5 自己用，或加入正式版
    p.arrow("M168 532V562")
    p.arrow("M638 532V562")
    p.box(18, 568, 300, 104, "card", "green", 12)
    head(34, 598, "5", t["own"][0], True)
    p.text(34, 628, t["own"][1], 13)
    p.text(34, 650, t["own"][2], 12.5, "soft")
    p.box(334, 568, 608, 104, "card", "blue", 12)
    head(350, 598, "5", t["ship"][0])
    p.text(926, 597, t["ship"][1], 12.5, "soft", at="end")
    for i, (name, file) in enumerate(t["parts"]):
        x = 350 + i * 145
        p.box(x, 612, 141, 46, "sky", r=8)
        p.text(x + 70.5, 631, name, 12.5, bold=True, at="middle")
        p.text(x + 70.5, 648, file, 11, "soft", at="middle", mono=True)

    # 程式怎麼讀
    p.box(18, 690, 924, 122, "card", "edge", 12)
    p.text(34, 719, t["run"][0], 16.5, bold=True)
    p.text(926, 718, t["run"][1], 12.5, "soft", at="end")
    for i, (name, what) in enumerate((*t["steps"], t["core"])):
        x, w, last = 34 + i * 218, (238 if i == 3 else 200), i == 3
        p.box(x, 734, w, 62, "mint" if last else "sky")
        p.text(x + w / 2, 760, name, 14, "green" if last else "blue", True, "middle")
        p.text(x + w / 2, 781, what, 11.5, at="middle")
        if i:
            p.arrow(f"M{x - 16} 765H{x - 5}")
    p.save(f"add-site-{lang}{'-dark' if dark else ''}.svg", 830, t["about"])


def main() -> int:
    for lang in WORDS:
        for dark in (False, True):
            draw(lang, dark)
            draw_site(lang, dark)
    print(f"{len(WORDS) * 4} pictures in {DOCS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
