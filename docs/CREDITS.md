# Roles

**English** | [繁體中文](CREDITS-TW.md) | [简体中文](CREDITS-CN.md)

MangaGet is made by one person and two AI tools. This page records what each of them did.

For the projects it refers to and the license, see the [README](../README.md#credits--license).

| Who | Role |
| :--- | :--- |
| **Gregory** (author) | Sets the direction and design principles, and approves every version |
| **Claude** (Anthropic's AI assistant) | Produces the code, tests, packages, documentation, translations, and pictures under Gregory's direction |
| **Antigravity** (Google's AI development tool) | Reviews the code and makes suggestions |

## Gregory

### Main ideas

- Assigning work the way Kubernetes does, sites that run independently, going easy on the sites, rescanning and balancing sources in bulk, and built-in MCP with graded permissions
- Uses the app on his own shelf, and finds design problems that automated tests miss

### Proxies and security (v47–v55)

- Set the full requirements for proxies, including a separate order for each site, automatic failover, and adjustment by health, and ruled out rotating IPs to avoid blocks
- Insisted that the speed test cover every manga site, that the Simplified Chinese interface use local wording, and that AI safeguards come with evidence others can check and be compared with MCP security benchmarks

### Recent (v56–v1.3.0)

- Reported manga on Manhuagui whose chapters couldn't be read, and decided the app should be able to confirm age automatically
- Asked for a public step-by-step diagram for adding a site, had tests added for 8comic, and had download efficiency and review comments evaluated before choosing what to change
- Asked whether the site code was original and followed best practice, and approved the fixes
- Asked for support for DeepSeek and more AI apps, and chose which ones to include
- Came up with the workflow where the AI finds titles, the user picks, and MangaGet downloads
- Decided to provide the skill as a single file, with no button in the app
- Asked for a fresh look at the whole 8comic download, and approved reading one reader page per manga
- Had Antigravity review the app again and Claude check the findings, and approved the eight changes in v67
- Asked for a review of how Arroxy's sole developer works with AI, and approved what v68 took from it
- Asked for updates that don't require reopening AI apps, and had Antigravity review v68
- Proposed an SBOM (a list of every software component) for MangaGet, asked for it as an easy-to-read table, and approved shipping one with every release, signed by GitHub
- Proposed three-part version numbers, and approved 1.0.0 as the first official version
- Had Antigravity compare four open-source manga projects and Claude check the findings, and approved the six changes in v1.1.0
- Decided to list MangaGet in the MCP directories, and approved the public text
- Asked for an easier way to use MangaGet on Linux, and chose the unpack-and-run package
- Had Antigravity review the Linux version, approved the nine changes in v1.3.0, and decided to add one-click updates on Linux

## Claude

### Proxies and security (v47–v55)

- Built proxy failover, per-site speed tests, and daily adjustment, the interface and documents in three languages, the AI audit log, and the security page
- Checked the tests by removing 38 safeguards one at a time, and found and fixed flaws such as a way around the hourly limits and unknown arguments being ignored

### Recent (v56–v1.3.0)

- Built age confirmation for Manhuagui, a single exit for error messages sent to AI, and the diagram and examples for adding a site
- Checked 8comic parsing against Node.js, and fixed a way to use up memory and some silent wrong answers
- Measured efficiency from real download records, then shortened the check before resuming, cut reconnections, and let speed recover after a slowdown
- Limited the size of pages and images, stopped addresses given by a site from reaching the user's own network, and removed the stalls that hostile pages could cause
- Surveyed how AI apps connect and provided six settings formats
- Drew the workflow comparison, guided the AI to follow it, and made one request cover several manga with a single approval
- Capped the length of replies to AI, and added a decision list, upgrade tests on data from old versions, and a check that tests aren't removed
- Wrote the skill file
- Found that one 8comic reader page holds the image data of the whole manga, and checked it with real manga
- Reproduced the address flaw, found that it reached strangers' sites too, and made only the host count. Found that titles weren't in quotation marks when asking in English
- Checked that review against Arroxy's source and chose what suits this project. Found that AI might repeat a finished action when its answer was cut short
- Found by testing that the next update always failed while an AI app stayed open, and moved the tool list into the main program
- Listed every component's version, license, and known vulnerabilities, found that covers could open SVG files, and made the check automatic before each release
- Added GitHub's proof of origin, so anyone can verify which commit a file was built from
- Switched to three-part version numbers, and locked the build steps and build tools to fixed versions
- Scanned a real manga library, found old chapters that repeat one picture and passed the page check, and added a check for them. Built the shelf backup and the tool that checks every site
- Built the connector and the automatic listing in the MCP Registry, and set up the Glama build
- Built the Linux package, its missing-file check, and its component list, and tested it on a newer and an older Ubuntu setup
- Built one-click updates and desktop integration on Linux and the weekly site check, and capped the memory used to restore a backup

## Antigravity

### Main contributions

- Found problems in updating and CBZ conversion, and suggested the CBZ format, the windowless and command-line design, and checking all sites for new chapters at once

### Proxies and security (v47–v55)

- Suggested the structure of the proxy list and bulk import and what the AI audit log should record
- Compared MangaGet with the CIS benchmark, and pointed out gaps in request numbers, message size, and error messages
- Pointed out slow searches and a problem with the packaging list

### Recent (v56–v1.3.0)

- Reviewed v55 and pointed out error messages that exposed raw text and incomplete argument checks
- Reviewed the download code and pointed out repeated plugin loading, repeated checks of downloaded images, frequent reconnections, and speed that never recovered
- Suggested checking the shelf before recommending titles
- Studied the Arroxy project and proposed the decision list, the old-data tests, and the protection for tests
- Pointed out that commands didn't answer in JSON when AI access was off
- Found that address matching could be bypassed and that automatic age confirmation turned itself off. Pointed out that an old AI request could overwrite a setting and that some answers lacked the reminder
- Reviewed Arroxy again and suggested tracing marked text to find missing reminders, and comparing tools and parameters with the last release
- Reviewed v68 and pointed out that the tests missed renamed commands and swapped parameters
- Reviewed v69 and pointed out that one test never ran and that the reminder to reopen AI apps could be missed or shown by mistake
- Reviewed the packages in v70 and suggested upgrading requests and raising the minimum versions
- Suggested locking the programs used in the build, and pointed out that older versions can't read three-part version numbers
- Studied MeManga, Suwayomi, Mihon, and manga-downloader, and suggested spotting repeated pictures, backing up the shelf regularly, and checking the sites regularly
