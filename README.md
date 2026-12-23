# MangaKit

[![Release: v16](https://img.shields.io/badge/Release-v16-2ea44f.svg)](https://github.com/ohpargsohp/MangaKit/releases)
[![Platform: Windows](https://img.shields.io/badge/Platform-Windows-0078D4.svg)](#supported-sites--environments)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

![MangaKit screenshots](docs/preview.png)

> **Paste a manga page URL, pick the chapters you want, and get complete, verified downloads — in a portable Windows app you can carry on a USB stick.**

A desktop manga downloader built with **Python + PySide6**. Each supported site is a small config file, so adding a simple site means writing YAML, not code.

> ⬇️ **[Download the latest version for Windows](https://github.com/ohpargsohp/MangaKit/releases/latest)** — no Python needed. See [Quick Start](#quick-start).
>
> 📖 Guides: **[繁體中文說明 (`README-TW.md`)](README-TW.md)** · **[Developer Guide (`docs/DEVELOPMENT-TW.md`, Traditional Chinese)](docs/DEVELOPMENT-TW.md)** · **[Site Template (`sites/_example.yaml`)](sites/_example.yaml)**

*The app interface is in Traditional Chinese. Titles and covers in the screenshots are made-up test data.*

---

## What It Can Do

- **Verify Every Page**: A chapter is marked complete only after every image is on disk and checked for a proper beginning and end. Interrupted downloads resume by fetching **only the missing or damaged pages**.
- **Tune Speed per Site**: Set how many images to download at once for each site. If a site starts rejecting requests, MangaKit slows down by itself.
- **Know When a New Chapter Is Out**: MangaKit checks your bookmarks and marks the ones with new chapters. Open one and the new chapters are already selected.
- **Pick Up Where You Left Off**: Close the app in the middle of a download and the unfinished tasks are still there next time, one click away.
- **Keep Your Library Handy**: Cover shelf, bookmarks, download history, and light / dark themes.
- **Add Sites Without Rebuilding**: Drop a YAML file into `sites/`. Sites that hide their image URLs get a small Python plugin in `plugins/`.
- **Stay Portable**: Settings, history, and downloads all live next to the app by default. Nothing is written to `AppData`.

---

## Supported Sites & Environments

✅ **Verified** means downloads have been confirmed on the live site.

| Site | Status | Example URL | Notes |
| :--- | :---: | :--- | :--- |
| **DM5 動漫屋** | ✅ | `https://www.dm5.com/manhua-…/` | Verified 2026-10 |
| **8comic 無限動漫** | ✅ | `https://www.8comic.com/html/….html` | Verified 2026-12; public reader only, the VIP reader is not supported |

> **OS note**: MangaKit is built for **Windows**. The code has few Windows-specific parts, but **macOS** and **Linux** are not supported targets and there is no packaging for them.

**Prerequisites** (to run or build from source):
- **Python 3.10+**
- The packages in [`requirements.txt`](requirements.txt): PySide6, requests, beautifulsoup4, PyYAML
- **PyInstaller**, only if you want to build the portable app

---

## Key Features

- **Site Configs as Data**: URL routing and chapter lists are described in `sites/*.yaml`. Copy a file to add a site, set `enabled: false` to pause it, or delete the file to remove it for good.
- **Hot-Loaded Plugins**: Put a new `.py` file in the built app's `plugins/` folder and it works without repackaging, as long as it only uses the standard library and packages already bundled.
- **No Browser or Node.js Needed**: DM5's packed JavaScript is unpacked in pure Python, and 8comic's page script runs in a built-in mini JavaScript interpreter ([`core/minijs.py`](core/minijs.py)).
- **Wrong-Image Protection**: For 8comic, every image URL is checked against the comic ID, chapter, and page number. A mismatch counts as a failure instead of being saved.
- **Damaged-File Checks**: Truncated files and error pages returned in place of images are rejected and retried, including half-finished images left by older versions.
- **Missing on the Site?**: If the site itself has lost a page or two, the chapter still completes and the task tells you which pages are gone.
- **Safe Saving**: Bookmarks, history, and settings survive a power cut. A damaged file is restored from its backup automatically.
- **One Exit for All Requests**: Browser headers, timeouts, and retries are defined once in [`core/http_gateway.py`](core/http_gateway.py), and each site can override them.
- **Crash Diagnostics**: Normal activity goes to `mangakit.log`; hard crashes leave a per-thread trace in `mangakit_crash.log`.

---

## Architecture

```mermaid
flowchart TB
    URL["Manga page URL"]

    subgraph Parse["1. Parse"]
        R["Route the URL<br/>sites/*.yaml"]
        C["Read the chapter list<br/>RSS / HTML selectors / plugin"]
        R --> C
    end

    subgraph Download["2. Download"]
        Q["Task queue<br/>your selected chapters"]
        I["Find image URLs<br/>generic selector or plugins/*.py"]
        D["Download images<br/>per-site speed, auto slow-down"]
        Q --> I --> D
    end

    subgraph Verify["3. Verify"]
        V{"Every page<br/>on disk?"}
        OK["Mark chapter complete<br/>.done"]
        V -- "Yes" --> OK
    end

    URL --> R
    C --> Q
    D --> V
    V -. "No: run again, fetch only missing pages" .-> Q
```

| Layer | What It Does | Where It Lives | Needs Code? |
| :--- | :--- | :--- | :--- |
| **1. Routing** | Matches a URL to a site | `url_patterns` in `sites/*.yaml` | No |
| **2. Chapter list** | Reads the title and chapter links | `sites/*.yaml` (RSS or HTML selectors) | Usually not |
| **3. Image URLs** | Finds the real image addresses | `image_selector`, or `plugins/<site>.py` | Only for sites that hide them |

---

## Quick Start

**Download the portable app** (recommended)

1. Open the [latest release](https://github.com/ohpargsohp/MangaKit/releases/latest) and download `MangaKit-v…-windows-x64.zip` under **Assets**.
2. Unzip it anywhere you like, such as `D:\MangaKit` or a USB stick. Avoid `C:\Program Files`, because the app saves its settings next to itself.
3. Run `MangaKit.exe`. If Windows shows a blue warning, click **More info → Run anyway**. It appears because the app is not code-signed.

To update, close MangaKit and copy the new version's files over your existing folder. Your settings, bookmarks, and history are kept.

**Run from source**

```
git clone https://github.com/ohpargsohp/MangaKit.git
cd MangaKit
pip install -r requirements.txt
python main.py
```

**Build the portable app** (Windows)

```
pip install -r requirements.txt pyinstaller
build.bat
```

The app is created in `dist\MangaKit\`. Copy the whole folder anywhere and run `MangaKit.exe`.

**Download your first manga**

1. Paste a manga page URL and click **解析** (Parse).
2. Select chapters: `Shift` for a range, `Ctrl` to add, or drag across them.
3. Click **下載** (Download) and follow progress on the **下載任務** (Tasks) page.

### Following New Chapters

1. Open a manga and click **加入書籤** (Add bookmark).
2. MangaKit checks your bookmarks when it starts, then every 6 hours while it stays open. Click **檢查更新** (Check for updates) on the **書籤** (Bookmarks) page to check right away.
3. Covers with new chapters get a **新 N 話** (N new) label. Double-click one, then click **下載** (Download).

Bookmarks are checked one at a time with a short pause, so sites are not flooded with requests. To turn off automatic checks, go to **設定** (Settings).

### Adding a Site

1. Copy `sites/_example.yaml` to `sites/mysite.yaml`.
2. Fill in `url_patterns`, `list_container`, `list_item`, and `image_selector`.
3. Restart the app, or click **重新載入** (Reload) on the **站台管理** (Sites) page.

If the site hides its image URLs, write `plugins/mysite.py` with a `resolve(gw, cfg, chapter_url)` function and set `image_plugin: mysite`. The [Developer Guide](docs/DEVELOPMENT-TW.md) covers the plugin rules.

### Running the Tests

```
python -m unittest discover -s tests -t .
```

The tests use a fake site on your own computer and never connect to a real one.

---

## Good to Know

- **If a task shows 部分完成 (Partially done)**: Some chapters could not be confirmed complete. Click **全部開始** (Start all) to fetch only what is missing.
- **If images suddenly drop to 0**: The site has probably changed its pages, so the plugin needs an update. Diagnostics are written to `mangakit.log`.
- **If you want a deleted built-in site back**: Delete `sites/_installed.json` and restart the app.
- **If you report a problem**: Attach both `mangakit.log` and `mangakit_crash.log`. Look through them first, since they contain the titles and URLs you downloaded.
- **If downloads start failing**: Lower that site's speed on the **設定** (Settings) page. High values can get you blocked temporarily.

---

## Privacy & Responsible Use

- **No Account, No Server in Between**: MangaKit has no telemetry and no server of its own. It connects only to the manga sites you use and the servers that host their images. Checking bookmarks for updates connects to those same sites, and you can turn it off.

| Data | Where It Stays |
| :--- | :--- |
| **Settings, history, bookmarks, unfinished tasks** | JSON files next to the app |
| **Cover cache and logs** | `cache/` and `*.log` next to the app |
| **Downloaded images** | `Comic/` next to the app, or a folder you choose |

- **Respect Copyright**: Downloads are for personal reading only. Do not redistribute them, and follow each site's terms.
- **Not Affiliated**: MangaKit is an independent project with no connection to the sites it supports.

---

## Credits & License

- **Author**: Gregory
- **8comic parsing**: Written from scratch, with reference to [WLComics](https://github.com/WebberLai/WLComics), [keiyoushi/extensions-source](https://github.com/keiyoushi/extensions-source) (also for the DM5 cover location), [ComicGUISpider](https://github.com/jasoneri/ComicGUISpider), [Comic-Toolbox](https://github.com/freedy82/Comic-Toolbox), and [ComicCrawler](https://github.com/eight04/ComicCrawler)
- **License**: Released under the [MIT License](LICENSE). Bundled third-party packages, including PySide6 (Qt), keep their own licenses.
