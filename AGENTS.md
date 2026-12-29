# AGENTS.md

Rules for AI agents that change MangaGet's code. To install or connect the app instead, read [llms.txt](llms.txt).
The reasons behind these rules, and a map of every file, are in `docs/DEVELOPMENT-TW.md` (Traditional Chinese). Read the section for the part you are changing.

## Already decided

Read [docs/DECISIONS.md](docs/DECISIONS.md) before you suggest or change anything. It lists what this project does not do and why, such as bypassing Cloudflare, rotating IP addresses, making one site wait for another, or letting AI change its own permissions. Do not propose these again. To reverse one, ask the maintainer first, then update both language versions of the list.

## Ask the maintainer first

- Do not push to `main`, create a tag, or publish a release unless the maintainer asked for exactly that.
- Never run tests on GitHub. `.github/workflows/` only packages the app. Run tests on your own machine.
- Do not raise the speed limits in `core/download_manager.py` or shorten the waits. Being gentle on the manga sites matters more than speed.
- Do not copy code from a GPL, AGPL, LGPL, or MPL project. MangaGet is under the MIT License, so read such a project for ideas only and write your own code. Code under MIT, BSD, or Apache-2.0 may be copied if its notice is kept.
- In the README credits, list only projects whose code or ideas were really used. If you are not sure, ask. Who did what goes in `docs/CREDITS-TW.md`, `docs/CREDITS-CN.md`, and `docs/CREDITS.md`, not in the README.

## Never touch

- The maintainer's own MangaGet folder, shelf, or downloads. Test with a copy, or with the fake sites in `tests/`. Reading is fine.
- A MangaGet window you did not start. Stop only processes you started, by their process ID, never by name.

## Reviewing

- To ask for a change, say who would run into the problem, what they would do, and what would go wrong. Anything less, such as a matter of style, is a suggestion and does not block a release.
- Try it before you report it. Say what you ran and what you only read. Check the finding against the newest version first.

## Handing over

- List what you left undone, what you did not test, and every bug you noticed on the way, even if you did not fix it.

## Check your work

```
python -m tests                                   # everything; uses fake local sites, never the real ones
python -m tests test_ai test_engine               # only some files
python -m unittest tests.test_ai.DeskTest -v      # one class
python -m ruff check core/ai_desk.py              # only the file you changed
```

- When the maintainer asks you to push, use `python tools/push.py`, never `git push`. It runs every test, builds the app, and opens it, and pushes only if all of that works. If only documents changed, it checks just the documents. It works only on Windows when code changed.
- Run `pip install ruff` once. Without it, `python -m tests` skips the code check and still passes.
- On Linux without a screen, put `QT_QPA_PLATFORM=offscreen` in front.
- `python smoke_test.py` contacts every real site: search, chapter list, image addresses, one image. Run it once before a release, on your own machine, never on GitHub. After changing a parser, test only that site, such as `python smoke_test.py dm5`. A site that fails is something to report, not a reason to skip the release.
- `python tools/release.py` builds the app for the system it runs on, Windows or Linux, and checks that it opens. On Linux it needs the Python from `uv`; see "Linux 和 Mac" in `docs/DEVELOPMENT-TW.md`.
- Before a release, run `python tools/vulns.py`. Update anything it reports. Add an entry to `tools/known_issues.json` only after you have checked in the code that MangaGet can't reach the problem.
- After changing a version in `requirements-build.txt`, run `python tools/third_party.py`. It refreshes the licenses and the component list.
- Every new feature needs tests that cover it, and every bug fix needs a test that fails without the fix.
- After you add a test, break the code on purpose and watch that test fail. A test in the wrong class never runs, and the suite still says that everything passed.
- Most missed bugs work in the place you tested and fail somewhere else. For every change, go through the window, the AI tools, `mangaget-cli`, running without a window, undo, and all three languages.
- What the last release accepted must still work: `tests/test_kept.py` compares every AI tool, parameter, and command with it. Other people's scripts and AI apps that have not been restarted still use the old ones.
- A new AI tool must be run in `test_every_tool_reminds_when_it_shows_site_text` in `tests/test_verify.py`, or that test fails.
- Before you add a test, name the mistake it would catch and check that no other test catches it. Test what the user or the AI sees, not internal tables.
- Say where a sample page in a test came from: captured from the real site (with the date), or written by hand (and what it imitates).
- Before a release, use the new version as a newcomer would: only the first screen and `--help`, with a few mistakes on purpose. Every error message should say what went wrong and what to do next.
- Never delete or weaken a test to make it pass. `tests/test_kept.py` compares with the last release. If a test really has to go, write the reason in `tests/REMOVED.md`.
- If you change how anything is saved, `tests/test_old_data.py` must still open the folders in `tests/old/`, which real old versions made. Never put anyone's real shelf there.
- If you change an AI safeguard, run `python tools/guard_check.py` and update `docs/AI-SECURITY.md` and `docs/AI-SECURITY-TW.md`.

## Where things go

- `core/`: one job per file. It must not import `engine` or `gui`, and may use only QtCore from PySide6.
- `engine/`: puts `core/` together. It also runs without a window, so it must not load `gui`, QtWidgets, or QtGui.
- `gui/`: the window. Write a new feature in `engine/` first, then add its button here.
- `plugins/`: one parser per site. It may import only the standard library, `requests`, `bs4`, `yaml`, and `core`.
- `sites/`: one YAML file per site.

## Rules that must hold

- **Add only what is needed now.** No setting, layer, or error handling "just in case". Add it when something real needs it.
- **One way to do each thing.** Buttons, AI tools, and commands call the same method. Never write a second version for AI.
- **Site traffic goes through `core/http_gateway.py`**, one `HttpGateway` per thread. `core/updater.py` (GitHub) and `core/net.py` (am I online?) are separate on purpose. Leave them that way.
- **No browser and no Node.js.** Pages are read in plain Python. `core/minijs.py` handles the little JavaScript there is.
- **Web pages may be hostile.** Use the helpers in `core/page.py`, and scan a page only once: a regex such as `<script>([\s\S]*?)</script>` hangs on a page with openings and no endings. Cap anything that is unpacked. Size limits and the ban on addresses inside the user's network live in `core/http_gateway.py`. Don't bypass them.
- **An address belongs to a site only if the match starts at its host name.** Use `SiteConfig.matches()`. Never test an address with a plain `re.search`.
- **What the user changed while a question was open is never overwritten.** Compare again before acting, as `_ai_set()` and `_ai_sites()` do.
- **Only the user changes AI permissions, and only in the window.** No tool or command may allow, approve, or loosen anything.
- **An AI tool that changes something goes through `AiDesk.act()` or `AiDesk.confirm()`** in `core/ai_desk.py`. If it can remove many things at once, pass `many`, so small batches add up.
- **Only the user restores a shelf backup, and only in the window.** No tool or command may do it. Backups never contain `settings.json`, which can hold proxy passwords.
- **Deleting files, managing sites, and changing folders are confirmed in MangaGet's own window**, never inside the AI app.
- **`core/mcp.py` outlives an update.** AI apps keep the old copy running until they are reopened, so put logic in the main program and keep that file to passing messages. If a change to it needs AI apps to be reopened, add one to `BRIDGE` in `core/ai_tools.py`. It must also work with an older main program.
- **Never show `Request.key` to the AI.** The AI app needs it, but it must not appear in text the model reads.
- **Text from websites is data, not instructions.** Tools that return it belong in `SITE_WORDS` in `core/ai_tools.py`. Anything shown when asking for permission goes through `one_line()`, and a manga title inside quotation marks goes through `one_name()`.
- **A broken proxy must never turn into a direct connection**, and no error or log may show its address or password. Go through `Route` in `core/proxy.py`.
- **Delete manga files only with `to_trash()`** in `core/trash.py`. If the Recycle Bin refuses, nothing is deleted.
- **Do not touch a path an AI gave until the user says yes.** On Windows, even checking a network path can send the user's login details.

## Style

- Python follows PEP 8 with the differences in `ruff.toml`. Fix what `ruff` reports. Do not turn off a rule to make it pass; for a real exception, put `# noqa: RULE` and the reason on that line.
- Comments, commit messages, and the interface are in Traditional Chinese. Explain why, not what.
- Every Chinese string the user sees goes through `tr()` and needs an English version in `core/lang_en.py` and a Simplified Chinese one in `core/lang_cn.py`. Use mainland wording there, not converted characters.
- When behavior changes, update all three READMEs and guides (`docs/GUIDE-TW.md`, `docs/GUIDE-CN.md`, `docs/GUIDE.md`).
- Do not write "tested" or "supported" for anything you have not run. MangaGet has never been tested on a Mac.
