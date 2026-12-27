# Security

## Report a problem privately

Found a way to make MangaGet do something the user did not allow? Please do not open a public issue.

Go to [Report a vulnerability](https://github.com/ohpargsohp/MangaGet/security/advisories/new) and say:

- which version you used
- what you did, step by step
- what happened

Only the maintainer sees the report. MangaGet is made by one person, so a reply may take some days. Fixes go into the next release, and only the latest version gets them.

**中文也可以**：發現漏洞請不要發公開的 Issue，到[這裡](https://github.com/ohpargsohp/MangaGet/security/advisories/new)私下告訴作者，寫下版本、怎麼做、發生什麼事就好。

## How AI is kept in check

[AI Security](docs/AI-SECURITY.md) ([繁體中文](docs/AI-SECURITY-TW.md)) lists each safeguard with the test that proves it, what MangaGet can't stop, and how to check both yourself.

## What counts

- An AI app or a website gets past the permissions on the **AI** page
- Text from a website makes MangaGet do something
- Files are deleted without going to the Recycle Bin, or outside the manga folders
- Another computer, web page, or user account can reach MangaGet
- An update installs something that did not come from this project's releases

## Already known

- An AI or program that can already edit files or run commands on the computer can change MangaGet's files too. MangaGet notices some of this and asks the user, but it cannot stop it. See [Permissions](docs/GUIDE.md#permissions).
- When an AI app asks the user on MangaGet's behalf, MangaGet has to trust the answer it gets back. That is why the riskiest actions are only asked in MangaGet's own window.
- Windows shows a warning because the app has no paid signature. See [When Windows Blocks MangaGet](docs/GUIDE.md#when-windows-blocks-mangaget).
