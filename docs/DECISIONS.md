# Decisions

**English** | [繁體中文](DECISIONS-TW.md)

Things that have been thought through and settled. Read this before you change the code or suggest something, so the same idea doesn't come back with every new AI.
Each entry gives only the decision and the reason. Details are in [DEVELOPMENT-TW.md](DEVELOPMENT-TW.md) (Traditional Chinese). To reverse one, ask the maintainer first. Then update both language versions and keep the numbers.

## Manga sites

1. **Don't bypass Cloudflare, human checks, or similar protection.** If a site keeps programs out, it doesn't want to be read by one. Sites that need such a check aren't added.
2. **Don't rotate IP addresses.** That is a way around a site's limits. Proxies are for people who can't reach a site, and switching to another one doesn't shorten any wait.
3. **Don't raise the speed limits or remove the rest between chapters.** Being gentle on sites is why this project works the way it does, and it matters more than speed. If someone needs it faster, look for requests that can be saved first.
4. **Don't add sites whose `robots.txt` disallows the manga, chapter, or search pages.** Dogemanga, Zaimanhua, and others were checked and left out for this reason. DEVELOPMENT-TW.md has the list.
5. **Don't download chapters that need a membership or payment.**

## Downloads

6. **Each site has its own queue and never waits for another.** v26 slowed the fast sites so that all would finish together. Everything got slower, and v27 took it out. Don't add anything that makes one site wait for another.
7. **When a proxy fails, stop and wait. Never switch to a direct connection.** People use a proxy because they don't want to connect directly. Switching without telling them gives their address to the site.
8. **No browser and no Node.js.** Unzip it and it runs, with nothing else to install. `core/minijs.py` handles the JavaScript on pages, and says so when it can't.

## AI

9. **Only the user changes AI permissions, and only in the window.** No tool or command can allow or loosen anything. That includes `mangaget-cli`, because an AI that runs commands can call it too.
10. **Deleting files, managing sites, and changing the download folder are always confirmed in MangaGet's own window.** An AI app saying "the user agreed" isn't enough.
11. **Automatic age confirmation is off by default, and AI can't turn it on.** It is the user's own statement, so the user has to make it.
12. **Don't edit other AI apps' settings files**, except for the three with one-click setup. For the rest, the user copies the settings, or the AI connects itself from the instructions. One-click setup changes only the `mangaget` entry, makes a backup first, and checks the file afterward.
13. **One tool does one job. Don't merge them into a few general ones.** MangaGet doesn't do that many things, and a name that says what a tool is for is easier for AI to use correctly.
14. **AI apps have to be restarted after an update, for now.** Avoiding that takes a separate small program that is never updated and holds the connection. MangaGet runs from an unzipped folder with no installer, so this would be complicated and add another way for an update to fail.

## Releases and documents

15. **GitHub only packages the app. It never runs tests.** Tests run on the maintainer's own computer before anything is pushed.
16. **Don't write "tested" or "supported" for anything that hasn't been tried.** If it was only built from documentation, say so.
17. **Credit only projects whose code or ideas were really used**, not ones that merely share a public format.
18. **Don't bring in a large architecture.** One Python project, one app that runs from a folder, and no server of its own make problems easy to find. Learn ideas from other projects, not their scale.

## Code

19. **Plugins stay synchronous. Don't convert them to `async/await`.** `async` pays off with hundreds or thousands of open connections. To be gentle, MangaGet downloads at most 16 images at a time from a site and rests between chapters, so threads are enough and `async` wouldn't be faster. A synchronous plugin reads from top to bottom and is easier to fix when a site changes. With `async`, one plugin that blocks by mistake holds up every other download in the same loop. `requests` is synchronous too, so switching would mean rewriting proxies, retries, and rate limits. To look up many pages at once, use `gw.map()` in the core. Plugins must not start their own threads.
20. **SOCKS5 stays on PySocks. Don't switch to `python-socks`.** PySocks hasn't been updated since 2019, but it has no known vulnerabilities, and it is the only library that the SOCKS5 support in `requests` and `urllib3` works with. Replacing it would mean maintaining that connection code here. We tried the switch in December 2026: `python-socks` 3.2.2 fails on passwords with non-English characters and has no separate error for a wrong password, so MangaGet couldn't tell a proxy problem from a wrong password or a site problem. PySocks has a flaw of its own: it can't connect when the user name or password is over 127 bytes. MangaGet stops that early and says it is too long. Switch only if one of these happens: a vulnerability that MangaGet can reach, a new Python version that PySocks doesn't run on, `urllib3` dropping support for it, or someone really needing a longer sign-in. Then write our own first (outgoing SOCKS5 only, about 120 lines including the connection code). Don't move to another package, and there is no need to replace `requests`.

## Versions

21. **Version numbers have three parts, starting with 1.0.0.** Before that they were a single number. The last one was v73, and 1.0.0 comes after it. Wherever the docs say something like "since v40", that is before 1.0.0. Fixes and package updates raise the last part (1.0.1), new features or sites raise the middle (1.1.0), and changes that break existing settings or AI connections raise the first (2.0.0). `core/version.py` treats an old number as 0.73.0, so it is always older than 1.0.0. v73 and earlier can't read three-part tags: they show no notice and can't update with one click, so they need one manual download. There were hardly any outside users at the time, so no bridge version was released. Dates aren't used as version numbers because several versions can come out on the same day.
