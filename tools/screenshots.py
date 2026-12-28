"""
tools/screenshots.py — 重拍 README 和使用說明的截圖：docs/*.webp，三種語言各一套

    pip install pillow
    python tools/screenshots.py              全部
    python tools/screenshots.py proxy ai     只拍某幾張

改了畫面就重跑一次，不要自己截圖：用的漫畫名、封面、代理全是假的，不會拍到使用者自己的書架，也不會連到真的網站。
檔名：繁體沒有字尾，簡體是 -cn，英文是 -en。
"""

from __future__ import annotations

import colorsys
import json
import os
import random
import shutil
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

import requests  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402
from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtGui import QPixmap  # noqa: E402
from PySide6.QtWidgets import QScrollArea, QWidget  # noqa: E402

from tests.helper import JPG, qt_app  # noqa: E402  先載入它：不會去問 GitHub、不會跳通知
from core import ai_apps, chapter_store  # noqa: E402
from core.ai_port import ToolError  # noqa: E402
from core.download_manager import DownloadTask, TaskState  # noqa: E402
from core.hanzi import simplified  # noqa: E402
from core.parser_engine import Chapter, ParseResult, SearchHit  # noqa: E402
from core.sources import Offer  # noqa: E402
from core.speedtest import Result  # noqa: E402
from engine.saved import SavedCounts  # noqa: E402
from gui.covers import CoverStore  # noqa: E402
from gui.main_window import PAGE_SITES, MainWindow  # noqa: E402
from gui.parse_thread import ParseThread  # noqa: E402
from gui.rescan_dialog import RescanDialog  # noqa: E402

app = qt_app()
LANGS = {"zh": "", "cn": "-cn", "en": "-en"}
BLUE, GOLD, INK = "#0b4a80", "#ffb020", "#1b1300"
SEARCH, TASKS, CBZ, AI = 0, 1, 4, 5             # 哪一頁，順序跟 gui/main_window.py 一樣
AT = time.mktime((2026, 12, 27, 9, 30, 0, 0, 0, -1))

TITLES = {
    "zh": ["在地下城迷路的第七位鍊金術師，靠著一本食譜當上了城主", "雨夜的郵差", "星塵便利店", "貓與鐵匠", "第三艦隊的早餐", "沒有月亮的動物園",
           "山腳下的修錶店", "紙船航線", "第九號電梯", "獅子先生的花店"],
    "en": ["The Seventh Alchemist, Lost in a Dungeon, Became Lord with a Cookbook", "The Postman of Rainy Nights", "Stardust Corner Store",
           "The Cat and the Blacksmith", "Breakfast with the Third Fleet", "A Zoo without a Moon", "The Watch Shop by the Hill", "Paper Boat Route",
           "Elevator No. 9", "Mr. Lion's Flower Shop"]}
FOUND = {"zh": ["星塵", "星塵便利店", "星塵旅人", "小小星塵", "星塵便利店 番外", "遠方的星塵", "星塵列車", "星塵與海"],
         "en": ["Stardust", "Stardust Corner Store", "Stardust Traveler", "Little Stardust", "Stardust Corner Store: Extra", "Far Stardust", "Stardust Express",
                "Stardust and the Sea"]}
INTRO = {"zh": "海邊的小鎮有一間只在下雨天開門的紙船店，客人把說不出口的話寫在紙上，折成小船放進水溝，隔天早上就會漂到那個人的門前。",
         "en": "In a small seaside town there is a paper boat shop that only opens on rainy days. People write down what they could never say and set it afloat."}
CAPTIONS = {"zh": ["搜尋七個網站", "選擇章節", "下載並逐張檢查", "收進書架，追蹤新話"],
            "cn": ["搜索七个网站", "选择章节", "下载并逐张检查", "收进书架，追踪更新"],
            "en": ["Search seven sites", "Choose chapters", "Download and verify", "Keep and follow on the shelf"]}
BALANCED = {"zh": ("分流：由多個網站同時下載", ("比較各站最新話", "選擇「分流」", "確認預估時間")),
            "cn": ("分流：由多个网站同时下载", ("比较各站最新话", "选择“分流”", "确认预估时间")),
            "en": ("Balanced: several sites download at once", ("Compare the latest chapters", "Click Balanced", "Check the estimated time"))}
WORDS = {"zh": {"q": "星塵", "site": "範例漫畫站", "ch": "第{n}話", "last": "最新 第{n}話", "all": "{n}話 完", "proxy": ("東京", "新加坡", "台北")},
         "en": {"q": "Stardust", "site": "Example Manga Site", "ch": "Chapter {n}", "last": "Latest: {n}", "all": "{n} chapters", "proxy": ("Tokyo", "Singapore", "Taipei")}}
COUNTS = [59, 48, 90, 32, 61, 77, 12, 31, 33, 26]


def say(table: dict, lang: str):
    """簡體的從繁體轉。"""
    if lang in table:
        return table[lang]

    def turn(x):
        return simplified(x).replace("著", "着") if isinstance(x, str) else {k: turn(v) for k, v in x.items()} if isinstance(x, dict) else type(x)(map(turn, x))
    return turn(table["zh"])


def url(i: int) -> str:
    return f"https://example.com/manga/{i}"


def cover(seed: int, dest: Path) -> None:
    """假封面：漸層、幾片三角形和一個月亮。"""
    r = random.Random(seed)
    w, h, hue = 800, 1066, r.random()

    def color(turn, s, v):
        return tuple(int(255 * x) for x in colorsys.hsv_to_rgb(turn % 1, s, v))
    top, low, im = color(hue, 0.5, 0.9), color(hue + 0.15, 0.7, 0.35), Image.new("RGB", (w, h))
    d = ImageDraw.Draw(im, "RGBA")
    for y in range(h):
        d.line([(0, y), (w, y)], fill=tuple(int(a + (b - a) * y / h) for a, b in zip(top, low, strict=True)))
    for _ in range(7):
        d.polygon([(r.randrange(w), r.randrange(h // 2, h)) for _ in range(3)], fill=(*color(hue + r.uniform(-0.2, 0.2), 0.6, 0.9), 120))
    d.ellipse([w * 0.33, h * 0.22, w * 0.69, h * 0.22 + w * 0.36], fill=(255, 255, 255, 235))
    dest.parent.mkdir(parents=True, exist_ok=True)
    im.resize((400, 533), Image.LANCZOS).save(dest, "JPEG", quality=92)


def settle(times: int = 8) -> None:
    for _ in range(times):
        app.processEvents()


def photo(w: QWidget, scale: float = 2) -> Image.Image:
    """用兩倍大小畫，字才清楚。"""
    settle()
    pm = QPixmap(w.size() * scale)
    pm.setDevicePixelRatio(scale)
    pm.fill(w.palette().window().color())
    w.render(pm)
    with tempfile.TemporaryDirectory() as tmp:
        pm.save(f"{tmp}/x.png")
        return Image.open(f"{tmp}/x.png").convert("RGB")


def keep(im: Image.Image, name: str, lang: str) -> None:
    to = ROOT / "docs" / f"{name}{LANGS[lang]}.webp"
    im.save(to, "WEBP", lossless=True, quality=100, method=6)      # 不失真，檔案不到 PNG 的一半
    print(f"{to.name:20} {im.width}x{im.height}  {to.stat().st_size // 1024} KB", flush=True)


def font(size: int, bold: str = "Bold", lang: str = "zh"):
    for i in range(10):
        f = ImageFont.truetype(f"/usr/share/fonts/opentype/noto/NotoSansCJK-{bold}.ttc", size, index=i)
        if ("SC" if lang == "cn" else "TC") in f.getname()[0]:
            return f
    raise SystemExit("Noto Sans CJK is needed: sudo apt install fonts-noto-cjk")


def window(lang: str, size: tuple[int, int], **settings) -> MainWindow:
    d = Path(tempfile.mkdtemp())
    shutil.copytree(ROOT / "sites", d / "sites")
    (d / "sites" / "demo.yaml").write_text(f"name: {say(WORDS, lang)['site']}\nurl_patterns: ['example\\.com']\n", "utf-8")
    (d / "settings.json").write_text(json.dumps({"language": lang, "theme": "light", "auto_check": False, "version_check": False} | settings), "utf-8")
    w = MainWindow(d)
    w.resize(*size)
    w.show()
    return w


def close(w: MainWindow) -> None:
    w.dl.tasks.clear()
    w.close()
    shutil.rmtree(w.base_dir, ignore_errors=True)


def fill(w: MainWindow, lang: str) -> None:
    """書架、書籤、任務都放一些假的。"""
    titles, t = say(TITLES, lang), say(WORDS, lang)

    def name(n):
        return t["ch"].format(n=n)
    for i in range(10):
        cover(i * 7 + 3, w.covers.files(url(i))[0])
    for i in reversed(range(10)):
        w.bookmarks.add({"title": titles[i], "url": url(i), "time": "2026-12-20 10:00:00"})
        w.shelf.add({"title": titles[i], "url": url(i), "site": "demo", "site_key": "demo", "path": f"/none/{i}", "time": f"2026-12-{23 - i:02d} 10:00:00"})
        old = [Chapter(name(k), f"/c/{i}/{k}") for k in range(COUNTS[i], 0, -1)]
        w.updates.record(url(i), old)
        w.updates.record(url(i), [Chapter(name(k), f"/c/{i}/{k}") for k in range(COUNTS[i] + {1: 2, 4: 1}.get(i, 0), COUNTS[i], -1)] + old)
    w._folder_of = lambda r: Path("/none") / str(next((x["path"].rsplit("/", 1)[1] for x in w.shelf.all() if x["url"] == r.get("url")), "q"))
    w.saved._known = {str(Path(f"/none/{i}")): (22 if i == 7 else COUNTS[i], 0) for i in range(10)}
    cfg = w.registry.sites["demo"]
    for i, state, done, page, text, args in (
            (0, TaskState.RUNNING, 17, (12, 26), "", {}), (2, TaskState.RUNNING, 75, (0, 0), "休息 {n} 秒，接著下載 {title}", {"n": 2, "title": name(76)}),
            (4, TaskState.QUEUED, 0, (0, 0), "", {}), (8, TaskState.QUEUED, 0, (0, 0), "", {}),
            (1, TaskState.DONE, 48, (0, 0), "完成，全部章節已確認齊全", {}), (3, TaskState.PARTIAL, 30, (0, 0), "{n} 章未確認齊全，按「全部開始」可再補", {"n": 2})):
        task = w.dl.add_task(cfg, titles[i], [Chapter(name(k), "u") for k in range(COUNTS[i])], w.base_dir / "x", url(i))
        task.state, task.done_chapters, task.ok_chapters, task._submitted = state, done, done, state == TaskState.QUEUED
        task.cur_chapter_title, (task.cur_done, task.cur_total) = name(done + 1), page
        if text:
            task.say(text, **args)
    w._refresh_lists()
    w._refresh_bookmarks()
    w._refresh_tasks()
    settle()


# ---------- 每一張 ----------
def preview(lang: str) -> None:
    size, titles, t, panels = (1120, 740), say(TITLES, lang), say(WORDS, lang), []
    w = window(lang, size)
    fill(w, lang)
    w._go(SEARCH)
    w.shelf_wall._hot = (2, "open")
    shelf = photo(w)

    s, sites = w.searcher, [c for c in w.registry.all_sites() if c.key != "demo"]
    s.text, s.sites, s.waiting, s.errors = t["q"], {c.key: c for c in sites}, set(), {}
    s._hits = {c.key: [] for c in sites}
    for i, name in enumerate(say(FOUND, lang)):
        at = url(2) if i == 1 else f"https://example.com/found/{i}"
        cover(7 * 2 + 3 if i == 1 else i * 5 + 97, w.search_covers.files(at)[0])
        more = t["last"].format(n=(72, 90, 41)[i % 3]) if i % 3 != 2 else t["all"].format(n=31)
        for c in [sites[i % len(sites)], *(sites[2:4] if i == 1 else [])]:
            s._hits[c.key].append(SearchHit(name, at if c is sites[i % len(sites)] else f"{at}?{c.key}", "", more, True))
    w.url_input.setText(t["q"])
    w.start_stack.setCurrentIndex(1)
    w._show_results()
    w.result_wall._hot = (1, "open")
    w.pages.setFocus()
    panels.append(photo(w))

    w._pending_url = url(7)
    with mock.patch.object(chapter_store, "quick_status", lambda _o, _n, u, _i=None: "done" if int(u.rsplit("/", 1)[1]) <= 22 else ""), \
            mock.patch.object(Path, "is_dir", lambda _s: True):
        w._parse_thread = ParseThread(w.gw, w.registry, w._pending_url, w.dl.gate_of)
        w._on_parsed(ParseResult(titles[7], [Chapter(t["ch"].format(n=k), f"/c/7/{k}") for k in range(31, 0, -1)], {}), w.registry.sites["demo"])
        w._go(SEARCH)
        w.root_label.set_full(w.root_label.full().replace("/none/7", f"D:\\Comic\\{titles[7]}").replace("\\none\\7", f"D:\\Comic\\{titles[7]}"))
        for k in range(3):
            w.chapter_grid.item(k).setSelected(True)
        w.intros.put(url(7), say(INTRO, lang), t["site"], False)
        w.hero.intro.set_text(w.intros.text(url(7)))
        panels.append(photo(w))
    w._go(TASKS)
    panels += [photo(w), shelf]
    close(w)

    gap, head = 44, 104
    out = Image.new("RGB", (size[0] * 2 + gap * 3, (size[1] + head) * 2 + gap * 3 - 10), BLUE)
    d, mask = ImageDraw.Draw(out), Image.new("L", (size[0] * 2, size[1] * 2), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size[0] * 2 - 1, size[1] * 2 - 1), 36, fill=255)
    mask = mask.resize(size, Image.LANCZOS)
    for k, (im, words) in enumerate(zip(panels, say(CAPTIONS, lang), strict=True)):
        x, y = gap + (k % 2) * (size[0] + gap), gap - 8 + (k // 2) * (size[1] + head + gap)
        d.ellipse((x, y + 10, x + 68, y + 78), fill="#ffffff")
        d.text((x + 34, y + 43), str(k + 1), font=font(44, "Black"), fill=BLUE, anchor="mm")
        d.text((x + 90, y + 44), words, font=font(48, "Bold", lang), fill="#ffffff", anchor="lm")
        out.paste(im.resize(size, Image.LANCZOS), (x, y + head), mask)
    keep(out, "preview", lang)


LATEST = [(90, 90, 90, None, 88, 90, None), (345, 283, 345, None, 340, None, 330), (176, 261, None, None, 250, 261, None), (58, 102, 102, None, None, 102, None),
          (23, 23, 23, None, 23, None, 23), (None, None, None, 174, 174, None, None), (40, 39, 40, None, None, 40, None), (61, 61, None, None, 60, None, 61)]
LEFT = (60, 138, 94, 20, 0, 0, 47, 33)          # 每一部還有幾話沒抓


def rescan(lang: str) -> None:
    w = window(lang, (1240, 800))
    fill(w, lang)
    w.registry.sites.pop("demo", None)
    w.dl.tasks.clear()
    with mock.patch.object(RescanDialog, "_start", lambda _s: None), mock.patch.object(w, "_save_settings", lambda: None):
        d = RescanDialog(w, w.shelf.all()[:8])
        keys, by = [c.key for c in d.sites], {c.key: c for c in d.sites}
        for i, r in enumerate(d.rows):
            for k, n in zip(keys, LATEST[i], strict=True):
                r.offers[k] = None if n is None else Offer(by[k], f"https://x/{k}/{n}", [Chapter(f"第{j}話", f"{k}{j}") for j in range(n, 0, -1)],
                                                           [None] * (3 if i == 3 and k == "dm5" else 50), 50)
            r.key = r.pick = keys[{4: 0, 5: 3}.get(i, 1)]
            d._suggest(r)
            if LEFT[i]:
                w.dl.tasks.append(DownloadTask(cfg=by[r.key], title=r.title, chapters=[Chapter(str(j), str(j)) for j in range(LEFT[i])],
                                               out_dir=r.folder, source_url=r.rec["url"]))
        d._bulk("spread")
        d.resize(1140, 640)
        d.show()
        plain = photo(d)
        keep(plain, "rescan", lang)

        def spot(x: QWidget, width: int = 0) -> tuple[int, int, int, int]:
            at = x.mapTo(d, QPoint(0, 0))
            return at.x() * 2, at.y() * 2, (width or x.width()) * 2, x.height() * 2
        load = spot(d.load, d.load.fontMetrics().horizontalAdvance(d.load.full()))
        table, spread = spot(d.table), spot(d.plan_btns["spread"])
        columns = sum(d.table.columnWidth(k) for k in range(1, d.table.model().columnCount())) * 2 if hasattr(d.table, "columnWidth") else 0
        d.reject()
    close(w)

    title, steps = say(BALANCED, lang)
    top, side = 200, 56
    out = Image.new("RGB", (plain.width + side * 2, plain.height + top + side), BLUE)
    p = ImageDraw.Draw(out)
    p.text((side, 74), title, font=font(62, "Black", lang), fill="#ffffff", anchor="lm")
    x = side
    for i, words in enumerate(steps, 1):
        p.ellipse((x, 124, x + 50, 174), fill=GOLD)
        p.text((x + 25, 148), str(i), font=font(32, "Black"), fill=INK, anchor="mm")
        f = font(34, "Bold", lang)
        p.text((x + 66, 149), words, font=f, fill="#ffffff", anchor="lm")
        x += 66 + int(f.getlength(words)) + 56
    mask = Image.new("L", plain.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, plain.width - 1, plain.height - 1), 28, fill=255)
    out.paste(plain, (side, top), mask)

    def ring(n: int, x: int, y: int, w: int, h: int, right: bool = True) -> None:
        x, y = x + side, y + top
        p.rounded_rectangle((x, y, x + w, y + h), 22, outline=GOLD, width=6)
        cx, cy = (x + w if right else x), y
        p.ellipse((cx - 30, cy - 30, cx + 30, cy + 30), fill=GOLD)
        p.text((cx, cy - 1), str(n), font=font(36, "Black"), fill=INK, anchor="mm")
    if columns:
        ring(1, table[0] + table[2] - columns - 24, table[1] + 8, columns + 8, table[3] - 16, right=False)
    ring(2, spread[0] - 8, spread[1] - 8, spread[2] + 16, spread[3] + 16)
    ring(3, load[0] - 12, load[1] - 8, load[2] + 28, load[3] + 16)
    keep(out, "balanced", lang)


def ai(lang: str) -> None:
    apps = [ai_apps.App(k, n, Path(k)) for k, n in (("claude", "Claude Desktop"), ("antigravity", "Antigravity"), ("chatgpt", "ChatGPT"))]
    with mock.patch("core.ai_apps.find", return_value=apps), mock.patch("core.ai_apps.state", side_effect=lambda a, _c: "no" if a.key == "chatgpt" else "here"):
        w = window(lang, (1000, 1430 if lang == "en" else 1400), ai={"on": True})
        w._go(AI)
        keep(photo(w, 1.6), "ai", lang)
        w._settings["ai"] = {"on": False, "allow": {"delete": "do", "download": "do", "source": "ask"}}
        titles, t, desk = say(TITLES, lang), say(WORDS, lang), w.desk

        def busy():
            raise ToolError(f"These are downloading. Pause them first: {titles[7]}")
        size = (lambda i, n: f"{titles[i]}　{n} {say({'zh': '話'}, lang)}") if lang != "en" else (lambda i, n: f"{titles[i]} ({n} chapters)")
        desk.look("Claude", "搜尋「{text}」", text=t["q"])
        desk.act("download", "Claude", lambda: ({}, lambda: None), "下載《{title}》{n} 話", [t["ch"].format(n=n) for n in (50, 51)], 2, title=titles[2], n=2)
        desk.act("delete", "Claude", lambda: ({}, None), "把 {n} 部的檔案丟到資源回收筒", [size(3, 32), size(8, 33)], 0, 2, n=2)
        try:
            desk.act("delete", "Antigravity", busy, "把 {n} 部的檔案丟到資源回收筒", [size(7, 31)], 0, 1, n=1)
        except ToolError:
            pass
        for yes, by, i in ((True, "window", 1), (False, "chat", 6)):
            r = desk.requests[desk.act("source", "Claude", lambda: ({}, None), "把 {n} 部換到建議的網站", [titles[i]], 1, n=1)["request"]]
            desk.decide(r, yes, by)
        for k, row in enumerate(desk.rows()):
            row["at"] = AT - k * 420
            row["ref"] = f"{'a3f9' if row['who'] == 'Claude' else '7c20'}-{31 - k * 2}"
        w.resize(1000, 640)
        settle()
        w._ai_show_log()
        settle()
        for area in w.pages.currentWidget().findChildren(QScrollArea):
            area.verticalScrollBar().setValue(area.verticalScrollBar().maximum())
        keep(photo(w, 1.6), "ai-log", lang)
        close(w)


def proxy(lang: str) -> None:
    w = window(lang, (1000, 800), proxy_auto=True)
    w.registry.sites.pop("demo", None)
    ids = [w.proxies.put(n, kind, f"192.0.2.{10 + i}", port).id for i, (n, kind, port) in
           enumerate(zip(say(WORDS, lang)["proxy"], ("http", "socks5", "http"), (8080, 1080, 3128), strict=True))]
    w._pick_proxy("", ids)
    w.diary.touched.clear()
    keys = [c.key for c in w.registry.all_sites()]
    seconds = {ids[0]: (0.62, 0.71, 0.66, 0.35, 0.48, 0.74, 0.69), ids[1]: (0.41, 0.95, 0.44, 0.52, 0.33, 0.58, 0.47), ids[2]: (0.77, 0.28, 0.80, 0.91, None, 0.39, 0.72)}
    w.diary.last, w.diary.seen = AT, set(ids)
    now = time.time()
    w.diary.looks = {k: {p: [[now, s[i], 4 if p == ids[2] else 5]] * 3 for p, s in seconds.items()} for i, k in enumerate(keys)}
    good, took = w.diary.latest()
    w._tested, w._took = {p: Result(good=n) for p, n in good.items()}, took
    w._tune_proxies()
    for m in w.diary.moves:
        m["at"] = AT
    w._go(PAGE_SITES)
    w._show_tab("proxies")
    w._refresh_sites()
    settle()
    w.resize(1000, min(1000, w.proxy_scroll.widget().sizeHint().height() + 110))
    keep(photo(w, 1.6), "proxy", lang)
    close(w)


def cbz(lang: str) -> None:
    titles, t = say(TITLES, lang), say(WORDS, lang)
    w = window(lang, (1120, 700))
    w.download_root = w.base_dir / "Comic"

    def pump(ready, most: float = 20) -> None:
        end = time.monotonic() + most
        while not ready() and time.monotonic() < end:
            app.processEvents()
    folders = []
    for i, chapters, sure, hole in ((2, 24, 24, ()), (0, 12, 3, ()), (7, 8, 8, (3, 2)), (3, 5, 5, ())):
        f = w.download_root / f"{i}"
        for n in range(1, chapters + 1):
            c = f / t["ch"].format(n=n)
            c.mkdir(parents=True)
            for page in range(1, 20):
                if (n, page) != hole:
                    (c / f"{page:03d}.jpg").write_bytes(JPG * 120)
            if n <= sure:
                (c / ".done").write_text(json.dumps({"images": 19, "checked": True}))
        rec = {"title": titles[i], "url": url(i), "site": t["site"], "site_key": "demo", "path": str(f), "time": "2026-12-01"}
        w.shelf.add(rec)
        w.bookmarks.add({k: rec[k] for k in ("title", "url", "site", "site_key", "time")}, dedup_key="url")
        folders.append(f)
    from core.cbz import place
    w._settings["cbz_root"] = str(w.base_dir / "CBZ")
    w.maker.root = w.base_dir / "CBZ"
    w._go(CBZ)
    pump(lambda: w._cbz_comics and all(c.sources is not None or c.gone for c in w._cbz_comics.values()))
    w._cbz_picked = {place(folders[0]), place(folders[3])}
    w._cbz_go()
    pump(lambda: w.maker.left() == 0)
    (folders[3] / t["ch"].format(n=2) / "020.jpg").write_bytes(JPG)         # 轉完之後又多一頁，要重轉
    (folders[3] / t["ch"].format(n=2) / ".done").write_text(json.dumps({"images": 20}))
    end = time.monotonic() + 1
    pump(lambda: time.monotonic() > end and not w._cbz_timer.isActive())
    w._cbz_look()
    w._cbz_picked = {place(folders[1]), place(folders[2])}
    w._settings["cbz_auto"] = True
    w.cbz_auto.setChecked(True)
    end = time.monotonic() + 1
    pump(lambda: time.monotonic() > end)
    w.toast.hide()
    w._cbz_show()
    w.cbz_root_label.set_full("E:\\CBZ")
    keep(photo(w, 1.6), "cbz", lang)
    close(w)


ALL = {"preview": preview, "rescan": rescan, "ai": ai, "proxy": proxy, "cbz": cbz}


def main() -> int:
    names = sys.argv[1:] or list(ALL)
    if wrong := [n for n in names if n not in ALL]:
        raise SystemExit(f"No such picture: {', '.join(wrong)}. Choose from: {', '.join(ALL)}")
    with mock.patch.object(SavedCounts, "count", lambda *_a: None), mock.patch.object(CoverStore, "request", lambda *_a, **_k: None), \
            mock.patch.object(CoverStore, "request_image", lambda *_a, **_k: None), \
            mock.patch("requests.Session.send", side_effect=requests.ConnectionError("offline")):
        for name in names:
            for lang in LANGS:
                ALL[name](lang)
    return 0


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)              # 不等 Qt 收拾：視窗都關好了
