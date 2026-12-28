# Security

## Report a problem privately

Found a way to make MangaGet do something the user did not allow? Please do not open a public issue.

Go to [Report a vulnerability](https://github.com/ohpargsohp/MangaGet/security/advisories/new) and say:

- which version you used
- what you did, step by step
- what happened

Only the maintainer sees the report. MangaGet is made by one person, so a reply may take some days.

**中文也可以**：發現漏洞請不要發公開的 Issue，到[這裡](https://github.com/ohpargsohp/MangaGet/security/advisories/new)私下告訴作者，寫下版本、怎麼做、發生什麼事就好。

## What happens next

1. **Reply**: within 14 days, usually sooner.
2. **Check**: the maintainer repeats the steps, decides how serious it is, and tells you the result either way.
3. **Fix**: serious problems come first. A fix is released within 60 days of the report, together with a test that fails without it. Only the latest version gets fixes.
4. **Tell users**: once the fix is out, the release notes and a [security advisory](https://github.com/ohpargsohp/MangaGet/security/advisories) say what was wrong and which versions had it. You are named there, unless you would rather not be.

Please keep the details private until the fix is out. If something is already being used against people, say so, and it goes first.

**處理流程**：14 天內回覆；確認後告訴你結果；60 天內發布修正，並附上測試；修好後公開說明，除非你不想具名，不然會寫上你的名字。修好以前，請先不要公開細節。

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
