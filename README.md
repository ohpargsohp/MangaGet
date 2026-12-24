# MangaKit

[![Release: v23](https://img.shields.io/badge/Release-v23-2ea44f.svg)](https://github.com/ohpargsohp/MangaKit/releases)
[![Platform: Windows](https://img.shields.io/badge/Platform-Windows-0078D4.svg)](#supported-sites--environments)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

![MangaKit screenshots](docs/preview-en.png)

> **Search by title or paste a manga page URL, pick the chapters you want, and get complete, verified downloads — in a portable Windows app you can carry on a USB stick.**

A desktop manga downloader built with **Python + PySide6**. Each supported site is a small config file, so adding a simple site means writing YAML, not code.

> ⬇️ **[Download the latest version for Windows](https://github.com/ohpargsohp/MangaKit/releases/latest)** — no Python needed. See [Quick Start](#quick-start).
>
> 📖 Guides: **[繁體中文說明 (`README-TW.md`)](README-TW.md)** · **[Developer Guide (`docs/DEVELOPMENT-TW.md`, Traditional Chinese)](docs/DEVELOPMENT-TW.md)** · **[Site Template (`sites/_example.yaml`)](sites/_example.yaml)**

*The app is available in English and Traditional Chinese. Titles and covers in the screenshots are made-up test data.*

---

## What It Can Do

- **Find Manga by Title**: Type a title to search all four sites together. **Simplified and Traditional Chinese give the same results**, and manga already on your shelf is marked.
- **Verify Every Page**: A chapter is marked complete only after every image is on disk and checked for a proper beginning and end. Interrupted downloads resume by fetching **only the missing or damaged pages**.
- **Go Easy on Sites, at Your Own Pace**: For each site, set how many images to download at once and how long to rest between chapters. If a site says it is busy, MangaKit waits as long as it asks, and stops if chapters keep failing.
- **Four Sites**: DM5, 8comic, Mangabz, and CopyManga (拷貝漫畫), all searched at once.
- **A Summary for Every Manga**: Summaries are added to everything on your shelf. Hover over a cover to read one.
- **Manage Your Shelf**: Add manga you already have on disk, filter, sort, and remove several at once. Removing can be undone, and deleted files only ever go to the Recycle Bin.
- **Keep Going When a Site Goes Down**: Move a manga to another site without downloading everything again, or replace just one bad chapter.
- **Know When a New Chapter Is Out**: MangaKit checks your bookmarks and marks the ones with new chapters. Open one and the new chapters are already selected.
- **Pick Up Where You Left Off**: Close the app in the middle of a download and the unfinished tasks are still there next time, one click away.
- **A Bookshelf, Covers First**: Large covers fill the window and show how much is downloaded and how many chapters are new. Each manga page takes its colors from its cover. Light and dark themes included.
- **Use It in English or Chinese**: Switch at the bottom of the sidebar. It changes right away, even in the middle of a download.
- **Add Sites Without Rebuilding**: Drop a YAML file into `sites/`. Sites that hide their image URLs get a small Python plugin in `plugins/`.
- **Stay Portable**: Settings, history, and downloads all live next to the app by default. Nothing is written to `AppData`.

---

## Supported Sites & Environments

✅ **Verified** means downloads have been confirmed on the live site.

| Site | Status | Example URL | Notes |
| :--- | :---: | :--- | :--- |
| **DM5 動漫屋** | ✅ | `https://www.dm5.com/manhua-…/` | Verified 2026-12 |
| **8comic 無限動漫** | ✅ | `https://www.8comic.com/html/….html` | Verified 2026-12; public reader only, the VIP reader is not supported |
| **Mangabz** | ✅ | `https://mangabz.com/…bz/` | Verified 2026-12; Traditional Chinese |
| **CopyManga 拷貝漫畫** | ✅ | `https://www.2026copy.com/comic/…` | Verified 2026-12; the site asks for 10 seconds between pages, so chapters are at least that far apart. If it moves to a new address, change `base_url` in `sites/copymanga.yaml` |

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
- **Fewer Requests**: A DM5 chapter takes one page to find every image URL, instead of one lookup for every two pages. A missing page costs only that page. The older method is kept as a fallback.
- **Wrong-Image Protection**: For 8comic, every image URL is checked against the comic ID, chapter, and page number. A mismatch counts as a failure instead of being saved.
- **Damaged-File Checks**: Truncated files and error pages returned in place of images are rejected and retried, including half-finished images left by older versions.
- **Missing on the Site?**: If the site itself has lost a page or two, the chapter still completes and the task tells you which pages are gone.
- **Safe Saving**: Bookmarks, history, and settings survive a power cut. A damaged file is restored from its backup automatically.
- **One Exit for All Requests**: Browser headers, timeouts, and retries are defined once in [`core/http_gateway.py`](core/http_gateway.py), and each site can override them.
- **Crash Diagnostics**: Normal activity goes to `mangakit.log`; hard crashes leave a per-thread trace in `mangakit_crash.log`.

---

## Architecture

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/architecture-en-dark.svg">
  <img src="docs/architecture-en.svg" alt="MangaKit architecture: a manga URL or a bookmark check goes through Parse, Download, and Verify; missing pages go back to Download" width="960">
</picture>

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

When a new version is out, a reminder appears near the bottom of the sidebar. Click it to open the download page. To update, close MangaKit and copy the new version's files over your existing folder. Your settings, bookmarks, and history are kept.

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

1. Type a manga title and click **Search**, then double-click a cover in the results. You can also paste a manga page URL and click **Parse**.
2. Select chapters: `Shift` for a range, `Ctrl` to add, or drag across them.
3. Click **Download** and follow progress on the **Tasks** page. Chapters download from the first one, so you can start reading early. To get the newest first, change **Download order** in **Settings**. Move queued tasks up or down to choose what downloads first.

### Searching by Title

- **Either script works**: 鬼滅之刃 and 鬼灭之刃 find exactly the same manga. MangaKit asks each site both ways, because some sites use Simplified, some use Traditional, and some mix them.
- **See where it comes from**: The line under each title names the site and shows the number of chapters or the latest one.
- **No accidental duplicates**: Manga you already have is marked **On your shelf**. The same title on another site is marked **Same title on shelf**.
- **Weak matches stay hidden**: Some sites fill the page with vaguely similar titles. Click **N less similar** to see them.
- **If nothing turns up**: Try a shorter title. Only the first page of each site's results is used. MangaKit converts characters, not translations, so a manga with different names in Taiwan and China needs the other name.

### The Shelf

- **What is on it**: Manga you downloaded, bookmarked, or added from disk. Only you can remove them. Clearing the history does not touch the shelf.
- **Find something**: Type in the box at the top and the shelf filters right away, in either Chinese script. Press `Enter` to search online. You can also show only **New chapters** or **Incomplete** ones.
- **Open a manga**: Double-click a cover, or point at it and click **Chapters**, to reload its chapters.
- **See the progress**: The blue line at the bottom of a cover shows how much is downloaded, and the text under the title says how many chapters are left. Once everything is complete, it shows how many chapters are on your disk, even if you moved or deleted some yourself.
- **More actions**: Right-click a cover for the full menu. With the keyboard, use the arrow keys and `Enter`.
- **Hidden buttons**: On the **Tasks** page, point at a queued or finished task to open its folder or remove it. Queued tasks can also be moved up or down.

### Managing the Shelf

- **Add from disk**: Lists folders that are not on the shelf yet. Adding them does not move any files. Manga downloaded with MangaKit get their site back automatically. For others, right-click the cover and choose **Find its site**.
- **Remove from shelf**: Removes the entry and its bookmark. **The files stay.** Click **Undo** if you change your mind.
- **Delete files**: Moves the whole folder to the **Recycle Bin**, after asking. If it does not fit there, nothing is deleted.
- **Several at once**: Click **Manage**, pick covers, then choose what to do.

### Reading Summaries

- **Automatic**: Manga on your shelf get their summaries one by one in the background.
- **Where to read them**: Hover over a cover on the shelf, or look at the top of the manga page. Click it to read everything.
- **Manga whose site is unknown**: MangaKit looks up the title on each site and only accepts an exact match, in either Chinese script. The window says when a summary was found by title. If it is a different manga, click **Remove**.
- **To refresh one**: Open the summary and click **Get again**.

### Changing Sites

- **The whole manga**: Right-click a cover and choose **Follow on another site**, or click **Change site** on the manga page. MangaKit first shows how many of your chapters match, and nothing changes until you click **Switch**. Matching chapters are not downloaded again, and the bookmark moves too.
- **Only some chapters**: If a chapter never completes or looks bad, select it and click **Other site**. Your old copy is replaced only when the new one is complete, and goes to the Recycle Bin.
- **Pages from different sites are never mixed in one chapter**, because their page counts and cropping differ.

### Following New Chapters

1. Open a manga and click **Add bookmark**.
2. MangaKit checks your bookmarks when it starts, then every 6 hours while it stays open. Click **Check for updates** on the **Bookmarks** page to check right away.
3. Covers with new chapters get an **N new** label. Double-click one, then click **Download**.

Bookmarks are checked one at a time with a short pause, so sites are not flooded with requests. To turn off automatic checks, go to **Settings**.

### Adding a Site

1. Copy `sites/_example.yaml` to `sites/mysite.yaml`.
2. Fill in `url_patterns`, `list_container`, `list_item`, and `image_selector`.
3. Restart the app, or click **Reload** on the **Sites** page.

If the site hides its image URLs, write `plugins/mysite.py` with a `resolve(gw, cfg, chapter_url)` function and set `image_plugin: mysite`. Add `search(gw, cfg, text)` to the same file to make the site searchable. The [Developer Guide](docs/DEVELOPMENT-TW.md) covers the plugin rules.

### Running the Tests

```
python -m unittest discover -s tests -t .
```

The tests use a fake site on your own computer and never connect to a real one.

---

## Good to Know

- **If a task says chapters aren't confirmed complete**: Some pages are still missing. Click **Get missing pages** on that row to fetch only those.
- **If images suddenly drop to 0**: The site has probably changed its pages, so the plugin needs an update. Diagnostics are written to `mangakit.log`.
- **If you want a deleted built-in site back**: Delete `sites/_installed.json` and restart the app.
- **If the bookshelf says "to check"**: The folders exist, but MangaKit has not confirmed that every page is there. They usually come from very old versions or other tools. Open the manga, select those chapters, and click **Download**. Only missing pages are fetched.
- **If starting MangaKit brings up a window that was already open**: Only one copy can run per folder, because two would overwrite each other's files. Copies in different folders can run together.
- **If you want to know your version**: Look at the bottom of the sidebar, or **Version** in **Settings**.
- **If you report a problem**: Attach both `mangakit.log` and `mangakit_crash.log`. Look through them first, since they contain the titles and URLs you downloaded.
- **If the app is in the wrong language**: Click **中文** or **English** at the bottom of the sidebar. Chapter and site names always stay as the site writes them, so they keep matching your folders.
- **If a task stops and says 3 chapters in a row failed**: The site may be busy or blocking downloads. Click **Get missing pages** on that row later and it continues with what is left.
- **If you want to turn a site off for a while**: On the **Settings** page, use the switch on that site's card.
- **If downloads start failing**: On the **Settings** page, lower **Images at once** and raise **Rest per chapter** for that site. Going too fast can get you blocked temporarily.

---

## Privacy & Responsible Use

- **No Account, No Server in Between**: MangaKit has no telemetry and no server of its own. It connects only to the manga sites you use and the servers that host their images. Titles you search for go only to those sites, and Simplified/Traditional conversion happens on your computer. Checking bookmarks for updates connects to those same sites, and you can turn it off. MangaKit also asks GitHub at most once a day whether there is a new version. It only reads the version number and never downloads by itself, and **Settings** has a switch for that too.

| Data | Where It Stays |
| :--- | :--- |
| **Settings, shelf, summaries, history, bookmarks, unfinished tasks** | JSON files next to the app |
| **Cover cache and logs** | `cache/` and `*.log` next to the app |
| **Downloaded images** | `Comic/` next to the app, or a folder you choose |

- **Respect Copyright**: Downloads are for personal reading only. Do not redistribute them, and follow each site's terms.
- **Not Affiliated**: MangaKit is an independent project with no connection to the sites it supports.

---

## Credits & License

- **Author**: Gregory
- **8comic parsing**: Written from scratch, with reference to [WLComics](https://github.com/WebberLai/WLComics), [keiyoushi/extensions-source](https://github.com/keiyoushi/extensions-source) (also for the DM5 cover location), [ComicGUISpider](https://github.com/jasoneri/ComicGUISpider), [Comic-Toolbox](https://github.com/freedy82/Comic-Toolbox), and [ComicCrawler](https://github.com/eight04/ComicCrawler)
- **Simplified/Traditional tables**: Based on [OpenCC](https://github.com/BYVoid/OpenCC) (Apache License 2.0)
- **License**: Released under the [MIT License](LICENSE). Bundled third-party packages, including PySide6 (Qt), keep their own licenses.
