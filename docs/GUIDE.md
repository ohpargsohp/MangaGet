# MangaKit User Guide

New here? The three steps on the [front page](../README.md) are all you need. This guide covers each feature in detail for when you want to look something up.

## Downloading Manga

1. Type a manga title and click **Search**, then double-click a cover in the results. You can also paste the address of a manga's page and click **Parse**.
2. Select chapters: `Shift` for a range, `Ctrl` to add, or drag across them.
3. Click **Download** and follow progress on the **Tasks** page. Chapters download from the first one, so you can start reading early. To get the newest first, change **Download order** in **Settings**. Move queued tasks up or down to choose what downloads first.

## Searching by Title

- **Either script works**: 鬼滅之刃 and 鬼灭之刃 find exactly the same manga. MangaKit asks each site both ways, because some sites use Simplified, some use Traditional, and some mix them.
- **See where it comes from**: The line under each title names the site and shows the number of chapters or the latest one.
- **No accidental duplicates**: Manga you already have is marked **On your shelf**. The same title on another site is marked **Same title on shelf**.
- **Weak matches stay hidden**: Some sites fill the page with vaguely similar titles. Click **N less similar** to see them.
- **If nothing turns up**: Try a shorter title. Only the first page of each site's results is used. MangaKit converts characters, not translations, so a manga with different names in Taiwan and China needs the other name.

## The Shelf

- **What is on it**: Manga you downloaded, bookmarked, or added from disk. Only you can remove them. Clearing the history does not touch the shelf.
- **Find something**: Type in the box at the top and the shelf filters right away, in either Chinese script. Press `Enter` to search online. You can also show only **New chapters** or **Incomplete** ones.
- **Open a manga**: Double-click a cover, or point at it and click **Chapters**, to reload its chapters.
- **See the progress**: The blue line at the bottom of a cover shows how much is downloaded, and the text under the title says how many chapters are left. Once everything is complete, it shows how many chapters are on your disk, even if you moved or deleted some yourself.
- **More actions**: Right-click a cover for the full menu. With the keyboard, use the arrow keys and `Enter`.
- **Hidden buttons**: On the **Tasks** page, point at a queued or finished task to open its folder or remove it. Queued tasks can also be moved up or down.

## Managing the Shelf

- **Add from disk**: Lists folders that are not on the shelf yet. Adding them does not move any files. Manga downloaded with MangaKit get their site back automatically. For others, right-click the cover and choose **Find its site**.
- **Remove from shelf**: Removes the entry and its bookmark. **The files stay.** Click **Undo** if you change your mind.
- **Delete files**: Moves the whole folder to the **Recycle Bin**, after asking. If it does not fit there, nothing is deleted.
- **Several at once**: Click **Manage**, pick covers, then choose what to do.

## Finding Sites for Many Manga at Once

MangaKit cannot tell you about new chapters for manga saved with other tools, because it does not know their site. The shelf shows how many there are. Click **Find their sites**:

1. MangaKit looks up each title, then compares the chapters with the ones on your disk.
2. You see how many chapters match. **Manga with 90% or more matching are ticked for you**, and the rest are up to you.
3. Nothing changes until you click **Use**. Your images are not touched, and **Undo** reverses all of it.

If you also bookmark them, chapters after the newest one on your disk are marked as new right away.

## Reading Summaries

- **Automatic**: Manga on your shelf get their summaries one by one in the background.
- **Where to read them**: Hover over a cover on the shelf, or look at the top of the manga page. Click it to read everything.
- **Manga whose site is unknown**: MangaKit looks up the title on each site and only accepts an exact match, in either Chinese script. The window says when a summary was found by title. If it is a different manga, click **Remove**.
- **To refresh one**: Open the summary and click **Get again**.

## Changing Sites

- **The whole manga**: Right-click a cover and choose **Follow on another site**, or click **Change site** on the manga page. MangaKit first shows how many of your chapters match, and nothing changes until you click **Switch**. Matching chapters are not downloaded again, and the bookmark moves too.
- **Only some chapters**: If a chapter never completes or looks bad, select it and click **Other site**. Your old copy is replaced only when the new one is complete, and goes to the Recycle Bin.
- **Pages from different sites are never mixed in one chapter**, because their page counts and cropping differ.

## Following New Chapters

1. Open a manga and click **Add bookmark**.
2. MangaKit checks your bookmarks when it starts, then every 6 hours while it stays open. Click **Check for updates** on the **Bookmarks** page to check right away.
3. Covers with new chapters get an **N new** label. To get them all, click **Get All New** on the **Bookmarks** page. It lists the chapters first, so you can untick any you don't want.

Bookmarks are checked one at a time with a short pause, so sites are not flooded with requests. To turn off automatic checks, go to **Settings**.

## Troubleshooting

- **If a task says chapters aren't confirmed complete**: Some pages are still missing. Click **Get missing pages** on that row to fetch only those.
- **If a finished task says pages are missing on the site**: The site itself has lost them. The task tells you which pages.
- **If images suddenly drop to 0**: The site has probably changed its pages, so the plugin needs an update. Diagnostics are written to `mangakit.log`.
- **If you want a deleted built-in site back**: Delete `sites/_installed.json` and restart the app.
- **If the shelf says "to check"**: The folders exist, but MangaKit has not confirmed that every page is there. They usually come from very old versions or other tools, and you can leave them as they are. To confirm them, open the manga, select those chapters, and click **Download**. For chapters MangaKit saved, only missing pages are fetched. Chapters from other tools are downloaded again in full, and your old copy goes to the Recycle Bin only after the new one is complete.
- **If starting MangaKit brings up a window that was already open**: Only one copy can run per folder, because two would overwrite each other's files. Copies in different folders can run together.
- **If you want to know your version**: Look at the bottom of the sidebar, or **Version** in **Settings**.
- **If you report a problem**: Attach both `mangakit.log` and `mangakit_crash.log`. Look through them first, since they contain the titles and URLs you downloaded.
- **If the app is in the wrong language**: Click **中文** or **English** at the bottom of the sidebar. Chapter and site names always stay as the site writes them, so they keep matching your folders.
- **If a task stops and says 3 chapters in a row failed**: The site may be busy or blocking downloads. Click **Get missing pages** on that row later and it continues with what is left.
- **If you want to turn a site off for a while**: On the **Settings** page, use the switch on that site's card.
- **If downloads start failing**: On the **Settings** page, lower **Images at once** and raise **Rest per chapter** for that site. Going too fast can get you blocked temporarily.

## Where Your Data Is

| Data | Where It Stays |
| :--- | :--- |
| **Settings, shelf, summaries, history, bookmarks, unfinished tasks** | JSON files next to the app |
| **Cover cache and logs** | `cache/` and `*.log` next to the app |
| **Downloaded images** | `Comic/` next to the app, or a folder you choose |

To move to another computer, copy the whole MangaKit folder. If you save manga somewhere else, bring that folder too.

## Adding a Site

1. Copy [`sites/_example.yaml`](../sites/_example.yaml) to `sites/mysite.yaml`.
2. Fill in `url_patterns`, `list_container`, `list_item`, and `image_selector`.
3. Restart the app, or click **Reload** on the **Sites** page.

If the site hides its image URLs, write `plugins/mysite.py` with a `resolve(gw, cfg, chapter_url)` function and set `image_plugin: mysite`. Add `search(gw, cfg, text)` to the same file to make the site searchable. The [Developer Guide (Traditional Chinese)](DEVELOPMENT-TW.md) covers the plugin rules.
