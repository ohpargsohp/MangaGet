# MangaGet

[![Release](https://img.shields.io/github/v/release/ohpargsohp/MangaGet?label=Release&color=2ea44f)](https://github.com/ohpargsohp/MangaGet/releases/latest)
[![Windows 10+](https://img.shields.io/badge/Windows-10%2B-0078D4)](https://github.com/ohpargsohp/MangaGet/releases/latest)
[![MCP: 22 tools](https://img.shields.io/badge/MCP-22_tools-6E56CF)](docs/GUIDE.md#let-ai-do-it)
[![License: MIT](https://img.shields.io/github/license/ohpargsohp/MangaGet?label=License&color=0a7bbb)](LICENSE)

*Vibe coded. Vibe used. Human approved.*

**A manga downloader for Windows that AI can operate directly.**

Search, download, fill in missing chapters, and follow new ones on DM5, 8comic, Mangabz, CopyManga, Manhuagui, Manhua1234, and GoDa. Use it yourself, or hand it to Claude, Antigravity, or another AI app that supports MCP.

**The app is available in English, Traditional Chinese, and Simplified Chinese. The manga is in Chinese.**

### [⬇️ Download for Windows](https://github.com/ohpargsohp/MangaGet/releases/latest)

Free, with no ads and no sign-up. Unzip it and run.

[User Guide](docs/GUIDE.md)　·　[Release Notes](https://github.com/ohpargsohp/MangaGet/releases)　·　[繁體中文](README-TW.md)　·　[简体中文](README-CN.md)

| Feature | What it does |
| :--- | :--- |
| **AI control** | Built-in MCP with 22 tools. Connects in one click, with no API key |
| **Permissions** | Nine kinds of action, each set to Off, Ask me, or Allow, with a log |
| **Seven-site search** | Searches seven sites at once in both Chinese scripts, and prefers one with the latest chapters |
| **Complete downloads** | Checks every page, fetches only what's missing, and resumes when your connection returns |
| **Source switching** | Moves one manga or the whole shelf to another site without downloading finished chapters again |
| **New chapter tracking** | Checks your bookmarks automatically, and asks first when the number of new chapters looks wrong |
| **Background work** | Needs no window when started by AI or a command, and notifies you when everything is done |
| **Proxies** | A separate order for each site and automatic failover, never a direct connection behind your back |
| **Verifiable security** | AI safeguards backed by tests, with known limits and ways to check them published |
| **Gentle on sites** | Limits simultaneous downloads, rests between chapters, and pauses when a site is busy |

**Install with AI**: Paste this into an AI that can run commands, such as Claude Code or Codex.

```
Follow https://raw.githubusercontent.com/ohpargsohp/MangaGet/main/llms.txt to install MangaGet for me and connect it to yourself.
```

---

## Why Use It With AI

**The AI knows manga. MangaGet knows the sites. You decide.**

Looking for manga often starts with an author, a genre, or a plot you half remember. A downloader needs an exact title, and these sites need it in Chinese. Without AI, closing that gap is your job: look up the works, write down the titles, try other translations, then search and download them one by one.

With AI, each side does what it's good at. The AI understands your description, lists the works, and tries other names. MangaGet connects to the sites, downloads, and checks every page. You ask and pick.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/workflow-en-dark.svg">
  <img src="docs/workflow-en.svg" alt="Getting manga without AI and with AI. Without AI, you look up titles online, write them down, then search, pick chapters, and download each one: 12 steps for 5 titles. With AI, you ask and pick, and the AI searches and downloads each title: 2 steps. MangaGet downloads in the background either way" width="960">
</picture>

<sub>Steps are counted from the workflow, not timed. They leave out retries when a title isn't found, approvals for large downloads, and checking the results.</sub>

| | Without AI | With AI |
| :--- | :--- | :--- |
| **Where you start** | You need the Chinese title | An author, a genre, or a plot is enough |
| **Getting 5 titles** | 12 steps: look up, write down, 5 searches, 5 downloads | 2 steps: ask and pick |
| **Different translations** | You try another title yourself | The AI tries the Taiwan, mainland China, or Japanese title |
| **Your role** | Doing every step | Deciding what to read |
| **What you need** | Nothing else. Just open the app | An AI app connected to MangaGet |
| **Watch out for** | The title has to be right | The AI's list can be wrong, so check it before you pick |

**Once connected, start like this**: Replace `___` with an author, a genre, or a plot.

```
List manga that match this: ___. Check my shelf first and mark the ones I have. Add a short summary for each and mark the finished ones. After I pick, download them with MangaGet.
```

AI is optional. Everything also works from the window.

---

## Install

1. **[Download](https://github.com/ohpargsohp/MangaGet/releases/latest)** `MangaGet-v…-windows-x64.zip`, unzip it, and run `MangaGet.exe`. Avoid `C:\Program Files`, where the app can't save its settings.
2. On the **AI** page, click **Connect** next to your AI app. This also turns on AI access.
3. Quit that AI app completely and open it again. You can now use MangaGet by chatting.

| AI app | How to connect | Tested |
| :--- | :--- | :--- |
| **Antigravity** | One click | Used for real |
| **Claude Desktop** | One click | Not yet from inside the app |
| **ChatGPT desktop app** | One click. The website isn't supported | Not yet. Built from OpenAI's documentation |
| **Claude Code, Codex** | Click **Copy instructions** and paste them to the AI, which connects itself | The connection commands |
| **GitHub Copilot CLI, Qwen Code, OpenClaw** | Same as above | Not yet. Built from their documentation |
| **DeepSeek Harness, VS Code, OpenCode, Hermes, Codex** | Click **Copy settings** and choose the app to get its own format | Not yet. Built from their documentation |
| **Cherry Studio, Cursor, Trae, Kimi Code, and similar** | Click **Copy settings** and choose **General** | Not yet. Built from their documentation |

Models such as DeepSeek and Qwen work through apps like Cherry Studio. An AI that runs only on a website or phone can't reach programs on your computer. [How to connect each app](docs/GUIDE.md#connecting-other-ai-apps)

**Use a skill instead**: AI that runs commands, such as Claude Code, Codex, or Antigravity, can also use MangaGet through a [skill file](skills/mangaget/SKILL.md), with the same permissions. Each command starts MangaGet's current version, so an update doesn't require restarting the AI app. When something needs your approval, only the MangaGet window asks. It hasn't been tried in the AI apps yet. Paste this into the AI, with your own folder:

```
Read https://raw.githubusercontent.com/ohpargsohp/MangaGet/main/skills/mangaget/SKILL.md and follow its steps to install it as your skill. My MangaGet is in D:\MangaGet.
```

**If Windows says it "protected your PC"**: The app has no paid digital signature, so Windows doesn't recognize it. If the file came from [this project's release page](https://github.com/ohpargsohp/MangaGet/releases), click More info → Run anyway. GitHub builds each release from the public code, with a [SHA-256 you can check](docs/GUIDE.md#check-your-download). [Other cases](docs/GUIDE.md#when-windows-blocks-mangaget)

---

## Using It With AI

> **You**: Which manga on my shelf skip a chapter? Get the missing ones.
>
> **AI**: *Stardust Corner Store* is missing chapter 50, and *Paper Boat Route* is missing 12 and 13. The sites have all three, and they're now queued.

<sub>An example with made-up titles.</sub>

The AI plans the steps. MangaGet carries them out, checks the results, and reports back. They talk over MCP, the common standard for connecting AI apps to outside tools.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/agent-en-dark.svg">
  <img src="docs/agent-en.svg" alt="MangaGet architecture: AI apps send requests over MCP and commands over mangaget-cli. Both pass four checks: connection, permissions, cumulative limits, and your approval. What you do in the window runs directly. MangaGet then queues, schedules, downloads, and verifies, each site uses its own connection or proxy, and AI actions go to the audit log" width="960">
</picture>

| Limits of AI | How MangaGet handles them |
| :--- | :--- |
| Reading the screen and clicking is error-prone | Provides 22 tools with well-defined inputs |
| Details get lost in long lists | Returns only what matters, such as "chapters 1-49, 51-68" |
| It can't wait through a long download | Returns a task number at once and says when it should finish |
| It relies on its memory of the chat, which may be out of date | Reports what is on your disk with every download |
| Several AI apps can interfere with each other | One program does all the work in one queue |

MangaGet starts in the background when an AI needs it, with no window open. Downloads continue after you close the AI app. [More in the guide](docs/GUIDE.md#let-ai-do-it)

---

## Downloads and Sources

Everything also works from the window, without AI.

![Four steps: search by title, pick chapters, download, keep it on your shelf](docs/preview-en.png)

<sub>The titles and covers in the pictures are made up.</sub>

- **Site speed and time left**: Rates each site from real downloads on your computer and estimates when a download will finish.
- **Health check**: Examines your disk, connection, sites, and schedule, and explains how to fix any problem.
- **CBZ conversion**: Saves a CBZ copy for tablets and leaves the original images unchanged.
- **Languages**: English, Traditional Chinese, and Simplified Chinese. You can switch at any time.

### Balanced Downloads

Spreads unfinished manga over several sites that download at the same time, and shows the estimated time before you apply it. For the author's queue of 709 chapters, the estimate dropped from 69 minutes to **28**.

![The Rescan sources window: 1, see the latest chapter on each site; 2, click Balanced; 3, the bottom left shows how many chapters each site gets and about how many minutes that takes](docs/balanced-en.png)

<sub>Estimated from speeds measured on the author's computer. Results depend on your network and the sites. DM5 uses Simplified Chinese, so chapters that move there will be in Simplified.</sub>

---

## Proxies

Supports HTTP and SOCKS5. Without its own setting, MangaGet uses the Windows proxy.

| Feature | What it does |
| :--- | :--- |
| **An order for each site** | One order for everything, and a separate one for any site that needs it |
| **Automatic failover** | Switches to the next proxy when one fails, and back once it's stable. If all of them fail, downloads wait and **never fall back to a direct connection** |
| **Per-site speed test** | Measures how fast each proxy reaches each manga site and orders them by result |
| **Daily adjustment** | Optional. Compares steadiness first, then speed, and changes the order only for a gain of 30% or more |
| **Bulk import** | Paste several at once, or read the HTTP and SOCKS5 nodes in a Clash configuration file |
| **Password protection** | Encrypted on Windows. AI, logs, and the health check never see addresses or passwords |

![The Proxy tab: the list of proxies on top, and below it the seconds each proxy takes to reach each manga site, the daily adjustment switch, and recent changes](docs/proxy-en.png)

Proxies are not a way around site limits: when a site asks MangaGet to wait, it waits, whichever proxy it uses. [Setup](docs/GUIDE.md#using-a-proxy)

---

## Security

<img src="docs/ai-en.png" alt="The AI page: the main switch and Connect buttons on top, and a three-way choice for each permission below" width="620">

| Area | Design |
| :--- | :--- |
| **Connection** | AI access is off by default, accepts only this computer, refuses requests from web pages, and uses a new token each time the app opens |
| **Permissions** | Nine kinds of action, each set to Off, Ask me, or Allow. AI can't change them, and changes made from outside to loosen them need your confirmation |
| **Approval** | Deleting files, managing sites, and changing folders are always asked in MangaGet's own window, never taken on an AI app's word |
| **Cumulative limits** | Amounts are counted over an hour, so small batches add up. Deleting files, or taking manga off the shelf or bookmarks, always asks above 5 manga. A refused request can't be repeated for 10 minutes |
| **Prompt injection** | Website text is marked as data and stripped of line breaks and invisible characters, so it can't pose as a message from MangaGet |
| **Argument checks** | Nothing runs when AI passes an argument the tool doesn't have, a typo, or an empty list, so "delete one chapter" can't become the whole manga, or the whole shelf |
| **Files** | Deleted files go only to the Recycle Bin. System folders and network paths are refused |
| **Updates** | Not installed unless the SHA-256 matches the one on GitHub. A failed update returns to the old version |
| **Audit log** | Records who did what, to which manga, how it was approved, which request it was, and why it failed, as well as refused requests and wrong tokens |

**Verify it yourself**: Every safeguard has a test. `python tools/guard_check.py` removes 41 safeguards one at a time in a temporary copy and confirms that the tests fail.

This covers only what goes through MangaGet. It can't restrain an AI that controls your computer directly. **[AI Security](docs/AI-SECURITY.md)** has the full list, comparisons with OWASP, CIS, and CoSAI, known limits, and steps to check them. It is the project's own review, not a third-party audit.

<details>
<summary><b>The 22 tools available to AI</b></summary>

<br>

| Tool | Purpose | Permission |
| :--- | :--- | :--- |
| `list_shelf` | List the shelf: downloaded, new, and missing chapters | Look |
| `get_manga` | Look up one manga's chapters and gaps | Look |
| `search_manga` | Search seven sites at once in both Chinese scripts | Look |
| `get_status` | Report progress, time left, reasons for failures, and site speeds | Look |
| `check_new` | Check bookmarks for new chapters | Look |
| `review_new` | Handle new chapters held back because their number looked wrong | Look; downloading always asks; skipping needs Shelf and bookmarks |
| `check_health` | Run the health check | Look |
| `find_other_sites` | Find the same manga on other sites | Look |
| `get_settings` | Show settings and sites | Look |
| `show_window` | Open the MangaGet window | Look |
| `download` | Download chosen or missing chapters | Download |
| `download_new` | Download all new chapters | Download |
| `verify_chapters` | Check page counts without downloading again | Download |
| `manage_downloads` | Pause, resume, reorder, and remove downloads | Manage downloads |
| `edit_shelf` | Edit the shelf and bookmarks | Shelf and bookmarks |
| `convert_cbz` | Convert to CBZ and switch automatic conversion | Convert to CBZ |
| `rescan_sources` | Rescan, balance, and change sources in bulk | Look; moving needs Change site |
| `use_other_site` | Download some chapters or a whole manga from another site | Change site |
| `delete_files` | Move a manga's files to the Recycle Bin | Delete files |
| `change_settings` | Change speed, site order, folders, and other settings | Change settings |
| `manage_sites` | Turn sites on or off, add, edit, and delete them | Manage sites |
| `check_request` | See whether a request was approved | None needed |

</details>

---

## Command Line

`mangaget-cli.exe` offers the same functions as AI, under the same switch and permissions, for scripts and schedules:

```
mangaget-cli shelf --show new
mangaget-cli download "星塵便利店" 50-60 --wait
mangaget-cli download-new --wait
```

[All commands and daily scheduling](docs/GUIDE.md#using-commands)

---

## Supported Sites

| Site | Text | Notes |
| :--- | :---: | :--- |
| [DM5 動漫屋](https://www.dm5.com/) | Simplified | For restricted manga, first turn on **Confirm age automatically** on the Sites page |
| [8comic 無限動漫](https://www.8comic.com/) | Traditional | The VIP section isn't supported |
| [Mangabz](https://mangabz.com/) | Traditional | |
| [CopyManga 拷貝漫畫](https://www.2026copy.com/) | Mixed | The site requires at least 10 seconds between chapters |
| [Manhuagui 漫畫櫃](https://www.manhuagui.com/) | Mixed | Backup. At least 10 seconds between pages. The site blocks IP addresses that go too fast. For restricted manga, first turn on **Confirm age automatically** on the Sites page |
| [Manhua1234 漫畫1234](https://m.wmh1234.com/) | Mixed | Backup. Some chapters are translated by AI. Member-only and paid chapters aren't downloaded |
| [GoDa G站漫畫](https://godamh.com/) | Mixed | Backup. Some manga update late, and some images carry a site banner |

All seven were tested with real downloads in December 2026. A site that changes its pages may stop working until MangaGet is updated.

---

## Adding a Site

A simple site needs only a settings file. If a site hides its image addresses, add a Python plugin as well.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/add-site-en-dark.svg">
  <img src="docs/add-site-en.svg" alt="Adding a site: check the site's rules, then read the page source. If image addresses are in the page, a settings file, sites/mysite.yaml, is enough. If they are hidden, add a plugin, plugins/mysite.py. Try it and fix what is wrong. Then use it yourself, or add tests, translations, and documents to include it in MangaGet. The app reads a site in three steps, address, chapters, and images, and hands the rest to the shared download engine">
</picture>

| Step | What to do |
| :--- | :--- |
| **1. Check the site's rules** | `robots.txt` must allow the manga, chapter, and search pages, with no login, payment, or human check. If any of these fails, don't add the site |
| **2. Read the page source** | Press Ctrl+U on a manga page and a chapter page, and find where the chapters and image addresses are. MangaGet doesn't run page scripts, so go by the source |
| **3. Write a settings file** | Copy [`sites/_example.yaml`](sites/_example.yaml) to `sites/mysite.yaml` and fill in the URL patterns, the chapter list, and the images |
| **3. Write a plugin if needed** | If the image addresses aren't in the source, create `plugins/mysite.py` and add `image_plugin: mysite` to the settings file. Searching by name also needs a plugin |
| **4. Try it** | Press **Reload** on the **Sites** page, paste a manga URL, and check the chapters, their order, and the images. When running from source, `python smoke_test.py <URL> --images` checks the chapter list and image addresses |
| **5. Use it or include it** | For your own use, there is no need to rebuild, and updates keep your files. To include it in MangaGet, add the default order, tests, translations, and documents in three languages |

The shared download engine handles speed limits, proxies, page checks, resuming, and CBZ, so a new site doesn't need its own code for these.

[Settings and plugin examples](docs/GUIDE.md#adding-a-site) · [Checklist for including a site](docs/DEVELOPMENT-TW.md#新增一個站台) (Traditional Chinese)

---

## FAQ

**Which systems are supported?**<br>
The download runs on 64-bit Windows 10 or later. Linux and Mac can [run it from source](docs/GUIDE.md#using-it-on-linux-or-mac). Linux was tested on Ubuntu 24.04. **Mac has not been tested.** Phones aren't supported.

**Can I read manga in the app?**<br>
Not at present. Manga is saved as ordinary images that any viewer can open, or you can convert it to CBZ.

**How do I update?**<br>
An **Update** button appears on the left when a new version is out. It does the rest and keeps your shelf and settings. For v28 and earlier, copy the new files over the old ones once.

**Does it collect personal data?**<br>
No. There is no account, and your shelf and history stay on your computer. Apart from the manga sites, MangaGet contacts GitHub at most once a day to look for a new version, which you can turn off. When a download fails or you run a health check, it also contacts Microsoft, GitHub, or 1.1.1.1 to see whether you're online. If you connect an AI app, what it looks up is sent to that AI's provider.

**Does using AI cost extra?**<br>
MangaGet is free. Costs and limits for the AI app depend on its provider.

**What if downloads keep failing?**<br>
The site is usually busy or limiting speed. Wait a while, then click **Get missing pages**. For other cases, see the [User Guide](docs/GUIDE.md#troubleshooting).

**Is this the same app as MangaKit?**<br>
Yes, renamed in v25. Copy the new version over the old folder. If you use a new folder, MangaGet offers to copy your old data when it first opens.

---

## Terms of Use

Downloads are for personal reading only. Please don't redistribute them, follow each site's rules, and support official releases where they exist. MangaGet is an independent personal project with no connection to these sites.

---

<details>
<summary><b>Development</b></summary>

<br>

Written in Python with PySide6. Requires Python 3.10 or later. These commands are for Windows. For Linux and Mac, see the [User Guide](docs/GUIDE.md#using-it-on-linux-or-mac).

```
git clone https://github.com/ohpargsohp/MangaGet.git
cd MangaGet
pip install -r requirements.txt
python main.py
```

| Topic | Document or command |
| :--- | :--- |
| Add a site (simple ones need no code) | [Adding a Site](#adding-a-site) |
| Architecture | [Developer Guide](docs/DEVELOPMENT-TW.md) (Traditional Chinese) |
| Have an AI change the code | [AGENTS.md](AGENTS.md) |
| Add an MCP tool | [Developer Guide: MCP](docs/DEVELOPMENT-TW.md#讓-ai-使用mcpv31-起) (Traditional Chinese) |
| Run the tests (against fake local sites) | `python -m tests` |
| Verify the AI safeguards | `python tools/guard_check.py` |
| Build the app | `pip install pyinstaller`, then `build.bat`. The result is in `dist\MangaGet\` |

</details>

## Credits & License

**Roles**

- **Gregory** (author): Sets the direction and design principles, and approves every version
  - Main ideas: assigning work the way Kubernetes does, sites that run independently, going easy on the sites, rescanning and balancing sources in bulk, and built-in MCP with graded permissions. He uses the app on his own shelf and finds design problems that automated tests miss
  - Proxies and security (v47–v55): Set the full requirements for proxies, including a separate order for each site, automatic failover, and adjustment by health, and ruled out rotating IPs to avoid blocks. Insisted that the speed test cover every manga site, that the Simplified Chinese interface use local wording, and that AI safeguards come with evidence others can check and be compared with MCP security benchmarks
  - Recent (v56–v65): Reported manga on Manhuagui whose chapters couldn't be read, and decided the app should be able to confirm age automatically. Asked for a public step-by-step diagram for adding a site, had tests added for 8comic, and had download efficiency and review comments evaluated before choosing what to change. Asked whether the site code was original and followed best practice, and approved the fixes. Asked for support for DeepSeek and more AI apps, and chose which ones to include. Came up with the workflow where the AI finds titles, the user picks, and MangaGet downloads. Decided to provide the skill as a single file, with no button in the app
- **Claude** (Anthropic's AI assistant): Produces the code, tests, packages, documentation, translations, and pictures under his direction
  - Proxies and security (v47–v55): Built proxy failover, per-site speed tests, and daily adjustment, the interface and documents in three languages, the AI audit log, and the security page. Checked the tests by removing 38 safeguards one at a time, and found and fixed flaws such as a way around the hourly limits and unknown arguments being ignored
  - Recent (v56–v65): Built age confirmation for Manhuagui, a single exit for error messages sent to AI, and the diagram and examples for adding a site. Checked 8comic parsing against Node.js, and fixed a way to use up memory and some silent wrong answers. Measured efficiency from real download records, then shortened the check before resuming, cut reconnections, and let speed recover after a slowdown. Limited the size of pages and images, stopped addresses given by a site from reaching the user's own network, and removed the stalls that hostile pages could cause. Surveyed how AI apps connect and provided six settings formats. Drew the workflow comparison, guided the AI to follow it, and made one request cover several manga with a single approval. Capped the length of replies to AI, and added a decision list, upgrade tests on data from old versions, and a check that tests aren't removed. Wrote the skill file
- **Antigravity** (Google's AI development tool): Reviews the code and makes suggestions
  - Main contributions: found problems in updating and CBZ conversion, and suggested the CBZ format, the windowless and command-line design, and checking all sites for new chapters at once
  - Proxies and security (v47–v55): Suggested the structure of the proxy list and bulk import and what the AI audit log should record, compared MangaGet with the CIS benchmark, pointed out gaps in request numbers, message size, and error messages, and pointed out slow searches and a problem with the packaging list
  - Recent (v56–v65): Reviewed v55 and pointed out error messages that exposed raw text and incomplete argument checks. Reviewed the download code and pointed out repeated plugin loading, repeated checks of downloaded images, frequent reconnections, and speed that never recovered. Suggested checking the shelf before recommending titles. Studied the Arroxy project and proposed the decision list, the old-data tests, and the protection for tests. Pointed out that commands didn't answer in JSON when AI access was off

**References and license**

- **Site parsing**: Original code. How the pages of 8comic, DM5, Manhuagui, GoDa, and Manhua1234 are laid out and read follows [keiyoushi/extensions-source](https://github.com/keiyoushi/extensions-source) (Apache License 2.0). The steps that restore GoDa's image list are adapted from it
- **8comic** also refers to [WLComics](https://github.com/WebberLai/WLComics), [ComicGUISpider](https://github.com/jasoneri/ComicGUISpider), [Comic-Toolbox](https://github.com/freedy82/Comic-Toolbox), and [ComicCrawler](https://github.com/eight04/ComicCrawler). **DM5**: Getting a whole chapter's images at once follows [ComicCrawler](https://github.com/eight04/ComicCrawler)
- **Reminders on website text, AI that connects itself, the reply length limit, the decision list, old-data tests, and test protection**: Ideas from [Arroxy](https://github.com/Arroxy/Arroxy), with original code
- **Holding back unusual new chapters, waiting while offline, health check**: Ideas from [MeManga](https://github.com/meellm/MeManga), with original code
- **CBZ book details**: The `ComicInfo.xml` format, which originated with ComicRack
- **MCP**: Implemented from the public [Model Context Protocol](https://modelcontextprotocol.io/) specification and checked with the official [Python SDK](https://github.com/modelcontextprotocol/python-sdk)
- **SOCKS5 connections**: Uses [PySocks](https://github.com/Anorov/PySocks) (BSD-3-Clause)
- **What AI Security is compared with**: [OWASP MCP Top 10](https://owasp.org/www-project-mcp-top-10/), [CIS MCP Server Benchmark](https://www.cisecurity.org/benchmark/ai-benchmarks), and [CoSAI MCP Security](https://www.coalitionforsecureai.org/wp-content/uploads/2026/09/model-context-protocol-security-v2.0.pdf). Tool descriptions are scanned with [Cisco MCP Scanner](https://github.com/cisco-ai-defense/mcp-scanner)
- **Simplified/Traditional tables**: Based on [OpenCC](https://github.com/BYVoid/OpenCC) (Apache License 2.0)
- **License**: Released under the [MIT License](LICENSE). Bundled third-party packages, including PySide6 (Qt), keep their own licenses
