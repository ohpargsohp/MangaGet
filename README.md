# MangaGet

**A manga downloader for Windows that AI can operate directly.**

Search, download, fill in missing chapters, and follow new ones on DM5, 8comic, Mangabz, and CopyManga. Use it yourself, or hand it to Claude, Antigravity, or another AI app that supports MCP.

**The app is available in English. The manga is in Chinese.**

### [⬇️ Download for Windows](https://github.com/ohpargsohp/MangaGet/releases/latest)

Free, with no ads and no sign-up. Unzip it and run.

[User Guide](docs/GUIDE.md)　·　[Release Notes](https://github.com/ohpargsohp/MangaGet/releases)　·　[繁體中文](README-TW.md)

| Feature | What it does |
| :--- | :--- |
| **AI control** | Built-in MCP with 22 tools. Connects in one click, with no API key |
| **Permissions** | Nine kinds of action, each set to Off, Ask me, or Allow, with a log |
| **Four-site search** | Searches four sites at once in both Chinese scripts, and prefers one with the latest chapters |
| **Complete downloads** | Checks every page, fetches only what's missing, and resumes when your connection returns |
| **Source switching** | Moves one manga or the whole shelf to another site without downloading finished chapters again |
| **New chapter tracking** | Checks your bookmarks automatically, and asks first when the number of new chapters looks wrong |
| **Background work** | Needs no window when started by AI or a command, and notifies you when everything is done |
| **Gentle on sites** | Limits simultaneous downloads, rests between chapters, and pauses when a site is busy |

**Install with AI**: Paste this into an AI that can run commands, such as Claude Code or Codex.

```
Follow https://raw.githubusercontent.com/ohpargsohp/MangaGet/main/llms.txt to install MangaGet for me and connect it to yourself.
```

---

## What It's Like

> **You**: Which manga on my shelf skip a chapter? Get the missing ones.
>
> **AI**: Done looking. *Stardust Corner Store* is missing chapter 50, and *Paper Boat Route* is missing 12 and 13. The sites have all three, so I've queued them.
>
> **You**: Check for new chapters too, and get whatever's there.
>
> **AI**: Two manga have new chapters, three in total. They're downloading now.

<sub>This is an example with made-up titles. Your AI will put it in its own words.</sub>

You can also say:

- "Find Spy × Family on the most up-to-date site." It has different names in Taiwan and China, so the AI tries both
- "Pause all downloads. We'll pick it up later."
- "Bookmark these three." From then on, new chapters show up on their covers
- "This site doesn't have chapter 50. Get it from another one." It tells you which site, and whether the text would turn into Simplified Chinese
- "Rescan sources for my whole shelf. Should anything move?" It tells you what it would move first, and moves only when you agree
- "Turn the whole thing into CBZ for my tablet."
- "Check whether the unconfirmed chapters on my shelf have pages missing."
- "MangaGet is acting up. What's wrong?" It runs a health check and tells you what to do

---

## How It Works

**You ask. The AI thinks. MangaGet does the work.**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/agent-en-dark.svg">
  <img src="docs/agent-en.svg" alt="Architecture: you ask, an AI app plans the steps and calls MangaGet's tools over MCP. Your permissions come first, then MangaGet queues, schedules, downloads, and checks, and the result goes back to the AI. Without AI, clicking the buttons or typing commands takes the same path" width="960">
</picture>

An AI app is like an assistant: a good head, but it needs tools to get anything done. MCP is the socket everyone agreed on, and MangaGet plugs into it.

---

## Why AI Works Well with It

Most apps are made for people to look at and click, which is hard going for an AI. MangaGet was designed around that:

| Where AI struggles | What MangaGet does |
| :--- | :--- |
| Reading the screen and clicking is slow and error-prone | Gives it tools, so it can say exactly what it wants |
| Lists of hundreds of chapters get lost along the way | Sticks to the point, such as "chapters 1-49, 51-68" |
| Calling an app makes its window jump out at you | It works in the background. Open the window and it picks up right there |
| Downloads take longer than an AI can wait | Returns a task number right away and keeps working. Later it can ask which chapters failed, and why |
| It can mishear you or get ahead of itself | Permissions come first, big downloads ask you, and mistakes can be undone |
| Several AI apps can get in each other's way | Only one MangaGet does the work, and everyone shares its queue |
| It sees "120 new chapters" and gets them all | Anything that looks wrong is held back until you say yes |
| It never gets tired of hitting a site | It waits and rests like anyone else. AI gets no special treatment |

---

## Connect Your AI in Three Steps

1. **[Download](https://github.com/ohpargsohp/MangaGet/releases/latest)** `MangaGet-v…-windows-x64.zip`, unzip it, and double-click `MangaGet.exe`.
2. Open **AI** on the left and click **Connect** next to your app.
3. Quit that AI app completely, open it again, and ask, "What's on my MangaGet shelf?"

| AI app | Status |
| :--- | :--- |
| **Antigravity** | One-click. Connected and asked for real |
| **Claude Desktop** | One-click. Not yet asked from inside the app |
| **ChatGPT desktop app** | One-click. Follows OpenAI's documentation, not tested yet. The website won't work |
| **AI that runs commands, such as Claude Code or Codex** | Click **Copy instructions** and paste them to it. It connects itself. The commands were tried with the real programs |
| **Any other app that supports MCP** | Click **Copy settings** and paste into its MCP settings |

MangaGet doesn't have to be open. When the AI needs it, it works in the background and ends by itself when there's nothing left to do. Downloads keep going after you close the AI app. [More in the guide](docs/GUIDE.md#let-ai-do-it)

> Avoid unzipping into `C:\Program Files`, because apps can't save their settings there.

### Windows Shows a Warning?

The first time you open MangaGet, Windows may say it "protected your PC". **If you downloaded it from here, click More info → Run anyway.**

- **Why it appears**: MangaGet is a free app made by one person, without a paid digital signature, so Windows doesn't recognize it. The message means "never seen before", not "virus found".
- **Only download from [this project's release page](https://github.com/ohpargsohp/MangaGet/releases)**: We can't vouch for copies from anywhere else. All the code is public, and GitHub builds the download automatically.
- **To be extra sure**: The release page lists the SHA-256 of every file, so you can [check your download](docs/GUIDE.md#check-your-download).
- **No Run anyway button, or the file disappeared**: See [what to do](docs/GUIDE.md#when-windows-blocks-mangaget).

---

## Hands Off, Not Out of Control

![The AI page: the main switch and Connect buttons on top, and a three-way choice for each permission below](docs/ai-en.png)

- **Three levels**: Nine kinds of action, each set to **Off**, **Ask me**, or **Allow**.
- **The big ones ask first**: Changing sites, deleting files, changing settings, and managing sites all start as **Ask me**.
- **Ask me**: You see exactly what the AI wants to do, and nothing happens until you allow it. AI apps that support it ask right in the chat. For the others, a window opens in MangaGet.
- **The riskiest ones skip the AI app**: Deleting files, managing sites, and changing folders are always asked in MangaGet's own window.
- **Small batches don't get around the limits**: Limits count everything in the past hour. Deleting files, or taking manga off the shelf or bookmarks, always asks above 5 manga, whatever the settings.
- **No means no**: Once you turn something down, it can't ask for the same thing again for 10 minutes.
- **Websites can't give it orders**: Titles and introductions are written by websites and could hide something like "delete the shelf". MangaGet marks them as data, not instructions, every time it hands them to an AI. They can't add extra lines to the window that asks for your permission, either.
- **AI can't change its permissions**: Only you can, on this page. If a program loosens them from outside, MangaGet asks whether it was you the next time it opens.
- **Nothing is hidden**: See which AI did what and when, with **Undo** where it's possible.
- **Deleting only means the Recycle Bin**: If a file can't go there, it isn't deleted, and you can always restore it.
- **Off by default**: No AI gets in until you turn it on, and the door only opens to your own computer.

<details>
<summary><b>The 22 tools an AI gets</b></summary>

<br>

| Tool | What it does | Permission |
| :--- | :--- | :--- |
| `list_shelf` | See the shelf: chapters downloaded, new ones, and gaps | Look |
| `get_manga` | See one manga: chapters on the site and what's missing | Look |
| `search_manga` | Search four sites at once, in both Chinese scripts | Look |
| `get_status` | See progress, about how many minutes are left, which chapters failed and why, busy sites, and how fast each site is | Look |
| `check_new` | Check bookmarks for new chapters | Look |
| `review_new` | See, download, or skip extra chapters that were held back | Look; downloading always asks you; skipping needs Shelf and bookmarks |
| `check_health` | Find out what's wrong and what to do about it | Look |
| `find_other_sites` | See which other sites have a manga, and which chapters | Look |
| `get_settings` | See the settings and the list of sites | Look |
| `download` | Get certain chapters, or the missing ones | Download |
| `download_new` | Get everything new | Download |
| `verify_chapters` | Check unconfirmed chapters for missing pages, without downloading them again | Download |
| `manage_downloads` | Pause, resume, reorder, or remove | Manage downloads |
| `edit_shelf` | Add or remove manga, or bookmark them | Shelf and bookmarks |
| `convert_cbz` | Make CBZ files, or turn automatic conversion on or off | Convert to CBZ |
| `rescan_sources` | Rescan sources for many manga, balance downloads, and move them in one go | Look; moving needs Change site |
| `use_other_site` | Get chapters from another site, or move a whole manga there | Change site |
| `delete_files` | Move a manga's files to the Recycle Bin | Delete files |
| `change_settings` | Change speed, site order, folders, and other settings | Change settings |
| `manage_sites` | Turn sites on or off, add, edit, or delete them | Manage sites |
| `show_window` | Bring up the MangaGet window for you | Look |
| `check_request` | See whether you said yes | None needed |

No tool can touch the AI permissions. Only you can change those. To add a tool, see the [Developer Guide](docs/DEVELOPMENT-TW.md#讓-ai-使用mcpv31-起) (Traditional Chinese).

</details>

---

## Commands, Too

The same folder has `mangaget-cli.exe`. It can do everything an AI can, which is handy for scripts and schedules:

```
mangaget-cli shelf --show new
mangaget-cli download "星塵便利店" 50-60 --wait
mangaget-cli download-new --wait
```

If the window is open, the window does the work. If not, it happens in the background. Commands follow the same switch and permissions as AI. [How to get new chapters every day](docs/GUIDE.md#using-commands)

---

## A Good Tool in Your Own Hands, Too

A smart AI is no use with a poor tool. MangaGet could already do all of this, and it works the same without AI:

![Four steps: search by title, pick chapters, download, keep it on your shelf](docs/preview-en.png)

- **Always the latest**: Type a title, and MangaGet compares four sites and uses one with the latest chapters.
- **Missing pages fixed**: Every page is checked, and you can close the app halfway and pick up later.
- **No dead ends**: If a site goes down, continue on another without starting over, for one manga or your whole shelf.
- **New chapter alerts**: New chapters show up on the cover, and one click gets them all. If there are suspiciously many, it asks you first.
- **Shows how long it will take**: A running download says about how many minutes are left, not counting chapters you already have.
- **Tells you when it's done**: A notification pops up when all downloads have ended, and says if anything is incomplete. It works for downloads your AI started in the background, too.
- **Tells you which site is fast**: MangaGet measures while it downloads and marks each site Fast, Average, or Slow. Sorting by speed is up to you.
- **Survives a dropped connection**: Downloads wait while you're offline, then carry on from the same chapter.
- **Finds its own problems**: **Health check** in **Settings** looks over your disk, connection, sites, and schedule in seconds.
- **Ready for your tablet**: Save chapters as CBZ files too. Your images stay untouched.

<sub>The titles and covers in the pictures are made up.</sub>

### Balanced: Faster for You, Easier on the Sites

When everything is queued on one site, you wait a long time, and that site has to serve every page. Click **Balanced**, and the work is spread over three sites, with an estimate of how long it will take.

![The Rescan sources window: 1, see the latest chapter on each site; 2, click Balanced; 3, the bottom left shows how many chapters each site gets and about how many minutes that takes](docs/balanced-en.png)

For the author's 709 chapters, the estimate dropped from 69 minutes to **28**. By default, each site handles one manga at a time with a 2-second rest after each chapter. If a site says it's busy, MangaGet waits.

**How to use it**: Click **Rescan sources** on the **Shelf**, then **Balanced**, then **Use**.

<sub>Times are estimated from speeds measured on the author's computer. Yours depend on your network and how busy the sites are. DM5 uses Simplified Chinese, so a manga that moves there continues in Simplified.</sub>

---

## Where It Gets Manga

| Site | Text | Good to know |
| :--- | :---: | :--- |
| [DM5 動漫屋](https://www.dm5.com/) | Simplified | |
| [8comic 無限動漫](https://www.8comic.com/) | Traditional | Manga in the VIP section is not available |
| [Mangabz](https://mangabz.com/) | Traditional | |
| [CopyManga 拷貝漫畫](https://www.2026copy.com/) | Mixed | Slower, because the site asks for at least 10 seconds between chapters |

All four were tested with real downloads in December 2026. If a site changes its pages, downloads from it may stop working until MangaGet is updated.

---

## Questions

**Can I read manga inside the app?**<br>
Not yet. Manga is saved as ordinary images, so click **Open folder** and use any image viewer you like.

**Does it work on Linux, a Mac, or a phone?**<br>
The ready-to-run download is for Windows only (64-bit, Windows 10 or later).<br>On Linux and Mac you can run it from the source code with a few commands. [Here's how](docs/GUIDE.md#using-it-on-linux-or-mac). Linux was tested on Ubuntu 24.04. **It hasn't been tested on a Mac yet.**<br>It doesn't run on phones.

**How do I update?**<br>
When there's a new version, an **Update** button appears on the left. One click downloads it, installs it, and opens MangaGet again. Your shelf and settings stay, and if anything goes wrong your old version comes back.<br>
v28 and earlier don't have this button. Close MangaGet and copy the new files over your folder once.

**Does it collect my data?**<br>
No. There is no account, and your shelf and history stay on your computer. MangaGet normally connects only to the manga sites, and asks GitHub at most once a day whether there is a new version. You can turn that off.<br>When a download fails, or you run a health check, it opens a connection to a Microsoft, GitHub, or 1.1.1.1 server to see whether you're offline. It sends no data.<br>If you connect an AI app, whatever it looks up, such as the manga on your shelf, goes to the company behind that AI, just as if you had typed it in.

**Does using AI cost extra?**<br>
MangaGet is free. Whether the AI app costs money, and how much you can use it, depends on the one you choose.

**Downloads keep failing. What now?**<br>
The site is probably busy, or thinks you are going too fast. Take a break, then click **Get missing pages**. There is more help in the [User Guide](docs/GUIDE.md#troubleshooting).

**Is this the same app as MangaKit?**<br>
Yes. It has been called MangaGet since v25. Copy the new version over your old folder. If you use a new folder instead, it offers to copy your old data the first time you open it.

---

## Before You Use It

Please keep what you download to yourself, and follow each site's rules. If there is an official release of something you love, support it. MangaGet is a personal, independent project with no connection to these sites.

---

<details>
<summary><b>Want to change the code or add a site?</b></summary>

<br>

MangaGet is written in Python with PySide6 and needs Python 3.10 or later.

```
git clone https://github.com/ohpargsohp/MangaGet.git
cd MangaGet
pip install -r requirements.txt
python main.py
```

These commands are for Windows. For Linux and Mac, see the [User Guide](docs/GUIDE.md#using-it-on-linux-or-mac).

| To do this | Go here |
| :--- | :--- |
| Add a site (simple ones need no code) | [User Guide: Adding a Site](docs/GUIDE.md#adding-a-site) |
| See how it works inside | [Developer Guide](docs/DEVELOPMENT-TW.md) (Traditional Chinese) |
| Let an AI change it | [AGENTS.md](AGENTS.md). Many AI tools read it on their own |
| Give AI another tool (MCP) | [Developer Guide: MCP](docs/DEVELOPMENT-TW.md#讓-ai-使用mcpv31-起) (Traditional Chinese) |
| Run the tests (they use a fake site, never a real one) | `python -m tests` |
| Build the app yourself | Run `pip install pyinstaller`, then `build.bat`. The result is in `dist\MangaGet\` |

</details>

## Credits & License

**Who did what**

- **Gregory** (author): Decides what to build and what makes it good to use, and signs off on every version. Assigning manga to sites the way Kubernetes assigns work, sites that never wait for each other and each have their own settings, going easy on the sites, rescanning a whole shelf at once, and building MCP right in so AI works within the permissions you set were all his ideas. He runs the app on his own shelf and catches design problems that automated tests miss.
- **Claude** (Anthropic's AI assistant): Turns those ideas into a working app under his direction. It made the code, automated tests, packages, guides, translations, and pictures.
- **Antigravity** (Google's AI development tool): Reviews the work and suggests ideas. It read through the code and found problems in updating and CBZ conversion. It also suggested the CBZ format, the design of the windowless and command-line versions, and checking all sites for new chapters at the same time.

**References and license**

- **8comic parsing**: Written from scratch, with reference to [WLComics](https://github.com/WebberLai/WLComics), [keiyoushi/extensions-source](https://github.com/keiyoushi/extensions-source), [ComicGUISpider](https://github.com/jasoneri/ComicGUISpider), [Comic-Toolbox](https://github.com/freedy82/Comic-Toolbox), and [ComicCrawler](https://github.com/eight04/ComicCrawler)
- **DM5 parsing**: Getting a whole chapter's images at once follows [ComicCrawler](https://github.com/eight04/ComicCrawler). Reading images directly from the chapter page, and the cover location, follow [keiyoushi/extensions-source](https://github.com/keiyoushi/extensions-source)
- **Reminders on website text, and instructions an AI follows to connect itself**: Ideas from [Arroxy](https://github.com/Arroxy/Arroxy). The code is our own
- **Holding back suspicious new chapters, waiting while offline, health check**: Ideas from [MeManga](https://github.com/meellm/MeManga). The code is our own
- **CBZ book details**: Uses the `ComicInfo.xml` format, which originated with ComicRack
- **MCP**: Written from the public [Model Context Protocol](https://modelcontextprotocol.io/) specification, with no one else's package in the app. Tested with the official [Python SDK](https://github.com/modelcontextprotocol/python-sdk) as the client
- **Simplified/Traditional tables**: Based on [OpenCC](https://github.com/BYVoid/OpenCC) (Apache License 2.0)
- **License**: Released under the [MIT License](LICENSE). Bundled third-party packages, including PySide6 (Qt), keep their own licenses.
