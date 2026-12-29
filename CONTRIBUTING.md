# Contributing to MangaGet

Bug reports, ideas, and pull requests are welcome, in English or Chinese (繁體中文、简体中文都可以).

MangaGet has one maintainer, so a reply may take some days.

## Report a Bug

Open an [issue](https://github.com/ohpargsohp/MangaGet/issues). Search the existing ones first, then say:

- which version you use (it's shown at the bottom left of the window) and which version of Windows or Linux
- what you did, step by step
- what you expected, and what happened instead
- the site and the address of the manga, if it's about one site

Remove anything private, such as folder names that contain your name.

**Found a security problem?** Don't open an issue. Report it privately as described in [SECURITY.md](SECURITY.md).

## Suggest an Idea

Open an issue and describe the problem you want to solve. Check [Decisions](docs/DECISIONS.md) first. It lists what MangaGet doesn't do and why, such as bypassing Cloudflare or going over the speed limits.

## Send a Change

Changes go through pull requests on GitHub.

1. For anything larger than a small fix, open an issue first, so you don't spend time on something that can't be included.
2. Fork the repository and make a branch from `main`. You need Git 2.30 or later, because this repository uses SHA-256 object IDs.
3. Set it up. You need Python 3.10 or later.

   ```
   pip install -r requirements.txt ruff
   python main.py
   ```

4. Make the change and add tests for it.
5. Run all the tests on your own computer:

   ```
   python -m tests
   ```

6. Open a pull request. Say what changed and why, how you tested it, and what you didn't test.

The maintainer reviews every pull request and decides what goes in.

## What a Change Needs

- **Tests.** A new feature needs tests that cover it. A bug fix needs a test that fails without the fix. Never delete or weaken a test to make it pass.
- **All tests pass**, including the `ruff` check that `python -m tests` runs.
- **Style.** Python code follows [PEP 8](https://peps.python.org/pep-0008/). The few differences, such as lines of up to 160 characters, are listed with their reasons in [ruff.toml](ruff.toml). `ruff` checks the style, so a change that breaks it can't go in. For a single exception, write `# noqa: RULE` and the reason on that line.
- **Three languages.** Text that people see needs Traditional Chinese, Simplified Chinese, and English. If you can't write all three, say so in the pull request.
- **Documents.** If something works differently for the user, update the READMEs and guides.
- **Your own work.** Contributions are released under the [MIT License](LICENSE). Don't copy code from projects under the GPL, AGPL, LGPL, or MPL.
- **AI is fine.** If AI wrote part of it, you still need to understand it and test it yourself.

The complete rules for the code are in [AGENTS.md](AGENTS.md). They apply to people as well as AI.

## Add a Site

Start with [Adding a Site](README.md#adding-a-site). The site's `robots.txt` must allow the pages MangaGet reads, and the site must not need a login, a payment, or a human check.
