# MangaGet

### Searches four sites, downloads from several at once, and checks every page.

**The app comes in English, but the manga itself is in Chinese.**

- **Balanced downloads**: Work is spread over three sites, so you wait less and no single site gets hammered
- **Just ask**: Connect an AI app like Claude or Antigravity, say "get the chapters I'm missing", and it does the rest
- **Always the latest**: Type a title, and MangaGet compares four sites and uses one with the latest chapters
- **Missing pages fixed**: Every page is checked, and only missing ones are downloaded again
- **No dead ends**: If a site goes down, continue on another without starting over, for one manga or your whole shelf
- **New chapter alerts**: New chapters show up on the cover, and one click gets them all
- **Ready for your tablet**: Save chapters as CBZ files too, by hand or automatically. Your images stay untouched

**Free. No ads. No sign-up. Just unzip and go.**

### [⬇️ Download for Windows](https://github.com/ohpargsohp/MangaGet/releases/latest)

[User Guide](docs/GUIDE.md)　·　[What's New](https://github.com/ohpargsohp/MangaGet/releases)　·　[繁體中文](README-TW.md)

---

## Balanced: Faster for You, Easier on the Sites

When everything is queued on one site, you wait a long time, and that site has to serve every page. Click **Balanced**, and MangaGet spreads the work over three sites and tells you about how long it will take.

![The Rescan sources window: 1, see the latest chapter on each site; 2, click Balanced; 3, the bottom left shows how many chapters each site gets and about how many minutes that takes](docs/balanced-en.png)

- **No hammering one site**: Each site handles only part of the work. By default, that's one manga at a time with a 2-second rest after each chapter. If a site says it's busy, MangaGet waits.
- **Only sites that are up to date**: A site that has fallen behind gets nothing, so you don't lose chapters.
- **Shared by speed, not equally**: Otherwise the fast site finishes early and you still wait for the slowest.
- **Independent**: Each site has its own queue. If one is slow or goes down, the others keep going.

**A real queue**: For the author's 709 chapters, the estimate dropped from 69 minutes to **28**.

**How to use it**: Click **Rescan sources** on the **Shelf**, then **Balanced**, then **Use**.

<sub>Times are estimated from speeds measured on the author's computer. Yours depend on your network and how busy the sites are. DM5 uses Simplified Chinese, so a manga that moves there continues in Simplified.</sub>

---

## Just Ask: Let AI Run MangaGet for You

MangaGet has **MCP** built in, the common way for AI apps to use outside tools. Once connected, the AI you already chat with can use MangaGet, so you don't have to click through one manga at a time.

| You say | The AI |
| :--- | :--- |
| "Which manga on my shelf skip a chapter?" | Goes through the whole shelf and lists what's missing |
| "Find Spy × Family on the most up-to-date site" | Tries its Chinese titles on four sites and compares them |
| "Get the ones I'm missing" | Queues them, skipping what you already have |
| "Get everything new and tell me what came in" | Checks your bookmarks, queues downloads, and sums it up |

![The AI page: the main switch and Connect buttons on top, and a three-way choice for each permission below](docs/ai-en.png)

**You set the limits**: Looking, downloading, managing downloads, and editing your shelf can each be **Off**, **Ask me**, or **Allow**.

- **Ask me**: A window opens in MangaGet, and nothing happens until you allow it. AI can't change its own permissions.
- **Everything is logged**: See which AI did what and when, and **Undo** mistakes.
- **It can't delete your files**: AI has no tool for that. It's just as easy on the sites, too.
- **Off by default**: If you don't use AI, nothing changes.

**How to connect**: Open **AI** on the left and click **Connect** next to your app. Then quit that app completely and open it again. **Claude Desktop**, **Antigravity**, and the **ChatGPT desktop app** have a button. For any other app that supports MCP, click **Copy settings** and paste. [More in the guide](docs/GUIDE.md#let-ai-do-it)

<sub>Antigravity has been connected and used for real. ChatGPT follows OpenAI's documentation but has not been tested yet.</sub>

---

## What It Looks Like

![Four steps: search by title, pick chapters, download, keep it on your shelf](docs/preview-en.png)

Your manga becomes a shelf of covers. Point at one to read what it's about. Manga you saved with other tools can go on the shelf too, and your files stay where they are.

<sub>The titles and covers in the pictures are made up. The app comes in English and Traditional Chinese.</sub>

---

## How It Works

Think of a workshop with a dispatcher. Whether you click the buttons or ask an AI, everything takes the same path. Manga wait in line, and the dispatcher hands each one to a site, looking at who is up to date and who is fast. A chapter only counts as done once it passes inspection.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/architecture-en-dark.svg">
  <img src="docs/architecture-en.svg" alt="Architecture: click the buttons yourself or ask an AI app over MCP, and both take the same path. Manga wait in a queue and are assigned to DM5, 8comic, and Mangabz, which work independently without waiting for each other. Every page is checked before a manga goes on the shelf, and only missing pages are downloaded again" width="960">
</picture>

<sub>The approach is borrowed from Kubernetes scheduling and work queues. Details are in the [Developer Guide](docs/DEVELOPMENT-TW.md#架構總覽) (Traditional Chinese).</sub>

---

## Get Started in Three Steps

1. **[Download](https://github.com/ohpargsohp/MangaGet/releases/latest)** the latest `MangaGet-v…-windows-x64.zip` and unzip it anywhere you like, even on a USB stick.
2. Double-click `MangaGet.exe`. If a blue warning appears the first time, click **More info → Run anyway**.
3. Type a manga title and click **Search**. Double-click a cover, pick your chapters, and click **Download**.

> The blue warning appears because this app has no paid Windows certificate. It does not mean a virus was found. Avoid unzipping into `C:\Program Files`, because apps can't save their settings there.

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

**Does it work on a phone or a Mac?**<br>
No. It needs a 64-bit PC with Windows 10 or later.

**How do I update?**<br>
When there's a new version, an **Update** button appears on the left. One click downloads it, installs it, and opens MangaGet again. Your shelf and settings stay, and if anything goes wrong your old version comes back.<br>
v28 and earlier don't have this button. Close MangaGet and copy the new files over your folder once.

**Does it collect my data?**<br>
No. There is no account, and your shelf and history stay on your computer. MangaGet connects only to the manga sites, and asks GitHub at most once a day whether there is a new version. You can turn that off.<br>If you connect an AI app, whatever it looks up, such as the manga on your shelf, goes to the company behind that AI, just as if you had typed it in.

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

| To do this | Go here |
| :--- | :--- |
| Add a site (simple ones need no code) | [User Guide: Adding a Site](docs/GUIDE.md#adding-a-site) |
| See how it works inside | [Developer Guide](docs/DEVELOPMENT-TW.md) (Traditional Chinese) |
| Give AI another tool (MCP) | [Developer Guide: MCP](docs/DEVELOPMENT-TW.md#讓-ai-使用mcpv31-起) (Traditional Chinese) |
| Run the tests (they use a fake site, never a real one) | `python -m tests` |
| Build the app yourself | Run `pip install pyinstaller`, then `build.bat`. The result is in `dist\MangaGet\` |

</details>

## Credits & License

**Who did what**

- **Gregory** (author): Decides what to build and what makes it good to use, and signs off on every version. Assigning manga to sites the way Kubernetes assigns work, sites that never wait for each other, rescanning a whole shelf at once, and letting AI use MangaGet were all his ideas. He runs the app on his own shelf and catches design problems that automated tests miss.
- **Claude** (Anthropic's AI assistant): Turns those ideas into a working app under his direction. It made the code, automated tests, packages, guides, translations, and pictures.

**References and license**

- **8comic parsing**: Written from scratch, with reference to [WLComics](https://github.com/WebberLai/WLComics), [keiyoushi/extensions-source](https://github.com/keiyoushi/extensions-source), [ComicGUISpider](https://github.com/jasoneri/ComicGUISpider), [Comic-Toolbox](https://github.com/freedy82/Comic-Toolbox), and [ComicCrawler](https://github.com/eight04/ComicCrawler)
- **DM5 parsing**: Getting a whole chapter's images at once follows [ComicCrawler](https://github.com/eight04/ComicCrawler). Reading images directly from the chapter page, and the cover location, follow [keiyoushi/extensions-source](https://github.com/keiyoushi/extensions-source)
- **CBZ book details**: Uses the `ComicInfo.xml` format, which originated with ComicRack
- **MCP**: Written from the public [Model Context Protocol](https://modelcontextprotocol.io/) specification, without anyone else's package
- **Simplified/Traditional tables**: Based on [OpenCC](https://github.com/BYVoid/OpenCC) (Apache License 2.0)
- **License**: Released under the [MIT License](LICENSE). Bundled third-party packages, including PySide6 (Qt), keep their own licenses.
