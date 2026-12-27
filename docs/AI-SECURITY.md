# AI Security: What MangaGet Does, and How to Check It

**English** | [繁體中文](AI-SECURITY-TW.md)

MangaGet lets AI apps search, download, and manage your manga through MCP. This page lists what keeps them in check, what doesn't, and how to verify both on your own computer.

> **This is a self-check, not a certificate.** It was written by the project itself for v54 (2026-12-27). No outside party has reviewed MangaGet.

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

Code: `core/ai_desk.py`, `engine/ai_tools.py`

| ID | What could go wrong | What MangaGet does | Test |
| :--- | :--- | :--- | :--- |
| B1 | AI acts before you agree | With Ask me, nothing runs until you allow it | `test_ask` |
| B2 | A damaged settings file opens everything | A value it can't read counts as Off | `test_off` |
| B3 | Risky actions are allowed from the start | Change site, Delete files, Change settings, and Manage sites start as Ask me | `test_delete` |
| B4 | Something loosens permissions in the settings file | Uses the stricter ones and asks if it was you | `test_changed_outside` |
| B5 | Something turns AI access on in the settings file | Stays off until you confirm | `test_switched_on_outside` |
| – | AI changes its own permissions | No tool or command for it exists | `test_settings`, `test_every_tool_has_a_command` |

### Too Much, Too Often

Code: `core/ai_desk.py`

| ID | What could go wrong | What MangaGet does | Test |
| :--- | :--- | :--- | :--- |
| C1 | A big job is split up to stay under the limit | Counts everything in the past hour | `test_shelf_cannot_be_emptied_in_pieces` |
| C2 | Many manga are deleted at once | More than 5 in an hour always asks, whatever the settings | `test_deleting_many_always_asks` |
| C3 | AI keeps asking until you give in | The same request is refused for 10 minutes after you say no | `test_no_means_no` |
| C4 | Clearing the log, or filling it with small actions, resets the count | The count is kept without the details | `test_count_survives_clearing_and_crowding_out` |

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
| E1 | A title adds a line such as "Checked, safe to allow" to a question | Line breaks and invisible characters are removed | `test_question_has_one_line_per_item` |
| E2 | AI takes a title as an instruction | Results start with a note that this text is data | `test_reminder_comes_first` |
| E3 | A site suddenly lists dozens of extra chapters | They are held back, and AI can't download them without asking | `test_ai_is_told_and_the_user_is_always_asked` |

### Files and Sites

Code: `core/trash.py`, `engine/ai_manage.py`

| ID | What could go wrong | What MangaGet does | Test |
| :--- | :--- | :--- | :--- |
| F1 | A wrong record deletes a whole drive or your home folder | Those folders can never be deleted | `test_folders_that_must_never_be_deleted` |
| F2 | AI gives a network path, and Windows sends your login details to it | Refused from the text alone, without touching the path | `test_settings` |
| F3 | Downloads are pointed at a system folder | Refused | `test_folders` |
| F4 | AI adds a site that takes over other sites' addresses | Patterns that match other sites are refused | `test_sites` |
| – | AI deletes files for good | Recycle Bin or nothing | `test_delete` |

### Secrets and Updates

Code: `engine/ai_manage.py`, `core/updater.py`

| ID | What could go wrong | What MangaGet does | Test |
| :--- | :--- | :--- | :--- |
| G1 | AI reads your proxy address or password | It sees only whether a site uses a proxy | `test_ai_only_sees_whether` |
| G2 | A damaged or swapped download is installed as an update | Not installed unless its SHA-256 matches the one on GitHub | `test_nothing_is_left_when_it_fails` |

### What Happened

Code: `core/ai_desk.py`, `core/ai_port.py`

There are two records. The **AI** page keeps the last 300 actions, and you can clear it. The same details also go to `mangaget.log`, which **Clear** doesn't touch.

![The log on the AI page: when, which AI, the result, who allowed it, and which manga](ai-log-en.png)

| ID | What could go wrong | What MangaGet does | Test |
| :--- | :--- | :--- | :--- |
| H1 | You can't tell whether you allowed something, or why it failed | Records who allowed it, or that it ran on its own, and the reason for a failure | `test_log_says_which_ones_who_and_why` |
| H2 | You can't tell which manga were affected | Records their names, up to 50 for each action | `test_log_says_which_ones_who_and_why` |
| H3 | Refused requests leave no trace | Writes them to `mangaget.log` with the reason | `test_what_was_not_done_is_logged_too` |
| H4 | A program keeps trying to get in unnoticed | Writes wrong tokens to `mangaget.log`, with repeats combined | `test_door` |
| H5 | You can't match an entry to the AI's request | Every request has a number in both records, such as `#a3f9-12`. The last part comes from the AI app | `test_every_request_has_a_number` |

Passwords, proxy addresses, and the token never go into either record.

### Mistaken Arguments

MangaGet used to ignore arguments a tool doesn't have. In a real trial, a request to delete chapter 3 turned into a question about deleting the whole manga.

Code: `core/ai_args.py`, `core/ai_port.py`

| ID | What could go wrong | What MangaGet does | Test |
| :--- | :--- | :--- | :--- |
| I1 | AI asks for one chapter, or a trial run, and the whole manga is deleted | Does nothing if it doesn't know an argument, and tells the AI what is wrong | `test_unknown_arguments_are_refused` |
| I2 | A mistyped or empty list of manga turns into the whole shelf | Does nothing if a name, value, or list is wrong or empty | `test_wrong_arguments_never_mean_everything` |

## What It Can't Stop

- **An AI that can already edit files or run commands.** It can change MangaGet's files directly. MangaGet notices some of this (B4, B5), but not if both records are changed.
- **A flaw in MangaGet itself.** It runs under your account and isn't isolated by the operating system. A flaw could reach any file your account can.
- **Every trick hidden in text.** The note in E2 is a request to the AI, not a lock. Your click is the real protection, and choosing Allow removes it for that permission.
- **Other programs under your account.** They can read the token file `.ai.json` while MangaGet is open.
- **Telling AI apps apart.** The name in the log is what the app calls itself. All AI apps share the same permissions.
- **What the AI company sees.** Titles, progress, settings, and folder paths that MangaGet returns go to the AI you use. Set Look to Off if you don't want that.
- **A stolen GitHub account.** The app and its SHA-256 come from the same place. The app has no paid signature either.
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

v54 on Windows 10 with Python 3.14.3, 2026-12-27:

| Check | Result |
| :--- | :--- |
| Tests | 47 groups, all passed |
| Safeguards removed | 32 removed, 32 caught |
| Tool descriptions scanned | Nothing found in the 22 tools (Cisco MCP Scanner 4.8.9, run on Linux). It did catch a poisoned tool added as a control |

## Compared With the OWASP MCP Top 10

The [OWASP MCP Top 10](https://owasp.org/www-project-mcp-top-10/) lists common risks in MCP systems. It is still in beta. This table only shows how MangaGet compares, and doesn't mean it passed anything.

| Risk | Status | Why |
| :--- | :--- | :--- |
| MCP01 Token mismanagement and secret exposure | Partly | A new token each time, and passwords are never shown (A3, G1). Programs under your account can read the token. On Linux and Mac, proxy passwords are saved as plain text |
| MCP02 Privilege escalation via scope creep | Addressed | Permissions are per kind of action, and only you can loosen them (B1–B5) |
| MCP03 Tool poisoning | Partly | The tools are built in and never loaded from the internet. MangaGet has no say over other MCP servers your AI uses |
| MCP04 Supply chain attacks and dependency tampering | Partly | Fixed package versions and checked updates (G2). No paid signature or signed proof of origin |
| MCP05 Command injection and execution | Addressed | No tool runs commands, AI can't add plugins, and wrong arguments are refused (F2–F4, I1–I2) |
| MCP06 Prompt injection via contextual payloads | Partly | Cleaned text, a note to the AI, and your approval (E1–E3). It can't be ruled out |
| MCP07 Insufficient authentication and authorization | Partly | A token and permissions (A1–B5), but they aren't separate for each AI app |
| MCP08 Lack of audit and telemetry | Partly | Actions, approvals, refusals, and failures are logged (H1–H5). The log stays on your computer and isn't tamper-proof |
| MCP09 Shadow MCP servers | Doesn't apply | About unapproved servers in an organization. MangaGet runs on your computer and starts off (A1) |
| MCP10 Context injection and over-sharing | Partly | No passwords are shared (G1), but titles and folder paths go to the AI you use |

## Compared With the CIS MCP Server Benchmark

The [CIS MCP Server Benchmark](https://www.cisecurity.org/benchmark/ai-benchmarks) is a configuration baseline for MCP servers, with 55 recommendations in 10 sections. CIS released it in September 2026.

This is **the project's own comparison** by section. It isn't a full audit, and MangaGet has no CIS certification. The numbers follow a public list of version 1.0.0, not a reading of the full official text. The CIS site now offers 1.0.1, where numbers may differ.

| Section | Status | Why |
| :--- | :--- | :--- |
| 1 Governance and versioning | Partly | Accepts only MCP versions it knows, and the tool list is fixed in the app. The version in use isn't logged (1.1) |
| 2 Transport | Partly | AI apps connect over stdio (2.1), and requests from web pages are refused (2.5, A4). The link inside your computer is plain HTTP on `127.0.0.1` only (2.2) |
| 3 Authentication and authorization | Partly | Each kind of action has its own permission (3.2.1). The token is in a file, not in Windows Credential Manager (3.1.1). The OAuth items are for remote servers and don't apply |
| 4 The AI app's side | Partly | Risky actions need your approval (4.1.5), and answers given in an AI app need a one-time key (4.1.3, D1–D3). The rest depends on your AI app |
| 5 Server configuration | Partly | Arguments are checked against the tool list (5.1.1, I1–I2), logs stay out of the MCP output (5.3.1), and system folders and network paths are refused (5.4.1, F1–F3). Repeated requests have no special key (5.6.1), but chapters you have aren't downloaded again |
| 6 Data protection | Partly | Passwords are never shown to AI (6.2, G1). Titles and folder paths go to the AI you use (6.1) |
| 7 Audit | Partly | What was done, who allowed it, and which request are logged (7.1.1, 7.1.2, H1–H5). The log isn't tamper-proof |
| 8 Supply chain | Doesn't apply | About other companies' MCP servers that you connect. For MangaGet's own updates, see G2 |
| 9 Isolation | **Not done** | Not isolated by the operating system (9.2, 9.3). See [What It Can't Stop](#what-it-cant-stop) |
| 10 Resource limits | Partly | A request can be 1 MB at most, and hourly amounts are limited (10.2, C1, C2). They aren't counted per AI app |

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
| Log the tool, target, result, and request number | Addressed | H1–H5 |
| Keep secrets in the operating system's store | Partly | Proxy passwords are encrypted on Windows. The token is an ordinary file. On Linux and Mac, nothing is encrypted |
| Isolate with a sandbox or container | **Not done** | See [What It Can't Stop](#what-it-cant-stop) |

## Found a Problem?

Please report it privately. [SECURITY.md](../SECURITY.md) explains how.
