# MangaGet User Guide

New here? The three steps on the [front page](../README.md) are all you need. This guide covers each feature in detail for when you want to look something up.

## Downloading Manga

1. Type a manga title and click **Search**, then double-click a cover in the results. You can also paste the address of a manga's page and click **Parse**.
2. Select chapters: `Shift` for a range, `Ctrl` to add, or drag across them.
3. Click **Download** and follow progress on the **Tasks** page. Chapters download from the first one, so you can start reading early. To get the newest first, change **Download order** in **Settings**. Move queued tasks up or down to choose what downloads first.

## Searching by Title

- **Either script works**: 鬼滅之刃 and 鬼灭之刃 find exactly the same manga. MangaGet asks each site both ways, because some sites use Simplified, some use Traditional, and some mix them.
- **See where it comes from**: The line under each title names the site and shows the number of chapters or the latest one.
- **No accidental duplicates**: Manga you already have is marked **On your shelf**. The same title on another site is marked **Same title on shelf**.
- **Weak matches stay hidden**: Some sites fill the page with vaguely similar titles. Click **N less similar** to see them.
- **If nothing turns up**: Try a shorter title. Only the first page of each site's results is used. MangaGet converts characters, not translations, so a manga with different names in Taiwan and China needs the other name. You can also ask an AI to try them for you.

## The Shelf

- **What is on it**: Manga you downloaded, bookmarked, or added from disk. Only you can remove them. Clearing the history does not touch the shelf.
- **Find something**: Type in the box at the top and the shelf filters right away, in either Chinese script. Press `Enter` to search online. You can also show only **New chapters** or **Incomplete** ones.
- **Open a manga**: Double-click a cover, or point at it and click **Chapters**, to reload its chapters.
- **See the progress**: The blue line at the bottom of a cover shows how much is downloaded, and the text under the title says how many chapters are left. Once everything is complete, it shows how many chapters are on your disk, even if you moved or deleted some yourself.
- **More actions**: Right-click a cover for the full menu. With the keyboard, use the arrow keys and `Enter`.
- **Hidden buttons**: On the **Tasks** page, point at a queued or finished task to open its folder or remove it. Queued tasks can also be moved up or down.

## Managing the Shelf

- **Add from disk**: Lists folders that are not on the shelf yet. Adding them does not move any files. Manga downloaded with MangaGet get their site back automatically. For others, right-click the cover and choose **Find its site**.
- **Take off shelf**: Removes the entry and its bookmark. **The files stay.** Click **Undo** if you change your mind.
- **Delete files**: Moves the whole folder to the **Recycle Bin**, after asking. If it does not fit there, nothing is deleted.
- **Several at once**: Click **Manage**, pick covers, then choose what to do.

### Shelf Backup: Undo a Mistake Days Later

MangaGet saves your shelf, bookmarks, and download history once a day and keeps the last 14 days. It also saves a copy before 5 or more manga are taken off at once. Go to **Shelf backup** in **Settings**:

- **Restore**: Pick a day, and your shelf, bookmarks, and download history go back to how they were then. Anything added later is taken off. Manga files and settings are not touched. The current shelf is saved first, and you can click **Undo** right after.
- **Save a copy**: Backups are in the `backups` folder inside the MangaGet folder, so they are lost if you delete that folder or the drive fails. Save a copy to another drive now and then. On a new computer, click **Restore**, then **Choose file…**, and pick that copy. If your manga folders are in a different place there, the manga show as not downloaded.

Only you can restore a backup. AI can't. Settings are left out because they may hold proxy passwords. Clearing your download history also clears it from the backups.

## Check Pages: Confirm Chapters Marked "To Check"

"To check" means the files are there, but MangaGet never confirmed that every page is. They usually come from very old versions or other tools.

1. Click **Manage**, pick some manga (or **All**), then click **Check pages**. For just one, right-click its cover.
2. In the background, MangaGet asks the site how many pages each chapter has and compares that with your disk. **Nothing is downloaded again.** It takes a second or two per chapter, so a big shelf takes a while. You can stop at any time and keep downloading meanwhile.
3. When it's done, you see the result:

| Result | What to do |
| :--- | :--- |
| Same number of pages, none missing | Marked complete for you |
| Fewer pages than the site | Click **Show problems** and pick what to fix. Chapters MangaGet saved get only the missing pages. Chapters from another site are downloaded again in full, and the old copy is replaced only when the new one is complete |
| Every page is the same picture, or more than half of 4 or more pages are | The images were never really downloaded, so the chapter is not complete even if the page count is right. Click **Show problems** and pick what to download again. The old one goes to the Recycle Bin once the new one is complete. The same check runs while downloading |
| No page missing, but more than the site has | Probably another edition. If that's fine with you, click **Accept extra pages** |
| The site doesn't have the chapter | Nothing to compare with, so it stays as it is |

## Rescan Sources: Switch Many Manga at Once

Click **Rescan sources** on the **Shelf** or **Bookmarks** page. MangaGet looks for each manga on every site and shows a table, with one column per site and the latest chapter it has.

![A table with one column per site and the latest chapter each one has](rescan-en.webp)

- **How it suggests**: First by who has the latest chapters (one chapter behind doesn't count), then by your site order. It only suggests a site when at least 90% of the chapters on your disk match.
- **How to choose**: Click a cell to use that site. To change many at once, use **Select for all**. For example, **DM5** selects DM5 wherever it can be used. Manga that don't match, or are further behind there than on the current site, are left alone.
- **Balanced**: Shares unfinished downloads among the sites that are up to date. It goes by speed rather than an equal split, so a slow site doesn't hold everything up. Finished manga stay where they are unless their site has fallen behind. Sites you picked yourself don't change, and CopyManga doesn't take part.
- **See how long it takes**: The bottom left shows how many chapters each site has to go and about how many minutes that takes, with and without the changes. It is an estimate based on recent downloads on your computer.
- **Nothing changes until you click Use**: Your images are not touched, and **Undo** reverses all of it.
- **Queued downloads move too**: The remaining chapters come from the new site. Chapters the new site doesn't have stay on the old one.
- **Your choices are remembered**: A site you picked yourself won't be suggested away next time.
- **Results are kept for a day**: Click **Ask all sites again** to refresh them. CopyManga and Manhuagui need 10 seconds per page, so only manga that no other site has are looked up there, unless you tick the box.

MangaGet cannot tell you about new chapters for manga saved with other tools, because it does not know their site. The shelf shows how many there are. **Find their sites** opens the same table for them.

## Site Order

On the **Sites** page, the numbers in front of the sites are the order. Click a site and use the arrows on the right to move it. When several sites have the same manga, the search shows one cover, such as "DM5 (3 sites)". Opening it picks a site for you, and the manga page says why. To choose one yourself, right-click the cover. Manga already on your shelf keep their site.

### Which Site Is Faster

Each site shows how fast it has been. You can also see it on the **Sites** page and in the **Rescan sources** table:

| It says | Meaning |
|------|------|
| **Fast** | 0.1 seconds per picture or less, on average |
| **Average** | 0.1 to 0.25 seconds |
| **Slow** | More than 0.25 seconds |
| **Asks for 10 s between pages** | The site wants you to go slowly, so it isn't rated |
| **Rated after 10 chapters** | Not enough downloads yet to tell |

- **No extra requests**: MangaGet measures while it downloads, over about the last 100 chapters.
- **A fair comparison**: Manga have very different numbers of pages per chapter, so everything is worked out for a 20-page chapter.
- **Only true for your computer**: It depends on your network and on how many pictures download at once.
- **To sort by it**: Click **Sort by speed** under **Sites** > **All sites**. Suggestions then follow the new order, and you can **Undo** it right away. MangaGet never changes your order by itself, because every manga would then pile onto the fastest site.

## Manga at Once

Each site has its own queue and **never waits for another**. If one is slow, busy, or stopped, the others keep going.

Both of these are on the **Sites** page:

- **For each site**: Click the site and look under **Speed**. The default is one. More is faster, but puts more load on the site.
- **All sites together**: Under **All sites**. The default is **No limit**. Set one only if your network or computer can't keep up. Sites then share the places, so one may have to wait for another to finish.
- **Same speed for the others**: Click **Apply to other sites**. Sites that must be read slowly are left alone. **Reset** brings back the defaults.

## Using a Proxy

If Windows already has a proxy set (software such as Clash usually does this), MangaGet follows it and **there is nothing to set up**. To choose your own, open the **Sites** page and switch to **Proxy** at the top:

1. Click **Add proxy** and fill in a name, the type (HTTP or SOCKS5), the address, and the port. You can also paste something like `socks5://127.0.0.1:7890` into **Address**, and it is split up for you. For SOCKS5, the user name and password can each have up to 127 letters and digits.
2. Switch back to **Sites**. Under **All sites**, find **Proxy** and select **Use proxies from the list, in order**. All sites now go through a proxy.
3. To use something else for one site, or no proxy at all, click that site and choose under its own **Proxy**. Sites without a choice of their own follow **All sites**.

The route for checking and downloading new versions is at the bottom, under **MangaGet updates**.

- **One site, one route**: Pages, images, covers, and searches all take the same one.
- **A new proxy doesn't get around waiting**: When a site asks us to wait, MangaGet waits, whichever route it takes.
- **Passwords**: On Windows they are encrypted before they're saved, and must be entered again on another PC. The log, the health check, and AI never see a proxy's address or password, and AI can't change proxies.
- **PAC files**: Not supported yet. Enter the proxy's address instead.

### Importing Many at Once

Click **Import…** and paste the text, or choose a text file. One per line, in any of these forms:

```
http://user:password@1.2.3.4:8080 # Tokyo
socks5://1.2.3.4:1080
1.2.3.4:8080
1.2.3.4:8080:user:password
```

- **Look first**: As soon as you paste, it shows how many will be added, which are already there, and which lines it can't read.
- **It only adds**: What you have stays as it is. The list holds up to 50.
- **Clash config files**: These work too. The port Clash opens on this computer is added. MangaGet can't use nodes such as vmess or trojan, so they are skipped.
- **Be careful with free public proxies**: You don't know who runs them, they may be able to see what passes through, and they often stop working soon.

### The Order: Main First, Then Backups

After you select **Use proxies from the list, in order**, the order appears below. Move proxies with the arrows. There is one order for all sites, and each site can have its own.

- **When the next one takes over**: The proxy fails 3 checks in a row and a later one works. That takes from a few seconds to about half a minute, and the chapter being downloaded carries on by itself.
- **When it doesn't**: Not when a site says it's busy or blocks us, because then the site wants us to wait. Not when your whole connection is down either.
- **When it switches back**: At least 10 minutes later, once the broken one has passed 3 checks in a row, so an unsteady proxy doesn't cause constant switching. To do it right away, click **Switch back now** on the **Proxy** tab.
- **When all are down**: MangaGet waits and never connects directly by itself. Otherwise the site would see your address without you knowing. Whichever comes back first is used.
- **You're told**: In the window while you're looking at it, otherwise with a notification. To stop those, turn off **Tell me when it's done** in **Settings**.

### Speed Test: Every Proxy, Every Manga Site

On the **Proxy** tab, click **Start test**. You get a table with one row per proxy and one column per manga site. Each cell shows how many seconds it takes to connect, with the fastest in green.

![The Proxy tab: the list, the test table, and the daily test switch](proxy-en.webp)

- **Why every site**: Some proxies work everywhere except for one manga site.
- **Order by result**: One click puts the fastest first for each site, and the ones that can't reach it last. You can **Undo** it right away. Sites set to use no proxy are left alone.
- **Direct** is only there to compare. It is never added to an order.
- **It only connects**: It reads no pages or pictures, and pauses briefly between proxies for any one site. It only runs when you click, unless you turn on the daily test below.
- **This is response time, not download speed**: A proxy that answers fast isn't always the fastest for pictures.

### Daily Test and Automatic Order

This is off by default. On the **Proxy** tab, turn on **Test once a day and adjust each site's order**:

- **One test a day**: It runs while MangaGet is open, a site uses the list, and nothing is downloading. A new proxy gets a first test soon after you add it.
- **Steadiness first, then speed**: It looks at the last 5 tests, so one bad moment changes nothing. A proxy moves up for speed only if it is at least 30% faster over 3 tests or more. One that can't reach a site moves down after two. Expect no changes for the first two or three days.
- **At most one change a day for each site**: Never while that site is downloading, and never on a day when you changed the order yourself.
- **Not a way around a site's limits**: A site that was busy or blocked us is neither tested nor changed for a day.
- **Your own address stays out of it**: The daily test uses proxies only, and skips the **Direct** row.
- **Your order is kept**: Turn this off, and every site goes back to the order you set.

Recent changes are listed below the switch and in the log.

## Reading Summaries

- **Automatic**: Manga on your shelf get their summaries one by one in the background.
- **Where to read them**: Hover over a cover on the shelf, or look at the top of the manga page. Click it to read everything.
- **Manga whose site is unknown**: MangaGet looks up the title on each site and only accepts an exact match, in either Chinese script. The window says when a summary was found by title. If it is a different manga, click **Remove**.
- **To refresh one**: Open the summary and click **Get again**.

## Changing Sites

- **The whole manga**: Right-click a cover and choose **Follow on another site**, or click **Change site** on the manga page. MangaGet first shows how many of your chapters match, and nothing changes until you click **Switch**. Matching chapters are not downloaded again, and the bookmark moves too.
- **Only some chapters**: If a chapter never completes or looks bad, select it and click **Other site**. Your old copy is replaced only when the new one is complete, and goes to the Recycle Bin.
- **Pages from different sites are never mixed in one chapter**, because their page counts and cropping differ.

## Following New Chapters

1. Open a manga and click **Add bookmark**.
2. MangaGet checks your bookmarks when it starts, then every 6 hours while it stays open. Click **Check for updates** on the **Bookmarks** page to check right away.
3. Covers with new chapters get an **N new** label. To get them all, click **Get All New** on the **Bookmarks** page. It lists the chapters first, so you can untick any you don't want.

All sites are checked at the same time, and none waits for another. By default each site checks **3 manga at once, 1 second apart**. The author's 54 bookmarks take about 15 seconds.

To go faster or gentler, open the **Sites** page, click the site, and look under **Speed**:

- **Manga at once**: 1 to 5.
- **Gap (seconds)**: 1 to 60.

[Rescan sources](#rescan-sources-switch-many-manga-at-once) uses the same two numbers. If a site says it's busy or stops answering, that site drops to one manga at a time, and after 3 failures in a row it is left alone until the next check. Other sites carry on. CopyManga asks for 10 seconds between pages, so it always goes one at a time.

To turn off automatic checks, go to **Settings**.

### When Too Many Chapters Appear at Once

When a site is rebuilt, it often renames and moves every chapter, so it looks as if more than a hundred new ones came out. Downloading them would fetch the whole manga again. MangaGet holds chapters back in these cases:

- **Old numbers again**: Several chapters repeat numbers you already have, under new names and addresses.
- **A big jump**: Chapter 148 comes right after chapter 120.
- **Too many at once**: More than 10 appear within a few days of the last check. The longer since the last check, the more are allowed, 3 per day.

A notice appears at the top of the **Bookmarks** page. Click **Review**, then **They're new, download** or **Not new, skip**. If you aren't sure, cancel and open the manga to see its chapters. Skipping can be undone.

**Get All New**, AI, and scheduled downloads never touch held chapters. Normal new chapters still download. If the site goes back to its old list, the notice disappears by itself.

## A Notification When It's Done

When all downloads have ended, a notification appears at the bottom right of your screen, with how many manga and chapters you got, or which manga are incomplete. Click it to open MangaGet.

- **Only once**: It waits until everything has ended, rather than telling you about each manga.
- **Not while you're looking**: It stays quiet when you're using the MangaGet window, and when you stopped the downloads yourself.
- **Also without a window**: You're told about downloads that AI, commands, or a schedule started in the background, too.
- **To turn it off**: Use **Tell me when it's done** in **Settings**. This also turns off the messages about backup proxies. **Try it** next to it shows a sample.
- **If you don't see it**: Check whether **Focus Assist** (**Do not disturb** on Windows 11) is on, or notifications are turned off in Windows.

## CBZ Files for Your Tablet

CBZ is the format most comic readers open, one file per chapter. MangaGet saves an **extra copy**. Your images are never changed or recompressed, but the copy does take up space.

![The CBZ page: the folder and the automatic switch at the top, and each manga's progress and status below](cbz-en.webp)

1. Open **CBZ** on the left and choose a **CBZ folder**. It's separate from your downloads and can be on another drive.
2. Tick the manga you want and click **Convert**. The list shows your bookmarks, or your whole shelf if you switch.
3. To pick single chapters, or to skip some for good, click **Chapters** on that row.

**Automatic**: Turn on the main switch at the top and the one on the manga's row, and each chapter is converted as soon as it's complete. Bookmarked manga start with theirs on. To change many at once, tick them and click **Auto on** or **Auto off** at the bottom.

| Status | Meaning |
|--------|---------|
| Converted | Done |
| Changed | The images were completed or replaced after converting, so it needs another go |
| File missing | It was converted, but the CBZ was moved or deleted. It isn't made again by itself. Tick it under **Chapters** if you want it back |
| Skipped | You chose to leave it out |
| Pages missing | There's a gap in the pages. Complete the chapter first |

"Never checked" means the chapter came from an old version or another tool. You can convert it, but MangaGet can't tell if the last pages are missing. Automatic converting leaves these out.

If the CBZ drive isn't connected, converting waits and continues when it's back. It never saves somewhere else instead. If MangaGet closes halfway through converting or moving, even in a crash or power cut, it continues next time.

If you stop a move yourself, the rest stay where they were. To go on, click **Change** and choose the same folder again.

## Let AI Do It

Once connected, you can ask an AI app like Claude or Antigravity in your own words, and it will use MangaGet for you.

![The AI page: the main switch, Connect buttons, and a three-way choice for each permission](ai-en.webp)

### Connecting

1. Open **AI** on the left and click **Connect** next to your app. Its settings are backed up first, and only the MangaGet entry is added.
2. **Quit that app completely, then open it again.** For Claude Desktop, also quit it from the icon at the bottom right of the taskbar.
3. Start a new chat and ask, "What's on my MangaGet shelf?"

| App | Notes |
| :--- | :--- |
| Claude Desktop, Antigravity | One click |
| ChatGPT | Desktop app only. The website can't reach programs on your computer |
| AI that runs commands, such as Claude Code, Codex, GitHub Copilot CLI, Qwen Code, or OpenClaw | Click **Copy instructions** and paste them to it. It adds MangaGet to its own settings, then tells you whether to restart it. You turn on the switch at the top yourself |
| Any other app that supports MCP, such as DeepSeek Harness, Cherry Studio, or VS Code | Click **Copy settings** and choose the app. See [Connecting Other AI Apps](#connecting-other-ai-apps) |

MangaGet doesn't have to be open:

- **With no window open**: MangaGet works in the background when the AI needs it, without popping up, and ends by itself after 10 minutes with nothing to do. Downloads keep going after you close the AI app.
- **To see how it's going**: Open MangaGet, or ask the AI to open it for you. Running downloads carry on in the window, and finished chapters aren't downloaded again. Things the AI did before that can't be undone with **Undo**, though.
- **You're told when it's done**: An AI app can't speak up while you're away, so MangaGet shows a notification at the bottom right of your screen. If less than two minutes are left, the AI stays until it's done and tells you how it went. If it takes longer, the AI tells you about when to expect it.
- **When you close the window**: Downloads stop. Nothing continues behind your back. Open it again, or ask the AI to resume, and it picks up where it left off.

### Connecting Other AI Apps

Click **Copy settings** and choose your app. You get its own format and are told where to paste it.

| Choose | For | Good to know |
| :--- | :--- | :--- |
| **General** | Cherry Studio, Cursor, Windsurf, Trae, Qoder, CodeBuddy, Kimi Code, Qwen Code, Gemini CLI | In Cherry Studio, import from JSON in its MCP settings, then confirm that you trust the server |
| **Codex** | Codex. The ChatGPT desktop app reads the same file | If the file already has `[mcp_servers.mangaget]`, delete that part first. A duplicate stops the file from loading |
| **DeepSeek Harness** | DeepSeek's own desktop app and web interface | It uses a form, so you copy three boxes one at a time. Connectors is experimental, so turn it on first |
| **VS Code** | Copilot in VS Code | In newer versions, you can also paste **General** into `~/.copilot/mcp-config.json`, which Copilot CLI shares |
| **OpenCode** | OpenCode 1 and 2 | If your file already uses the version 2 format, with `servers` under `mcp`, put the `mangaget` part inside `servers` |
| **Hermes** | Hermes Agent | After pasting, run `/reload mcp` in a chat |

For AI that runs commands (Claude Code, Codex, GitHub Copilot CLI, Qwen Code, OpenClaw), **Copy instructions** is quicker. To use models such as DeepSeek or Qwen, enter an API key in an app like Cherry Studio. An AI that runs only on a website or phone can't reach programs on your computer.

All of these follow each app's documentation and source code and haven't been tried in every app. The three below aren't in the list. Use your own path:

**Zed**: Add this to `settings.json`, or add a local server on its MCP settings page.

```json
{
  "context_servers": {
    "mangaget": { "command": "D:\\MangaGet\\MangaGet.exe", "args": ["--mcp"] }
  }
}
```

**Goose**: The file is `%APPDATA%\Block\goose\config\config.yaml` on Windows and `~/.config/goose/config.yaml` elsewhere.

```yaml
extensions:
  mangaget:
    type: stdio
    name: mangaget
    enabled: true
    cmd: 'D:\MangaGet\MangaGet.exe'
    args: ["--mcp"]
    timeout: 300
```

**Continue**: The file is `.continue/config.yaml` in your user folder.

```yaml
mcpServers:
  - name: mangaget
    command: 'D:\MangaGet\MangaGet.exe'
    args: ["--mcp"]
```

### What It Can Do

**Start from an author, a genre, or a plot**: MangaGet can only search by title, but the AI knows what's out there. Try this:

> What manga has this author made? Check my shelf first and mark the ones I have. After I pick, download them with MangaGet.

The AI lists titles for you to pick from, searches for each one, then downloads them together. The list comes from what the AI knows or finds online and can be wrong, so check it before you pick. When it checks your shelf, the titles on it are sent to that AI.

- **Look**: Search, see your shelf, find skipped chapters, check bookmarks for new chapters, and see downloads, including which chapters failed and why. If something seems wrong, ask it for a health check.
- **Download**: Get the chapters you name, the ones you're missing, or everything new, and check unconfirmed chapters. You can name up to 10 manga at a time. If MangaGet has to ask, it asks once and lists the chapters for each one. If one can't be found, it still gets the rest. It never downloads what you already have, and it goes by the files on your disk right now. If you deleted some, just ask for those chapters again.
- **Manage downloads**: Pause, resume, reorder, and remove.
- **Shelf and bookmarks**: Add, remove, and follow.
- **Convert to CBZ**: Start, stop, and turn automatic conversion on or off. Choose the CBZ folder first.
- **Change site**: Get missing chapters from another site, or move a whole manga there. You can also have it rescan the whole shelf, or balance unfinished downloads, then make all the suggested moves at once. Sites you picked yourself don't change. It says which site, and whether the text would turn into Simplified Chinese.
- **Delete files**: Moves a whole manga to the Recycle Bin. If it can't go there, it isn't deleted. It can't delete single chapters: the AI will tell you so, and you can delete those in the folder yourself. Nothing is deleted while it's downloading.
- **Change settings**: Download order, speed, site order, folders, theme, and more. Speeds never go above the app's limits.
- **Manage sites**: Turn sites on or off, add, edit, or delete them. It can't write plugins, only use ones that are installed.

### Permissions

**Change site**, **Delete files**, **Change settings**, and **Manage sites** start as **Ask me**. The rest start as **Allow**.

| Choice | What happens |
| :--- | :--- |
| **Off** | The AI can't do it, and it will tell you so |
| **Ask me** | Nothing happens until you allow it. AI apps that support it ask you on the spot. For the others, a window opens in MangaGet. After 10 minutes with no answer, it counts as no. If no window is open, the question is kept for a day until you open one |
| **Allow** | It doesn't ask, but it is logged |

- **When an AI app asks you**: Tick **Allow this once** and submit. Submitting without the tick counts as no. After two minutes with no answer, a window opens in MangaGet too. You can answer in either place, and the first answer counts.
- **Deleting files, managing sites, and changing folders** are always asked in MangaGet's own window, never through the AI app. Changing folders asks even when Change settings is set to Allow. System folders and MangaGet's own program folders can't be chosen.
- **To keep every question in MangaGet**: Turn off **Ask me inside the AI app**.
- **When Look is set to Ask me**, each AI app asks once, until you close MangaGet.
- **Chapters that were held back always ask before downloading**, even when Download is set to Allow.
- **Too much still asks**: Limits count **everything in the past hour**, so many small requests add up. Once you allow a request, the count starts over.
  - Chapters: The limit is 200. You can change it or turn it off.
  - Deleting files, or taking manga off the shelf or bookmarks: Above 5 manga it always asks, even with no chapter limit.
  - Rescanning sources: Scanning the whole shelf a second time within an hour asks first, to go easy on the sites. (On a small shelf, it asks above 30 manga in total.)
- **Allow everyday things**: Sets Look, Download, Manage downloads, Shelf and bookmarks, and Convert to CBZ to Allow. Change site, Delete files, Change settings, and Manage sites stay as they are. Turn those on one by one if you want them.
- **No means no**: Once you turn something down, the AI can't ask for the same thing again for 10 minutes. If you change your mind, click **Allow asking** next to it in the log at the bottom of the page.
- **It asks if permissions were changed from outside**: A program or AI that can edit files could change MangaGet's settings file directly. If permissions became looser, MangaGet asks whether it was you the next time it opens, and keeps to the stricter ones until you answer. This is a reminder, not a lock: if the record is changed too, MangaGet can't tell.
- **Only you can change this page.** It only covers MangaGet, though. If an AI can already control your computer, for example by running commands, it can still touch your files another way, and MangaGet can't stop that.

### Using Commands

`mangaget-cli.exe` in the MangaGet folder works in a terminal, in scripts, and on a schedule. First turn on the switch at the top of the **AI** page. AI and commands share it.

```
mangaget-cli shelf --show new                     See what has new chapters
mangaget-cli download "星塵便利店" 50-60 --wait     Download, and wait for the result
mangaget-cli download-new --wait                  Check bookmarks and get everything new
mangaget-cli rescan start --plan balanced --wait  Rescan the shelf and see how to balance downloads
mangaget-cli review list                          See extra chapters that were held back
mangaget-cli doctor                               Health check: see what is wrong
mangaget-cli --help                               All commands
```

- **Titles** must match the one on your shelf, in either Chinese script.
- **For programs**: Add `--json`.
- **Exit codes**: 0 done, 1 failed, 2 wrong command, 3 waiting for you, 4 some chapters failed or the health check found something.
- **The reminder for AI**: `about_site_text` says that titles and chapter names were written by websites and aren't instructions. You won't see it in a terminal, only when another program reads the output or you use `--json`.
- **Permissions are the same as for AI.** Anything that asks first still needs your click in the MangaGet window. There is no command for allowing things, because an AI that can run commands could use it, too.

**Get new chapters every day**: Paste this line into a terminal, with the path to your own MangaGet folder. Every day at 2 AM it checks your bookmarks and gets what's new.

```
schtasks /Create /SC DAILY /ST 02:00 /TN "MangaGet new chapters" /TR "\"D:\MangaGet\mangaget-cli.exe\" download-new --wait"
```

The computer has to be on and you have to be signed in (locked is fine). A small black window stays open until it's done. To stop it, run `schtasks /Delete /TN "MangaGet new chapters"`.

### What AI Has Done

![The log at the bottom of the AI page: when, which AI, the result, who allowed it, and which manga](ai-log-en.webp)

The log is at the bottom of the same page: when, which AI, what it did, and to which manga. It also says who allowed it, or that it was set to Allow, and why something failed. **Undo** appears where it's possible, until you close MangaGet.

It keeps the last 300 things the AI did, and separately the last 100 things it looked at, so a lot of looking never pushes out what was done. **Clear** empties the list, but not the hourly count under [Permissions](#permissions).

The same details go to `mangaget.log`, along with requests that were turned away and programs that tried to connect with a wrong token. **Clear** doesn't touch that file. The number after each entry, such as `#a3f9-12`, is the same in both, so you can match them.

## Troubleshooting

**Start with a health check**: Open **Settings** and click **Check now**. In a few seconds it looks at your data files, disk space, connection, whether each site can be reached, incomplete downloads, CBZ, AI, and scheduled tasks. Problems come first, each with what to do. It changes nothing and reads no pages from the sites. To ask someone for help, click **Copy results** and paste it. The copy leaves out manga titles, proxy names, and file locations, and adds which system you use.

- **Windows won't let you open it**: See [When Windows Blocks MangaGet](#when-windows-blocks-mangaget).
- **The AI can't find MangaGet**: Check that the switch at the top of the **AI** page is on, then quit the AI app completely and open it again.
- **Whether to reopen your AI app after updating MangaGet**: MangaGet tells you when the update is done. Your AI app keeps working either way, but it may not see new features until you reopen it. If you updated from v68 or earlier, reopen it once.
- **It stopped working after you moved the MangaGet folder**: On the **AI** page, click **Use this one** next to that app. If you used **Copy instructions**, copy and paste them again.
- **The AI says it's waiting for you**: Open MangaGet, or look for the window in it. If another window is open there, close it first.
- **Its settings couldn't be changed**: The file has an unusual format, so MangaGet left it alone. Click **Copy settings** and paste them yourself.
- **To go back to the old settings**: Click **Remove**. There is also a backup with a name ending in `.bak-mangaget`.

- **If v73 or earlier shows no update**: Version numbers have had three parts since 1.0.0, and older versions can't read them, so you need to replace the files yourself this once. Close MangaGet and every AI app connected to it, [download the new version](https://github.com/ohpargsohp/MangaGet/releases/latest), unzip it, copy everything inside into your existing MangaGet folder, and choose to replace. Your shelf, settings, and manga stay, and one-click updates work again from then on.
- **If you can't tell whether a site is broken or it's just you**: Turn on **Check the sites every week** in **Settings** (since v1.3.0, off by default). Once a week, while nothing is downloading, it looks at a few pages and one image on each enabled site, and notifies you when one stops working. It sends only a few requests per site, and skips sites you added yourself.
- **If the one-click update doesn't work**: Your old version comes back by itself and works as before. Antivirus software is the usual cause. Try again later, or get the new version from the download page, close MangaGet, and copy the files over.
- **If the power went out during an update and MangaGet won't open**: Open MangaGet again and it finishes the update first. If that doesn't work, double-click `點我完成更新 (Finish update).cmd` in the same folder, or on Linux run `./finish-update.sh`.
- **If a task says chapters aren't confirmed complete**: Some pages are still missing. Click **Get missing pages** on that row to fetch only those.
- **If a finished task says pages are missing on the site**: The site itself has lost them. The task tells you which pages.
- **If a chapter is marked "number may be a typo"**: Sites sometimes mistype a number, such as "第12319話" right after chapter 329. These are not selected for you and don't count as new. To try one, click it and download. If the site has no pages for it, it is skipped instead of staying stuck in your downloads.
- **If a manga on Manhuagui shows no chapters, or DM5 asks for your age first**: The site restricts it until you confirm that you are 18 or older. If you are, open **Sites**, click that site, and turn on **Confirm age automatically**. It won't ask again. Each of the two sites has its own switch. Both start off, and AI can't turn them on for you.
- **If images suddenly drop to 0**: The site has probably changed its pages, so the plugin needs an update. Diagnostics are written to `mangaget.log`.
- **If you want a deleted built-in site back**: Delete `sites/_installed.json` and restart the app.
- **If you edited a site or plugin file**: Upgrading keeps your version and only replaces files you never changed. To go back to the built-in one, delete that file and the `_installed.json` next to it, then restart.
- **If the shelf says "to check"**: The files are there, but MangaGet has not confirmed that every page is. You can leave them as they are, or use [Check pages](#check-pages-confirm-chapters-marked-to-check).
- **If you can't find MangaKit**: It has been called MangaGet since v25 and is the same app. Pin it to the taskbar and make your shortcuts again.
- **If starting MangaGet brings up a window that was already open**: Only one copy can run per folder, because two would overwrite each other's files. Copies in different folders can run together.
- **If you want to know your version**: Look at the bottom of the sidebar, or **Version** in **Settings**.
- **To see how last night went**: For each manga, `mangaget.log` gets one line when it ends (任務結束), such as "7 chapters downloaded, 283 already there, 94 s in total, 5.1 s per chapter on average, 3 retries, site paused for 30 s". Things that didn't happen are left out.
- **If you report a problem**: Attach both `mangaget.log` and `mangaget_crash.log`. Look through them first, since they contain the titles and URLs you downloaded.
- **If the app is in the wrong language**: Click **繁體** (Traditional Chinese), **简体** (Simplified Chinese), or **English** at the bottom of the sidebar. The first time, MangaGet follows your Windows language. Chapter and site names always stay as the site writes them, so they keep matching your folders.
- **If a task says it's offline**: It's your connection, not the site. Leave it alone and it carries on from the same chapter when you're back online.
- **If a task says the proxy isn't responding**: Check that the proxy software is running. The task goes on by itself once it's back. If you can't wait, choose another proxy or no proxy on the **Sites** page.
- **If a task stops and says 3 chapters in a row failed**: The site may be busy or blocking downloads. Click **Get missing pages** on that row later and it continues with what is left.
- **If you want to turn a site off for a while**: On the **Sites** page, click the site and use the switch at the top right.
- **If downloads start failing**: On the **Sites** page, lower **Images at once** and raise **Rest per chapter** for that site. Going too fast can get you blocked temporarily.

## When Windows Blocks MangaGet

First make sure the file came from [this project's release page](https://github.com/ohpargsohp/MangaGet/releases). Then find what you see:

| What you see | What to do |
| :--- | :--- |
| A blue window saying "Windows protected your PC" | Click **More info → Run anyway**. It may come back with each new version, because to Windows that is another file it has never seen |
| Smart App Control blocked it, with no Run anyway button | This Windows 11 feature blocks new apps without a digital signature, and it can't make an exception for one app. See below |
| Your antivirus reports it or deletes the file | **Don't turn off your antivirus for MangaGet.** [Check your download](#check-your-download) first. If it matches, this is most likely a false alarm. Tell us on [Issues](https://github.com/ohpargsohp/MangaGet/issues) which antivirus it was and what it said. If it was Microsoft Defender, you can also [report it to Microsoft](https://www.microsoft.com/en-us/wdsi/filesubmission). If it doesn't match, delete the file and download it again |

**Smart App Control** is in **Windows Security → App & browser control**. MangaGet can only open when it's off, but turning it off **removes a layer of protection from the whole computer**, not just for MangaGet. Microsoft says an up-to-date Windows 11 lets you turn it back on later. If yours says that takes a Windows reset, don't turn it off yet. Keeping it on and skipping MangaGet is a perfectly good choice.

### Check Your Download

A SHA-256 is like a file's fingerprint. Change anything in the file and it comes out completely different.

1. On the [release page](https://github.com/ohpargsohp/MangaGet/releases), open **Assets** for your version. It's the text starting with `sha256:` next to the zip.
2. Open a terminal in the folder with the zip, and paste this line with your version in the file name:

```
certutil -hashfile MangaGet-v38-windows-x64.zip SHA256
```

If the two match, you have the same file that is on GitHub, unchanged. **One-click updates** do this for you, and MangaGet won't update if they don't match.

**To confirm that the file was built from the public code** (v72 and later): GitHub signs every release and records which commit it came from. Install the [GitHub CLI](https://cli.github.com/), sign in, and run:

```
gh attestation verify MangaGet-v1.3.0-windows-x64.zip -R ohpargsohp/MangaGet
```

Look for `Verification succeeded`. This proves only where the file came from, not that the app has no flaws.

## Using It on Linux or Mac

There are two ways to run it on Linux. **On Mac, only the source version works, and it has never been tested**. If something goes wrong, please tell us in [Issues](https://github.com/ohpargsohp/MangaGet/issues).

| | Packaged version (since v1.2.0) | From source |
| :--- | :--- | :--- |
| What you need first | Nothing. Python is included | Python 3.10 or later, and Git |
| Best for | Just using it | Changing the code, or older systems |
| Systems | 64-bit (x86_64): Ubuntu 22.04, Debian 12, RHEL 9, or later | Any that can install PySide6 |

The packaged version was tested on Ubuntu 24.04, and with the system libraries of Ubuntu 22.04. For the others, only the requirements of its files were checked.

### Packaged version

1. Get `MangaGet-v…-linux-x64.tar.gz` from the [download page](https://github.com/ohpargsohp/MangaGet/releases/latest), and put it where you want to keep MangaGet.
2. Open a terminal in that folder, then unpack and open it:

```
tar xzf MangaGet-v1.3.0-linux-x64.tar.gz
cd MangaGet
./MangaGet
```

If Chinese text shows as boxes, your system has no Chinese font. On Ubuntu or Debian, run `sudo apt install fonts-noto-cjk`.

To connect an AI app, click **Connect** on the **AI** page, as on Windows. For commands, use `./mangaget-cli` in the same folder, such as `./mangaget-cli shelf --show new`.

**To add it to your applications menu**: Open **Settings** and click **Add** next to **Applications menu**. After that, open MangaGet from its icon, without a terminal (since v1.3.0).

**To update**: Since v1.3.0, click **Update** on the left, as on Windows. Your shelf and settings stay. **Moving up from v1.2.0 takes one manual update**: close MangaGet, put the new file **next to** the `MangaGet` folder, and run this with the name of your file:

```
rm -rf MangaGet/_internal
tar xzf MangaGet-v1.3.0-linux-x64.tar.gz
```

The first line removes only the app's own files. Your shelf, settings, and `Comic/` stay.

**To check the file**: Run `sha256sum MangaGet-v1.3.0-linux-x64.tar.gz` and compare the result with the `sha256:` line on the download page.

### From source

**1. Get ready**

You need Python 3.10 or later and Git 2.30 or later. On Ubuntu or Debian, also install these:

```
sudo apt install git python3-venv libxcb-cursor0 fonts-noto-cjk
```

**2. Download and install** (only once)

```
git clone https://github.com/ohpargsohp/MangaGet.git
cd MangaGet
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

**3. Open it**

```
.venv/bin/python main.py
```

For commands, use `.venv/bin/python cli.py` instead of `mangaget-cli`, such as `.venv/bin/python cli.py shelf --show new`.

**To update**: Close MangaGet, run `git pull` in this folder, then run `.venv/bin/pip install -r requirements.txt` again. Your shelf and settings stay.

### What's different from Windows

- **No one-click update from source**. Follow the steps above.
- **Your data is in the MangaGet folder too**: the shelf, settings, and the default download location `Comic/`. **Move your manga out before you delete the folder.**
- **If you move the folder**, connect your AI apps again. From source, also delete `.venv` and install again.
- **Proxy passwords are not encrypted**. They are stored as they are in the settings file. Since v1.3.0, only your own account can read that file.
- **The proxy in your desktop's settings isn't read**, only the `https_proxy` environment variable. With software such as Clash, add its address on the **Sites** page.
- **The packaged version draws through X11**. Wayland desktops convert it automatically, but text may look slightly blurry at scales such as 125%.
- **If the window doesn't open**, start it from a terminal and read the message.
- **If the AI says it can't open the window**, open MangaGet yourself. An AI app can't always find your desktop. Everything else still works through the AI.

## Where Your Data Is

| Data | Where It Stays |
| :--- | :--- |
| **Settings, shelf, summaries, history, bookmarks, unfinished tasks** | JSON files next to the app |
| **Shelf backups** | `backups/` next to the app |
| **Cover cache and logs** | `cache/` and `*.log` next to the app |
| **CBZ files** | The folder you choose on the CBZ page. What's converted is kept in `cbz.json` next to the app |
| **What AI has done** | `ai_log.json` next to the app. Permissions are kept with the other settings, with a copy in `ai_allow.json` to notice changes from outside |
| **Downloaded images** | `Comic/` next to the app, or a folder you choose |

To move to another computer, copy the whole MangaGet folder. If you save manga somewhere else, bring that folder too.

## Adding a Site

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="add-site-en-dark.svg">
  <img src="add-site-en.svg" alt="Adding a site: check the site's rules, then read the page source. If image addresses are in the page, a settings file, sites/mysite.yaml, is enough. If they are hidden, add a plugin, plugins/mysite.py. Try it and fix what is wrong. Then use it yourself, or add tests, translations, and documents to include it in MangaGet. The app reads a site in three steps, address, chapters, and images, and hands the rest to the shared download engine">
</picture>

**1. Check whether the site allows it**<br>
Open `https://site/robots.txt` and see whether the manga, chapter, or search pages are under `Disallow`. Don't add sites that need a login, a payment, or a human check either. If there is a `Crawl-delay`, note the number of seconds for `page_interval`.

**2. Read the page source**<br>
Press Ctrl+U on a manga page and a chapter page, and search for a chapter name and for image file extensions. MangaGet sees only what is there. What F12 shows may have been added later by the page's own scripts.

**3. Write the settings file**<br>
Copy [`sites/_example.yaml`](../sites/_example.yaml) to `sites/mysite.yaml`. The file name becomes the site's key.

```yaml
name: My site
enabled: true
url_patterns:
  - 'example\.com/comic/'
base_url: 'https://example.com'
title_selector: 'h1.comic-title'
list_container: '#chapter-list'
list_item: 'a.chapter'
image_selector: 'div.reader img'
page_interval: 10
```

| Field | What to enter |
|-------|---------------|
| `url_patterns` | Which addresses belong to this site, as regular expressions. Start with the domain, such as `example\.com/comic/`. A prefix like `www.` can be left out |
| `list_container` | The part of the page with the chapter list, so recommended manga aren't picked up |
| `list_item` | The link to each chapter |
| `image_selector` | The manga images on a chapter page |
| `page_interval` | The shortest time between pages, in seconds, if the site sets one. Otherwise delete this line |

**If the image addresses aren't in the source, write a plugin**<br>
Create `plugins/mysite.py` and add `image_plugin: mysite` to the settings file. Only `resolve` is required:

```python
import re

from core.parser_engine import ImageList


def resolve(gw, cfg, chapter_url):
    page = gw.get(chapter_url, overrides=cfg.http, referer=chapter_url, description=cfg.name)
    images = re.findall(r'"(https?://[^"]+\.(?:jpg|png|webp))"', page.text)
    total = re.search(r"pageCount\D+(\d+)", page.text)
    return ImageList(images, expected=int(total[1]) if total else None)
```

`expected` is the page count shown by the site. With it, MangaGet can tell when pages are missing. The patterns above are only an example. Change them to match the site.

| Function | What it does | Without it |
|----------|--------------|------------|
| `resolve(gw, cfg, chapter_url)` | Returns the image addresses of a chapter | Required |
| `list_chapters(gw, cfg, url)` | Returns the chapter list | The settings file is used |
| `search(gw, cfg, text)` | Searches by name | You can only paste addresses for this site |
| `about(gw, cfg, url)` | Summary and cover | Common page layouts are tried |
| `comic_of(gw, cfg, chapter_url)` | Finds the manga from a chapter address, used when adding a folder to the shelf | You match the address yourself |

**4. Try it**<br>
On the **Sites** page, press **Reload**. Paste a manga URL, check the chapters and their order, then download one chapter and look at the images. When running from source, `python smoke_test.py <URL>` is a quicker first check. It finds the chapters and image addresses, then downloads one image.

**5. Use it**<br>
For your own use, that's all. Updating MangaGet leaves both files alone. A new site goes last, and you can move it on the **Sites** page.

An AI can write the settings file for you with `manage_sites`. It is saved only after you allow it. AI can't add plugins. The rules for plugins, and what else is needed to include a site in MangaGet, are in the [developer guide](DEVELOPMENT-TW.md#新增一個站台) (Traditional Chinese).
