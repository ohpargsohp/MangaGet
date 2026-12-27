# MangaGet

*Vibe coded. Vibe used. Human approved.*

**Windows 漫画下载器，可由 AI 直接操作。**

支持 DM5、8comic、Mangabz、拷贝漫画、漫画柜、漫画1234、GoDa，涵盖搜索、下载、补缺与更新追踪。可自行操作，也可交给 Claude、Antigravity 等支持 MCP 的 AI 程序。

### [⬇️ 下载 Windows 版](https://github.com/ohpargsohp/MangaGet/releases/latest)

免费、无广告、无需注册，解压即可使用。

[使用说明](docs/GUIDE-CN.md)　·　[更新记录](https://github.com/ohpargsohp/MangaGet/releases)　·　[繁體中文](README-TW.md)　·　[English](README.md)

| 特色 | 说明 |
| :--- | :--- |
| **AI 操作** | 内置 MCP 与 22 个工具，一键接入，不需要密钥 |
| **权限管理** | 九类操作可分别设为不开放、先问我或直接做，并保留记录 |
| **七站搜索** | 同时搜索七个网站，简繁皆可，优先采用有最新话的来源 |
| **完整下载** | 逐张检查，只补缺页；断网恢复后自动接续 |
| **更换来源** | 单部或整个书架皆可换站，已下载的不必重新下载 |
| **更新追踪** | 自动检查书签；更新数量异常时，先确认再下载 |
| **后台运行** | 由 AI 或命令启动时不需开窗口，全部完成后弹出通知 |
| **对网站温和** | 限制同时下载数，每话之间休息，网站繁忙时自动暂停 |

**由 AI 安装**：将下面的文字粘贴给 Claude Code、Codex 等能执行命令的 AI。

```
按照 https://raw.githubusercontent.com/ohpargsohp/MangaGet/main/llms.txt 的说明，帮我安装 MangaGet，并接到你身上。
```

---

## 安装与接入 AI

1. **[下载](https://github.com/ohpargsohp/MangaGet/releases/latest)** `MangaGet-v…-windows-x64.zip`，解压后双击 `MangaGet.exe`。
2. 到左边的 **AI**，在你用的程序旁边点**接入**。
3. 把那个 AI 程序完全关掉再打开，问它：“我的 MangaGet 书架上有哪些漫画？”

| AI 程序 | 情况 |
| :--- | :--- |
| **Antigravity** | 一键接入，已实际使用过 |
| **Claude Desktop** | 一键接入，尚未在其中实际测试 |
| **ChatGPT 桌面版** | 一键接入，依官方文档制作，尚未实际测试；不支持网页版 |
| **Claude Code、Codex 等能执行命令的 AI** | 点**复制说明**并粘贴给它，由它自行接入；接线命令已用实际程序测试 |
| **其他支持 MCP 的程序** | 点**复制设置**，粘贴到该程序的 MCP 设置 |

接入后不需保持 MangaGet 打开。AI 需要时会在后台运行，闲置后自动结束；关闭 AI 程序，下载仍会继续。[详细说明](docs/GUIDE-CN.md#让-ai-帮你操作)

> 请勿解压到 `C:\Program Files`，程序在该处无法保存设置。

### 出现 Windows 警告

第一次打开时，Windows 可能会说“已保护你的电脑”。**确定是从这里下载的，就点“更多信息 → 仍要运行”。**

- **原因**：MangaGet 是个人制作的免费程序，没有付费的数字签名，因此 Windows 无法识别。这代表“没看过”，不是“有病毒”。
- **只从[这个项目的下载页](https://github.com/ohpargsohp/MangaGet/releases)取得**：其他地方转传的文件，无法保证未经修改。代码全部公开，安装包由 GitHub 自动打包。
- **核对文件**：下载页列有每个文件的 SHA-256，可以[自行核对](docs/GUIDE-CN.md#核对下载的文件)。
- **没有“仍要运行”，或文件消失**：请见[处理方式](docs/GUIDE-CN.md#windows-拦截-mangaget)。

---

## 使用示例

> **你**：我的书架上，哪些漫画中间有缺话？帮我补全。
>
> **AI**：《星尘便利店》缺第 50 话，《纸船航线》缺第 12、13 话，网站上都有。三话都排进下载了。
>
> **你**：顺便看看有没有更新，有的话都下载回来。
>
> **AI**：有 2 部更新了，一共 3 话，已经开始下载。

<sub>此为示范，漫画名称为虚构，AI 的实际回答会有所不同。</sub>

其他可以交给 AI 的事：

- “帮我找间谍过家家，用话数最新的那个网站”
- “第 50 话这个网站没有，换一个网站补”
- “整个书架重新扫描一次来源，看哪些该换网站”
- “把整部转成 CBZ，我要放平板看”
- “MangaGet 怪怪的，帮我看一下哪里坏了”

---

## 界面与操作

不使用 AI 时，所有功能都能在窗口中操作。

![四个步骤：输入名称找漫画、挑章节、下载、收进书架](docs/preview.png)

<sub>图中的漫画名称与封面均为虚构，截图为繁体界面。</sub>

除了开头列出的特色，另外提供：

- **剩余时间**：下载中显示预估所需分钟数，已下载的不列入计算。
- **网站速度**：依这台电脑的实际下载结果，标示各网站为快、普通或慢，可依此排序。
- **代理**：支持 HTTP 与 SOCKS5，可批量导入，整体或各网站分别排定优先级。出故障时依次切换，恢复后自动切回；全部中断时会等待，不会自行改为直连。可测试各代理连接至每个漫画网站的反应时间，并依结果排序；也可开启每日自动测试与调整。
- **界面语言**：繁体中文、简体中文与英文，可随时切换，不影响下载中的任务。
- **体检**：检查硬盘、网络、网站与计划任务，列出问题与处理方式。
- **CBZ 转换**：另存为 CBZ 供平板阅读，原图保持不变。

### 分流下载

将还没下载完的漫画分散到多个网站同时下载，并在应用前显示预估时间。以作者排队中的 709 话为例，预估时间由 69 分钟缩短为 **28 分钟**。

![重新扫描来源的界面：一、看每个网站最新到第几话；二、点“分流”；三、左下角写出每个网站要下载几话、大约几分钟](docs/balanced.png)

操作方式：在**书架**点**重新扫描来源**，依次选择**分流**与**应用**。

<sub>时间依作者电脑的实测速度估算，实际情况因网络与网站而异。DM5 为简体，改由该站下载的部分会是简体。</sub>

---

## 权限与安全

![AI 页：上面是开关和接入 AI 程序的按钮，下面是每种权限的三段选择](docs/ai.png)

- **三段权限**：九类操作各自设为不开放、先问我或直接做。换网站、删除文件、改设置、管理网站默认为先问我。
- **询问方式**：列出 AI 要做的事，允许后才执行。支持的 AI 程序会在对话中询问，其他由 MangaGet 弹出窗口；删除文件、管理网站与更改保存位置，一律在 MangaGet 的窗口询问。
- **累计上限**：数量以一小时合计，分批进行也会计入。删除文件、移出书架或书签超过 5 部时必定询问；拒绝后 10 分钟内不得再问同一件事。
- **权限保护**：AI 功能默认关闭，只接受本机连接。AI 无法修改权限；若有其他程序放宽权限，下次打开时会请你确认。
- **防止网站文字误导**：漫画名称与简介交给 AI 时，一律标示为数据而非命令，也无法在询问窗口中假冒 MangaGet 的消息。
- **记录与撤销**：记录哪个 AI 在何时做了什么，可撤销的操作提供**撤销**。删除文件只会移至回收站。

以上只管得到通过 MangaGet 进行的操作。能直接控制整台电脑的 AI 不受此限，详见 [SECURITY.md](SECURITY.md)。

<details>
<summary><b>AI 手上的 22 个工具</b></summary>

<br>

| 工具 | 做什么 | 属于哪个权限 |
| :--- | :--- | :--- |
| `list_shelf` | 看书架：下载了几话、有没有更新、中间缺了哪几话 | 查看 |
| `get_manga` | 看一部漫画：网站有几话、还缺哪几话 | 查看 |
| `search_manga` | 七个网站一起搜索，简体繁体都会找 | 查看 |
| `get_status` | 看下载进度、大约还要几分钟、哪几话没下载好和原因、哪个网站在忙、各站快不快 | 查看 |
| `check_new` | 检查书签有没有更新 | 查看 |
| `review_new` | 突然多出来、先没下载的话：看、下载、或跳过 | 看是查看，下载一定会先问你，跳过是书架与书签 |
| `check_health` | 体检：看哪里不对劲，和怎么办 | 查看 |
| `find_other_sites` | 找这部漫画在哪些网站也有、各有哪几话 | 查看 |
| `get_settings` | 看设置和网站列表 | 查看 |
| `download` | 下载指定的话，或补齐缺的 | 下载 |
| `download_new` | 下载全部更新 | 下载 |
| `verify_chapters` | 核对“待核对”的话有没有缺页，不重新下载 | 下载 |
| `manage_downloads` | 暂停、继续、调顺序、移除 | 管理任务 |
| `edit_shelf` | 加入或移出书架、加书签 | 书架与书签 |
| `convert_cbz` | 转成 CBZ、切换自动转 | 转 CBZ |
| `rescan_sources` | 批量重新扫描来源、分流，一次换好几部 | 看是查看，换是换网站 |
| `use_other_site` | 几话改从其他网站下载，或整部换过去 | 换网站 |
| `delete_files` | 把漫画的文件移到回收站 | 删除文件 |
| `change_settings` | 改速度、网站顺序、保存位置等设置 | 改设置 |
| `manage_sites` | 开关、添加、修改、删除网站 | 管理网站 |
| `show_window` | 把 MangaGet 窗口打开给你看 | 查看 |
| `check_request` | 看你允许了没有 | 不用权限 |

AI 的权限页没有工具可以碰，只有你能改。想多加一个工具，看[开发文档](docs/DEVELOPMENT-TW.md#讓-ai-使用mcpv31-起)。

</details>

---

## 工作原理

AI 规划步骤，MangaGet 运行并汇报结果，两者通过 MCP（AI 程序连接外部工具的通用标准）沟通。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/agent-cn-dark.svg">
  <img src="docs/agent-cn.svg" alt="架构图：你开口，AI 程序规划步骤，通过 MCP 调用 MangaGet 的工具。先过你设的权限，再由 MangaGet 排队、调度、同时下载、核对，最后把结果汇报给 AI。不用 AI 时，自己点按钮或输入命令也走同一套流程" width="960">
</picture>

针对 AI 的使用方式，MangaGet 做了以下设计：

| AI 的限制 | MangaGet 的做法 |
| :--- | :--- |
| 看屏幕、点鼠标又慢又容易出错 | 直接提供工具，命令明确 |
| 列表过长时会遗漏内容 | 只返回重点，例如“有 1-49、51-68 话” |
| 无法长时间等待下载 | 立即返回任务编号，在后台运行，并告知预计完成时间 |
| 凭对话记忆判断，可能与现状不符 | 每次下载都附上硬盘目前的实际情况 |
| 多个 AI 同时使用会互相干扰 | 由单一 MangaGet 统一排队运行 |

---

## 命令操作

同一文件夹内的 `mangaget-cli.exe` 提供与 AI 相同的功能，适合脚本与计划任务：

```
mangaget-cli shelf --show new
mangaget-cli download "星尘便利店" 50-60 --wait
mangaget-cli download-new --wait
```

窗口打开时由窗口运行，否则在后台运行；与 AI 共用同一个开关与权限。[怎么每天自动下载更新](docs/GUIDE-CN.md#用命令操作)

---

## 支持的网站

| 网站 | 文字 | 要知道的事 |
| :--- | :---: | :--- |
| [DM5 动漫屋](https://www.dm5.com/) | 简体 | |
| [8comic 无限动漫](https://www.8comic.com/) | 繁体 | VIP 专区的漫画下载不到 |
| [Mangabz](https://mangabz.com/) | 繁体 | |
| [拷贝漫画](https://www.2026copy.com/) | 简繁都有 | 比较慢，网站要求每一话之间至少等 10 秒 |
| [漫画柜](https://www.manhuagui.com/) | 简繁都有 | 默认排在后面，当备用用。网站同样要求至少隔 10 秒，下载太快会被封 IP |
| [漫画1234](https://m.wmh1234.com/) | 简繁都有 | 备用。有些话是 AI 翻译；要会员或付费的话不会下载 |
| [GoDa G站漫画](https://godamh.com/) | 简繁都有 | 默认排最后，当备用用。有些漫画比别站旧，有些图上有网站自己加的横幅 |

七个都在 2026 年 12 月实际下载测试过。网站改版后可能会暂时下载不到，要等新版 MangaGet 修正。

---

## 常见问题

**可以直接在里面看漫画吗？**<br>
目前还不行。漫画保存为普通图片，点**打开文件夹**，用你习惯的看图软件看就好。

**Mac、Linux 或手机能用吗？**<br>
下载就能用的版本只有 Windows 的（10 以上、64 位）。<br>Linux 和 Mac 可以用源代码跑，需要会输入几行命令，[按这里做](docs/GUIDE-CN.md#在-linux-或-mac-上用)。Linux 在 Ubuntu 24.04 上测过；**Mac 还没有实际测过**。<br>手机不行。

**怎么更新？**<br>
有新版时左边会出现**更新**按钮，点一下就会下载、换成新版再打开，书架和设置都会留着。更换失败会自动退回旧版。<br>v28 以前没有这个按钮，要先关掉 MangaGet，把新版的文件盖过去一次。

**它会收集我的数据吗？**<br>
不会。不用账号，书架和记录都只存在你的电脑。它平常只会连到漫画网站，另外每天最多问一次 GitHub 有没有新版，这个可以关掉；点了更新才会下载。<br>下载失败或你点体检时，会跟微软、GitHub 或 1.1.1.1 的主机连一下，确认是不是你的网络断开了，不会传任何数据。<br>如果你接入 AI，它查到的东西（例如书架上有哪些漫画）会传给那个 AI 的公司，就像你自己输入告诉它一样。

**用 AI 操作要另外付费吗？**<br>
MangaGet 不收费。AI 程序收不收费、能用多少，看你用的那一家。

**下载到一半一直失败？**<br>
多半是网站在忙，或觉得你下载太快。先休息一下，再点**补全缺图**。更多情况看[使用说明](docs/GUIDE-CN.md#遇到问题时)。

**以前的 MangaKit 是同一个程序吗？**<br>
是，v25 起改名叫 MangaGet。把新版盖到旧的文件夹就好；放在新文件夹也行，第一次打开时会问你要不要把旧数据复制过来。

---

## 使用前请知道

下载下来的漫画请自己看就好，不要再传出去，也请遵守各网站的规定。喜欢的作品，有正版就支持正版。MangaGet 是个人做的独立项目，和这些网站没有关系。

---

<details>
<summary><b>想自己改程序，或加新的网站</b></summary>

<br>

MangaGet 用 Python 和 PySide6 写成，需要 Python 3.10 以上。

```
git clone https://github.com/ohpargsohp/MangaGet.git
cd MangaGet
pip install -r requirements.txt
python main.py
```

这是 Windows 的写法。Linux 和 Mac 看[使用说明](docs/GUIDE-CN.md#在-linux-或-mac-上用)。

| 想做的事 | 看这里 |
| :--- | :--- |
| 加一个新网站（简单的不用写程序） | [使用说明：添加网站](docs/GUIDE-CN.md#添加网站要懂一点网页) |
| 了解内部怎么工作 | [开发文档](docs/DEVELOPMENT-TW.md)（繁体中文） |
| 请 AI 帮你改 | [AGENTS.md](AGENTS.md)，很多 AI 会自己先读 |
| 给 AI 多加一个工具（MCP） | [开发文档：让 AI 使用](docs/DEVELOPMENT-TW.md#讓-ai-使用mcpv31-起) |
| 跑测试（用假网站，不会连到真的） | `python -m tests` |
| 打包成免安装版 | 先 `pip install pyinstaller`，再运行 `build.bat`，成品在 `dist\MangaGet\` |

</details>

## 致谢与许可

**谁做了什么**

- **Gregory**（作者）：决定要做什么、怎样才算好用，每一版都由他决定。像 Kubernetes 一样分派漫画、每个网站互不等待也各自设置、对网站要温和、批量重新扫描来源，还有把 MCP 直接内置、让 AI 按你设的权限做事，都是他的主意。他用自己的书架实际跑，找出了自动测试发现不了的设计问题。
- **Claude**（Anthropic 的 AI 助手）：依照他的方向，把想法做成程序。代码、自动测试、打包、说明文档、翻译和图，都是它做的。
- **Antigravity**（Google 的 AI 开发工具）：负责审查和出主意。它读过代码，找出更新和 CBZ 转换的问题，也建议了 CBZ 的格式、后台版与命令行版的架构，以及检查更新时各站同时进行。

**参考与许可**

- **8comic 解析**：代码是重新写的，做法参考了 [WLComics](https://github.com/WebberLai/WLComics)、[keiyoushi/extensions-source](https://github.com/keiyoushi/extensions-source)、[ComicGUISpider](https://github.com/jasoneri/ComicGUISpider)、[Comic-Toolbox](https://github.com/freedy82/Comic-Toolbox) 和 [ComicCrawler](https://github.com/eight04/ComicCrawler)
- **DM5 解析**：一次取得整话图片的做法参考 [ComicCrawler](https://github.com/eight04/ComicCrawler)；直接读取章节页图片的做法与封面位置，参考 [keiyoushi/extensions-source](https://github.com/keiyoushi/extensions-source)
- **网站文字附提醒、复制说明让 AI 自己接入**：想法来自 [Arroxy](https://github.com/Arroxy/Arroxy)，代码是自己写的
- **更新暴增先拦、断网等待、体检**：想法来自 [MeManga](https://github.com/meellm/MeManga)，代码是自己写的
- **CBZ 书籍信息**：采用源自 ComicRack 的 `ComicInfo.xml` 格式
- **MCP**：照 [Model Context Protocol](https://modelcontextprotocol.io/) 的公开规格自己写的，程序里没有用别人的库；测试时用官方 [Python SDK](https://github.com/modelcontextprotocol/python-sdk) 当客户端确认
- **简繁对照表**：整理自 [OpenCC](https://github.com/BYVoid/OpenCC)（Apache License 2.0）
- **许可**：以 [MIT License](LICENSE) 发布。打包进去的第三方库（包括 PySide6 / Qt）仍依各自的许可证。
