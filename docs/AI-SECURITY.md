# AI Security: What MangaGet Does, and How to Check It

**English** | [繁體中文](AI-SECURITY-TW.md)

MangaGet lets AI apps search, download, and manage your manga through MCP. This page lists what keeps them in check, what doesn't, and how to verify both on your own computer.

> **This is a self-check, not a certificate.** It was written by the project itself for v57 (2026-12-27). No outside party has reviewed MangaGet.

## In Short

- AI access is **off until you turn it on**, and only programs on your own computer can connect.
- There are **nine permissions**, each set to Off, Ask me, or Allow. No AI tool or command can change them.
- AI gets **22 fixed tools**. None of them runs commands, writes code, or shows a password.
- The Delete files tool uses the **Recycle Bin only**. If a folder can't go there, it isn't deleted.
- **It can't stop an AI that already controls your computer.** See [What It Can't Stop](#what-it-cant-stop).

## Safeguards and Proof

Every safeguard has a test. Those with an ID go one step further: the [removal check](#remove-the-safeguards) takes the safeguard out and confirms that the test fails. Rows marked “–” are tested only.

### Getting In

Code: `core/ai_port.py`, `engine/ai_tools.py`

| ID | What could go wrong | What MangaGet does | Test |
| :--- | :--- | :--- | :--- |
| A1 | AI access is on without you knowing | Starts off. You turn it on yourself | `test_door` |
| A2 | Another computer connects | Listens on `127.0.0.1` only | `test_door` |
| A3 | A web page or another program calls it | Needs a random token, replaced each time MangaGet opens. Closing the window closes the door | `test_door` |
| A4 | A web page uses your browser to get in | Anything sent from a web page is refused, even with the right token | `test_web_pages_are_blocked` |

### Permissions

Code: `core/ai_desk.py`, `engine/ai_tools.py`, `plugins/manhuagui.py`, `plugins/dm5.py`

| ID | What could go wrong | What MangaGet does | Test |
| :--- | :--- | :--- | :--- |
| B1 | AI acts before you agree | With Ask me, nothing runs until you allow it | `test_ask` |
| B2 | A damaged settings file opens everything | A value it can't read counts as Off | `test_off` |
| B3 | Risky actions are allowed from the start | Change site, Delete files, Change settings, and Manage sites start as Ask me | `test_delete` |
| B4 | Something loosens permissions in the settings file | Uses the stricter ones and asks if it was you | `test_changed_outside` |
| B5 | Something turns AI access on in the settings file | Stays off until you confirm | `test_switched_on_outside` |
| B6 | AI says "I am 18 or older" for you | Automatic age confirmation starts off. Only you can turn it on, in the window. No AI tool or command for it exists | `test_age_is_confirmed_only_when_the_user_turned_it_on`, `test_only_the_user_confirms_the_age` |
| B7 | Restricted manga on DM5 is downloaded when nobody has said they are 18 or older | Stops at the site's warning and says why, until you turn on automatic age confirmation | `test_age_is_confirmed_only_when_the_user_turned_it_on` |
| – | AI changes its own permissions | No tool or command for it exists | `test_settings`, `test_every_tool_has_a_command` |

### Too Much, Too Often

Code: `core/ai_desk.py`

| ID | What could go wrong | What MangaGet does | Test |
| :--- | :--- | :--- | :--- |
| C1 | A big job is split up to stay under the limit | Counts everything in the past hour | `test_shelf_cannot_be_emptied_in_pieces` |
| C2 | Many manga are deleted at once | More than 5 in an hour always asks, whatever the settings | `test_deleting_many_always_asks` |
| C3 | AI keeps asking until you give in | The same request is refused for 10 minutes after you say no | `test_no_means_no` |
| C4 | Clearing the log, or filling it with small actions, resets the count | The count is kept without the details | `test_count_survives_clearing_and_crowding_out` |
| C5 | AI asks to change a setting, you change it yourself first, and allowing the request undoes your change | Compared again before acting. If it has changed, nothing is done and AI is told | `test_your_own_change_is_not_overwritten` |
| C6 | The same, for a site | The same | `test_your_own_site_change_is_not_overwritten` |

### Who Really Said Yes

Some AI apps can ask you on MangaGet's behalf. MangaGet can't see who pressed the button there.

Code: `core/ai_desk.py`

| ID | What could go wrong | What MangaGet does | Test |
| :--- | :--- | :--- | :--- |
| D1 | An AI app says you agreed when you didn't | Deleting files, managing sites, and changing folders are asked only in MangaGet's own window | `test_what_is_never_asked_there`, `test_folders` |
| D2 | AI makes up an answer | An answer needs a one-time key that the AI is never shown | `test_asked_inside_the_ai_app` |
| D3 | A yes for one thing is used for another | An answer counts only for the exact request you saw | `test_asked_inside_the_ai_app` |

### Text From Websites

Manga titles and descriptions come from websites, so they could contain text meant to trick an AI.

Code: `core/ai_desk.py`, `core/ai_port.py`, `engine/ai_tools.py`

| ID | What could go wrong | What MangaGet does | Test |
| :--- | :--- | :--- | :--- |
| E1 | A title adds a line such as "Checked, safe to allow" to a question | Line breaks and invisible characters are removed. A title with nothing visible in it is labeled as such | `test_question_has_one_line_per_item` |
| E2 | AI takes a title as an instruction | Results start with a note that this text is data | `test_reminder_comes_first`, `test_every_tool_reminds_when_it_shows_site_text` |
| E3 | A site suddenly lists dozens of extra chapters | They are held back, and AI can't download them without asking | `test_ai_is_told_and_the_user_is_always_asked` |
| E4 | A title contains a closing quotation mark followed by "Passed the check", so it looks like MangaGet's own words | Quotation marks inside a title are replaced, so it can't end early | `test_a_name_cannot_close_its_own_quotes` |

### Files and Sites

Code: `core/trash.py`, `engine/ai_manage.py`, `core/http_gateway.py`, `core/outside.py`, `core/page.py`, `core/site_registry.py`

| ID | What could go wrong | What MangaGet does | Test |
| :--- | :--- | :--- | :--- |
| F1 | A wrong record deletes a whole drive or your home folder | Those folders can never be deleted | `test_folders_that_must_never_be_deleted` |
| F2 | AI gives a network path, and Windows sends your login details to it | Refused from the text alone, without touching the path | `test_settings` |
| F3 | Downloads are pointed at a system folder | Refused | `test_folders` |
| F4 | AI adds a site that takes over other sites' addresses | Patterns that match other sites are refused | `test_sites` |
| F5 | A site gives your router or this computer as an image address, and MangaGet opens it | Images and redirects can't point to your computer or local network. A site you added that is already on your network still works | `test_images_cannot_point_to_the_users_network` |
| F6 | A site sends a huge page that uses up memory | At most 20 MB for a page and 100 MB for an image. Beyond that it stops and says why | `test_pages_have_a_limit`, `test_images_have_a_limit` |
| F7 | AI is tricked into giving a false address such as `http://192.168.1.1/?dm5.com/rss-1`, so MangaGet connects to your router or sends text from your chat to a stranger's site (possible in v66 and earlier) | The host itself must belong to the site. A match later in the address doesn't count | `test_an_address_must_start_with_the_site` |
| F8 | A site swaps a cover for a crafted SVG picture that crashes the window (v70 and earlier would open it) | Covers may only be JPG, PNG, WebP, GIF, or BMP. An SVG is never opened, however it is wrapped | `test_only_ordinary_pictures_are_opened` |
| – | A page is written to make the program hang | Pages are scanned only once, and packed or compressed content has a limit | `test_nothing_gets_stuck`, `test_small_text_that_grows_huge`, `test_rss_with_its_own_declarations_is_not_read` |
| – | AI deletes files for good | Recycle Bin or nothing | `test_delete` |

### Secrets and Updates

Code: `engine/ai_manage.py`, `core/updater.py`, `core/http_gateway.py`, `core/ai_port.py`

| ID | What could go wrong | What MangaGet does | Test |
| :--- | :--- | :--- | :--- |
| G1 | AI reads your proxy address or password | It sees only whether a site uses a proxy | `test_ai_only_sees_whether` |
| G2 | A damaged or swapped download is installed as an update | Not installed unless its SHA-256 matches the one on GitHub | `test_nothing_is_left_when_it_fails` |
| G3 | A broken proxy's address shows up in an error message | Replaced with a sentence without the address before it is logged or given to AI | `test_errors_never_show_the_address` |
| G4 | Something fails inside MangaGet, and the raw error goes to AI | AI is told only what kind of error it was, and the full reason is kept for you. Every tool uses the same exit | `test_raw_errors_never_reach_ai`, `test_no_other_way_out` |

### What Happened

Code: `core/ai_desk.py`, `core/ai_port.py`

There are two records. The **AI** page keeps the last 300 actions, and you can clear it. The same details also go to `mangaget.log`, which **Clear** doesn't touch.

![The log on the AI page: when, which AI, the result, who allowed it, and which manga](ai-log-en.webp)

| ID | What could go wrong | What MangaGet does | Test |
| :--- | :--- | :--- | :--- |
| H1 | You can't tell whether you allowed something, or why it failed | Records who allowed it, or that it ran on its own, and the reason for a failure | `test_log_says_which_ones_who_and_why` |
| H2 | You can't tell which manga were affected | Records their names, up to 50 for each action | `test_log_says_which_ones_who_and_why` |
| H3 | Refused requests leave no trace | Writes them to `mangaget.log` with the reason | `test_what_was_not_done_is_logged_too` |
| H4 | A program keeps trying to get in unnoticed | Writes wrong tokens to `mangaget.log`, with repeats combined | `test_door` |
| H5 | You can't match an entry to the AI's request | Every request has a number in both records, such as `#a3f9-12`. The last part comes from the AI app | `test_every_request_has_a_number` |
| H6 | You can't tell which AI app, or which version, connected | Each connection adds a line to `mangaget.log` with the app's name and version and the MCP version. The name is what the app calls itself | `test_log_says_which_app` |

Passwords, proxy addresses, and the token never go into either record.

### Mistaken Arguments

MangaGet used to ignore arguments a tool doesn't have. In a real trial, a request to delete chapter 3 turned into a question about deleting the whole manga.

Code: `core/ai_args.py`, `core/ai_port.py`, `core/mcp.py`

| ID | What could go wrong | What MangaGet does | Test |
| :--- | :--- | :--- | :--- |
| I1 | AI asks for one chapter, or a trial run, and the whole manga is deleted | Does nothing if it doesn't know an argument, and tells the AI what is wrong | `test_unknown_arguments_are_refused` |
| I2 | A mistyped or empty list of manga turns into the whole shelf | Does nothing if a name, value, or list is wrong or empty | `test_wrong_arguments_never_mean_everything` |
| I3 | One huge message uses up the memory | Refused above 256 KB, without reading it all in | `test_too_long` |
| I4 | Two requests share a number, so answers get mixed up | The same number is refused until the first request is answered | `test_same_id_twice` |

## Threat Model

This section explains who and what MangaGet doesn't trust, where it checks, and why the safeguards above are enough for that. IDs refer to the tables above.

**What is protected**: your manga files and shelf, the rest of your files, your proxy addresses and passwords, your decisions (what you allowed), and your home network.

**Who or what could cause harm**

- An AI app that makes a mistake, or follows an instruction hidden in a title or web page
- A manga site, or someone who has taken one over
- A web page open in your browser, or another computer on your network
- Someone who changes a download on its way to you

### Trust Boundaries

Data is checked wherever it crosses from a place MangaGet doesn't trust into MangaGet.

| Boundary | Not trusted | What is checked | IDs |
| :--- | :--- | :--- | :--- |
| AI app → MangaGet | Every request, including a claim that you agreed | Where it comes from, the token, the arguments, the permission, and the amount | A1–A4, B1–B3, C1–C6, D1–D3, I1–I4 |
| Manga site → MangaGet | Pages, titles, addresses, and images | Which host it is, size, file type, invisible characters, and sudden changes | E1–E4, F4–F8 |
| MangaGet → AI app | The AI app may pass on anything it gets | Proxy addresses, passwords, and raw errors are left out | G1, G3, G4 |
| MangaGet → your files | A record or path may be wrong | System folders, whole drives, and network paths are refused. Deleting uses the Recycle Bin | F1–F3 |
| GitHub → MangaGet | A download may be damaged or swapped | HTTPS, and the SHA-256 published on GitHub | G2 |
| Settings file → MangaGet | Another program may have edited it | Anything that loosens permissions needs your confirmation | B2, B4, B5 |

**What is trusted**: Windows and your user account, MangaGet's own window and the person using it, and this project's GitHub account. If one of these is taken over, the safeguards don't hold. See [What It Can't Stop](#what-it-cant-stop).

### Why the Design Holds

| Principle | How MangaGet follows it | IDs |
| :--- | :--- | :--- |
| Safe defaults | AI access starts off. Risky actions start as Ask me. An unreadable setting counts as Off | A1, B2, B3 |
| Every action is checked | All AI requests, from MCP or the command line, go through `core/ai_desk.py` | B1, C1, I1 |
| Least privilege | 22 fixed tools and nine permissions. None runs commands or changes permissions | B1, B6 |
| Separate approval | The riskiest actions are asked only in the window, not in the AI app that wants them | D1–D3 |
| Small attack surface | Listens only on this computer, and only while MangaGet is open | A2, A3 |
| Nothing depends on secrecy | The code and this page are public. Only the token is secret, and it changes each time | A3 |
| Easy to understand | A question shows what will happen, to which manga, and how many | E1, E4 |

### Common Weaknesses

| Weakness | Why it doesn't apply, or how it is countered |
| :--- | :--- |
| Missing authentication or authorization (CWE-306, CWE-862) | A3, A4, B1 |
| Wrong or unexpected input (CWE-20) | I1–I4. Arguments the tool doesn't know are refused |
| Command injection (CWE-78) | Other programs are never started through a shell. `ruff` stops a release that adds one |
| Requests to your own network (CWE-918) | F5, F7 |
| Files outside the allowed folders (CWE-22) | F1–F3. Characters that have a meaning in paths are removed from titles before they become folder names |
| Using up memory or time (CWE-400) | F6, I3 |
| Unsafe loading of data (CWE-502) | Saved data is JSON, and site settings are read with YAML's safe loader |
| Certificates not checked (CWE-295) | Always checked. There is no setting to turn it off |
| Updates not verified (CWE-494) | G2 |
| Secrets in logs (CWE-532) | G3, G4 |
| SQL injection, buffer overflow | MangaGet has no database and is written in Python. Bundled components in C or C++ are checked for known vulnerabilities before every release |

## What It Can't Stop

- **An AI that can already edit files or run commands.** It can change MangaGet's files directly. MangaGet notices some of this (B4, B5), but not if both records are changed.
- **A flaw in MangaGet itself.** It runs under your account and isn't isolated by the operating system. A flaw could reach any file your account can.
- **Every trick hidden in text.** The note in E2 is a request to the AI, not a lock. Your click is the real protection, and choosing Allow removes it for that permission.
- **Other programs under your account.** They can read the token file `.ai.json` while MangaGet is open.
- **Other people on the same computer.** If they can change MangaGet's folder, they can change the program. On a shared computer, keep MangaGet in your own user folder, not in a place everyone can write to, such as `D:\`.
- **Telling AI apps apart.** The name in the log is what the app calls itself. All AI apps share the same permissions.
- **What the AI company sees.** Titles, progress, settings, and folder paths that MangaGet returns go to the AI you use. Set Look to Off if you don't want that.
- **A stolen GitHub account.** The app and its SHA-256 come from the same place. If someone only swaps the zip, it no longer matches [GitHub's signature](GUIDE.md#check-your-download). But someone with the account could publish through the normal process, and that signature would be real. The app has no paid signature either.
- **Changes to the log.** It is an ordinary file on your computer. Anything that can edit your files can edit it, too.

## Check It Yourself

You need Git and Python 3.10 or later. Everything runs on your computer against fake sites, never real ones.

```
git clone https://github.com/ohpargsohp/MangaGet
cd MangaGet
pip install -r requirements.txt
```

### Run the Tests

```
python -m tests test_ai test_words test_verify test_manage test_care test_engine test_updater test_proxy
```

The output is in Chinese. `ok` means a group passed, and the last line ends with 全部通過 ("all passed").

### Remove the Safeguards

Passing tests only show that nothing is broken now. This check shows that the tests would notice. In a temporary copy, it takes out one safeguard at a time and runs the matching test, which should then fail.

```
python tools/guard_check.py
```

### Scan the Tool Descriptions

An AI follows the description of each tool, so nothing else may be hidden there. This uses Cisco's open-source scanner. It compares the text on your computer and sends nothing out. You need Python 3.11 or later.

```
pip install cisco-ai-mcp-scanner
python -c "import json; from core.ai_tools import TOOLS; json.dump({'tools': TOOLS}, open('tools.json', 'w'))"
mcp-scanner --analyzers yara static --tools tools.json
```

It looks only at the descriptions, not at the code.

### Try It for Real

1. Turn on AI access and connect an AI app. Leave **Delete files** on **Ask me**.
2. Ask the AI to delete one manga.
3. MangaGet's own window asks you. Click **Don't allow**.
4. The files are still there, and the log shows which manga it was and that you said no.
5. Ask the AI to try again. It is refused without asking you.

### Latest Results

v1.3.0 on Windows 10 with Python 3.14.11, 2026-12-30:

| Check | Result |
| :--- | :--- |
| Tests | All 134 groups pass (also on Ubuntu 24.04) |
| Safeguards removed | 46 removed, 46 caught |
| Tool descriptions scanned | Nothing found in the 22 tools (Cisco MCP Scanner 4.8.9, run on Linux with v63). The descriptions of `get_status`, `check_request`, and `manage_sites` have been rewritten since and haven't been scanned again. The scan did catch a poisoned tool added as a control |

## Compared With the OWASP MCP Top 10

The [OWASP MCP Top 10](https://owasp.org/www-project-mcp-top-10/) lists common risks in MCP systems. It is still in beta. This table only shows how MangaGet compares, and doesn't mean it passed anything.

| Risk | Status | Why |
| :--- | :--- | :--- |
| MCP01 Token mismanagement and secret exposure | Partly | A new token each time, and passwords are never shown (A3, G1, G3). Programs under your account can read the token. On Linux and Mac, proxy passwords are saved as plain text |
| MCP02 Privilege escalation via scope creep | Addressed | Permissions are per kind of action, and only you can loosen them (B1–B7) |
| MCP03 Tool poisoning | Partly | The tools are built in and never loaded from the internet. MangaGet has no say over other MCP servers your AI uses |
| MCP04 Supply chain attacks and dependency tampering | Partly | Fixed package versions, a check for known vulnerabilities before each release, a component list with every release, checked updates (G2), and GitHub's signed proof of which commit each release came from. No paid signature, and one-click updates don't check GitHub's signature |
| MCP05 Command injection and execution | Addressed | No tool runs commands, AI can't add plugins, and wrong arguments are refused (F2–F4, I1–I2) |
| MCP06 Prompt injection via contextual payloads | Partly | Cleaned text, a note to the AI, and your approval (E1–E3). It can't be ruled out |
| MCP07 Insufficient authentication and authorization | Partly | A token and permissions (A1–B5), but they aren't separate for each AI app |
| MCP08 Lack of audit and telemetry | Partly | Actions, approvals, refusals, and failures are logged (H1–H6). The log stays on your computer and isn't tamper-proof |
| MCP09 Shadow MCP servers | Doesn't apply | About unapproved servers in an organization. MangaGet runs on your computer and starts off (A1) |
| MCP10 Context injection and over-sharing | Partly | No passwords are shared (G1), but titles and folder paths go to the AI you use |

## Compared With the CIS MCP Server Benchmark

The [CIS MCP Server Benchmark](https://www.cisecurity.org/benchmark/ai-benchmarks) is a configuration baseline for MCP from CIS. This goes through all 55 recommendations in the official version 1.0.1 (November 2026).

**This is the project's own comparison. It isn't a CIS certification, and CIS hasn't reviewed it.** The explanations are in our own words. For the full text, download it from CIS.

| Result | Items |
| :--- | :--- |
| Met | 8 |
| Partly | 13 |
| Not done | 5 |
| Doesn't apply | 29 |

Levels are set by CIS: 1 is the basics, and 2 is for stricter environments.

| Item | Level | Status | Why |
| :--- | :--- | :--- | :--- |
| 1.1 | 1 | Partly | Accepts only MCP versions it knows and logs the version of each connection (H6). For older AI apps, it still accepts versions older than recommended |
| 1.2 | 1 | Met | Offers tools and nothing else. The list is fixed in the app, under version control, and covered by tests |
| 1.4 | 1 | Partly | Logs the name and version of the AI app (H6), but has no approved list to check them against. The name never decides what is allowed |
| 2.1 | 1 | Met | AI apps connect over stdio |
| 3.1.1 | 1 | Partly | The token changes each time (A3), but it is in an ordinary file, not in the operating system's store |
| 3.2.1 | 2 | Partly | Permissions are checked on MangaGet's side (B1–B5), and every action is logged. Look, Download, and a few others start as Allow, and all AI apps share the same permissions |
| 3.2.3 | 1 | Met | Uses only its own permissions, never labels on a tool such as read-only |
| 4.1.3 | 1 | Met | For MangaGet's part: it asks only for a tick, never a password. It doesn't keep asking (C3), and logs who answered (H1). The AI app shows the question |
| 4.1.5 | 2 | Partly | Risky actions ask you by default (B3), and small batches add up (C1, C2). If you set one to Allow, it no longer asks |
| 4.2.1 | 1 | **Not done** | The operating system doesn't limit which files it can reach |
| 5.1.1 | 1 | Met | Checks arguments against the tool list, does nothing if they are wrong, and tells the AI why (I1, I2) |
| 5.2.2 | 1 | Partly | The key for an approval is random and works once (D2, D3). Request numbers are sequential, though, and another AI app can look up a result |
| 5.3.1 | 1 | Met | Standard output carries only MCP. Logs go to a file |
| 5.4.1 | 1 | Partly | System folders, network paths, and MangaGet's own folders are refused, and links are followed to the real place first (F1–F3). It blocks forbidden places instead of allowing only a few |
| 5.6.1 | 2 | **Not done** | No special key against repeats. Chapters you have aren't downloaded again, but that doesn't cover every action |
| 6.1 | 1 | Partly | Passwords and proxy addresses aren't given to AI (G1, G3, G4), and lists are limited in length. Titles and folder paths are given |
| 6.2 | 1 | Partly | On Windows, proxy passwords are encrypted, but they are in the settings file, which this item doesn't allow even when encrypted. On Linux and Mac, they aren't encrypted, and only your own account can read the file (since v1.3.0) |
| 6.3 | 1 | Partly | With a proxy set, traffic always goes through it, even if it breaks. There is no limit on which addresses can be reached |
| 7.1.1 | 1 | Partly | Logs what was done, who allowed it, which AI app, and which request (H1–H6). The log stays on your computer and isn't tamper-proof |
| 7.1.2 | 1 | Met | Refuses a number that is empty, of the wrong type, or still in use (I4), and logs the number (H5) |
| 7.1.3 | 1 | Partly | Times in the log include the time zone. They come from the computer's clock, so setting it back makes them go back. The log isn't JSON either |
| 7.2.2 | 2 | **Not done** | Doesn't watch for unusual cancel and progress messages |
| 9.2 | 1 | **Not done** | Not isolated by the operating system |
| 9.3 | 2 | **Not done** | Runs under your account without a sandbox |
| 10.1 | 1 | Met | Marks the tool list as private and not to be cached |
| 10.2 | 1 | Partly | One message can be 256 KB at most (I3), and hourly amounts are limited (C1, C2). They aren't counted per AI app, and answers have no overall size limit |

The 29 that don't apply:

| Items | Why |
| :--- | :--- |
| 2.2, 2.3, 2.4, 2.5, 5.2.3, 9.1 | For servers reached over HTTP. The link inside your computer has its own check for web pages (A4) |
| 3.1.2, 3.2.2, 3.3.1, 3.3.2, 3.3.3, 3.3.4, 3.3.5, 7.2.1 | For remote sign-in (OAuth) and services with shared accounts |
| 1.3, 4.1.1, 4.1.2, 4.2.2, 4.2.3 | Up to the AI app |
| 4.1.4, 4.3.1, 4.3.2, 5.1.2, 5.1.3, 5.2.1, 5.5.1 | About features MangaGet doesn't use |
| 8.1, 8.2, 8.3 | About MCP servers from others that you connect. For MangaGet's own updates, see G2 |

## Compared With CoSAI MCP Security

[CoSAI's MCP security paper](https://www.coalitionforsecureai.org/wp-content/uploads/2026/09/model-context-protocol-security-v2.0.pdf) is a version 2.0 draft with requirements by level. These are the Level 2 ones that matter for an app on one computer. Again, this is the project's own comparison.

| Requirement | Status | Why |
| :--- | :--- | :--- |
| Listen on this computer only | Addressed | A2 |
| Check Origin and Host | Addressed | A4 |
| Authenticate local HTTP, too | Addressed | A3 |
| Check arguments and refuse undeclared ones | Addressed | I1, I2 |
| Confirm actions that delete or change things | Partly | Risky ones ask you by default (B1, B3). Others, such as downloading and editing the shelf, start as Allow, and you can change that |
| Treat tool results as untrusted | Partly | E1–E3. It can't be ruled out |
| Log the tool, target, result, and request number | Addressed | H1–H6 |
| Keep secrets in the operating system's store | Partly | Proxy passwords are encrypted on Windows. The token is an ordinary file. On Linux and Mac, nothing is encrypted |
| Isolate with a sandbox or container | **Not done** | See [What It Can't Stop](#what-it-cant-stop) |

## Found a Problem?

Please report it privately. [SECURITY.md](../SECURITY.md) explains how.
