# MangaGet

[![Release](https://img.shields.io/github/v/release/ohpargsohp/MangaGet?label=Release&color=2ea44f)](https://github.com/ohpargsohp/MangaGet/releases/latest)
[![Windows 10+](https://img.shields.io/badge/Windows-10%2B-0078D4)](https://github.com/ohpargsohp/MangaGet/releases/latest)
[![MCP: 22 tools](https://img.shields.io/badge/MCP-22_tools-6E56CF)](docs/GUIDE-CN.md#让-ai-帮你操作)
[![License: MIT](https://img.shields.io/github/license/ohpargsohp/MangaGet?label=License&color=0a7bbb)](LICENSE)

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
| **代理** | 各网站可独立排序，中断时自动切换，不会改为直连 |
| **安全可验证** | AI 防护均有测试佐证，并公开已知限制与验证方法 |
| **对网站温和** | 限制同时下载数，每话之间休息，网站繁忙时自动暂停 |

**由 AI 安装**：将下面的文字粘贴给 Claude Code、Codex 等能执行命令的 AI。

```
按照 https://raw.githubusercontent.com/ohpargsohp/MangaGet/main/llms.txt 的说明，帮我安装 MangaGet，并接到你身上。
```

---

## 为什么交给 AI

**AI 懂漫画，MangaGet 懂网站，你负责决定。**

想找漫画时，手上往往只有一位作者、一种类型或一段剧情；下载器却需要确切的名称。过去这段落差由你补上：查作品、记名称、换译名，再逐部搜索与下载。

接入 AI 后，各自做擅长的事：AI 理解你的描述、列出作品、换译名搜索；MangaGet 连接网站、下载并逐页核对。你只需提问与挑选。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/workflow-cn-dark.svg">
  <img src="docs/workflow-cn.svg" alt="没有 AI 和有 AI 的流程对比。没有 AI：自己上网找作品、记下名称，再逐部搜索、选话、点下载，下载 5 部要 12 步。有 AI：问 AI、挑想看的，搜索和下载由 AI 逐部完成，只要 2 步。两边都由 MangaGet 在后台下载" width="960">
</picture>

<sub>步数按流程计算，并非计时；不含找不到时的重试、话数过多时的确认，以及最后查看结果。</sub>

| 对比 | 没有 AI | 有 AI |
| :--- | :--- | :--- |
| **从哪里开始** | 必须知道漫画名称 | 作者、类型或剧情皆可 |
| **下载 5 部** | 12 步：查询、记录、搜索 5 次、下载 5 次 | 2 步：提问、挑选 |
| **两岸译名不同** | 自行换名称再搜索 | AI 改用台湾、大陆或日文名称再搜索 |
| **你的角色** | 操作每个步骤 | 决定要看什么 |
| **事前准备** | 无，打开即可使用 | 需要一个接入 MangaGet 的 AI 程序 |
| **请注意** | 名称必须正确 | AI 列出的作品可能有误，请先确认再挑选 |

**接入后，可以这样开始**：将 `〇〇` 换成作者、类型或剧情。

```
〇〇有哪些漫画？先看我的书架，已经有的标出来。列成列表，附上简介，并标出已完结的。等我挑好，再用 MangaGet 下载。
```

不使用 AI 也没关系，所有功能都能在窗口中操作。

---

## 安装

1. **[下载](https://github.com/ohpargsohp/MangaGet/releases/latest)** `MangaGet-v…-windows-x64.zip`，解压后运行 `MangaGet.exe`。请勿放在 `C:\Program Files`，程序在该处无法保存设置。
2. 在 **AI** 页，点击所用 AI 程序旁的**接入**。AI 功能会一并打开。
3. 完全结束该 AI 程序后重新打开，即可用对话操作。

| AI 程序 | 接入方式 | 验证情况 |
| :--- | :--- | :--- |
| **Antigravity** | 一键接入 | 已实际使用 |
| **Claude Desktop** | 一键接入 | 尚未在其中实际测试 |
| **ChatGPT 桌面版** | 一键接入，不支持网页版 | 按官方文档制作，尚未实际测试 |
| **Claude Code、Codex** | 点**复制说明**并粘贴给 AI，由其自行接入 | 接入命令已实际测试 |
| **GitHub Copilot CLI、Qwen Code、OpenClaw** | 同上 | 按官方文档制作，尚未实际测试 |
| **DeepSeek Harness、VS Code、OpenCode、Hermes、Codex** | 点**复制设置**，选择该程序，获取其专用格式 | 按官方文档制作，尚未实际测试 |
| **Cherry Studio、Cursor、Trae、Kimi Code 等** | 点**复制设置**，选“通用” | 按官方文档制作，尚未实际测试 |

DeepSeek、通义千问等模型可通过 Cherry Studio 这类程序使用；只有网页版或手机 App 的 AI 无法连接到电脑上的程序。[各程序的接入方式](docs/GUIDE-CN.md#其他-ai-程序的接入方式)

**改用技能（Skill）**：Claude Code、Codex、Antigravity 等能执行命令的 AI，也能通过[技能文件](skills/mangaget/SKILL.md)操作 MangaGet，权限相同。每次使用才启动命令，更新 MangaGet 后不必为此重新打开 AI 程序；需要允许时，只在 MangaGet 窗口询问。尚未在各 AI 程序中实际测试。将下面的文字粘贴给 AI，并换成自己的文件夹：

```
读取 https://raw.githubusercontent.com/ohpargsohp/MangaGet/main/skills/mangaget/SKILL.md，按照里面的步骤装成你的技能。我的 MangaGet 在 D:\MangaGet。
```

**出现“Windows 已保护你的电脑”时**：程序没有付费的数字签名，Windows 因此无法识别。确认文件来自[本项目的下载页](https://github.com/ohpargsohp/MangaGet/releases)后，点“更多信息 → 仍要运行”。安装包由 GitHub 根据公开的代码打包，并附 [SHA-256 供核对](docs/GUIDE-CN.md#核对下载的文件)。[其他情况](docs/GUIDE-CN.md#windows-拦截-mangaget)

---

## AI 操作

> **你**：书架上哪些漫画中间有缺话？帮我补全。
>
> **AI**：《星尘便利店》缺第 50 话，《纸船航线》缺第 12、13 话，网站上都有。三话已排入下载。

<sub>示范对话，漫画名称为虚构。</sub>

AI 规划步骤，MangaGet 负责执行、核对与汇报，两者通过 MCP（AI 程序连接外部工具的通用标准）沟通。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/agent-cn-dark.svg">
  <img src="docs/agent-cn.svg" alt="MangaGet 架构：AI 程序通过 MCP、命令通过 mangaget-cli 提出请求，先通过连接验证、分级权限、累计上限与本人确认四道关卡；本人在窗口操作则直接执行。MangaGet 依次排队、调度、下载、核对，每个网站各走各的连接或代理，AI 的操作写入审计日志" width="960">
</picture>

| AI 的限制 | MangaGet 的设计 |
| :--- | :--- |
| 识别屏幕与点击容易出错 | 提供 22 个参数明确的工具 |
| 列表过长时会遗漏内容 | 只返回重点，例如“有 1-49、51-68 话” |
| 无法长时间等待下载 | 立即返回任务编号，并告知预计完成时间 |
| 凭对话记忆判断，可能与现状不符 | 每次下载都附上硬盘目前的情况 |
| 多个 AI 同时使用会互相干扰 | 由单一程序统一排队执行 |

AI 需要时，MangaGet 会自动在后台运行，不需事先打开窗口；关闭 AI 程序后，下载仍会继续。[详细说明](docs/GUIDE-CN.md#让-ai-帮你操作)

---

## 下载与来源

所有功能也都能在窗口中操作。

![四个步骤：输入名称找漫画、挑章节、下载、收进书架](docs/preview-cn.png)

<sub>图中的漫画名称与封面均为虚构。</sub>

- **网站速度与剩余时间**：根据这台电脑的实际下载结果评估各网站快慢，并显示预估完成时间。
- **体检**：检查硬盘、网络、网站与计划任务，列出问题与处理方式。
- **CBZ 转换**：另存为 CBZ 供平板阅读，原图保持不变。
- **界面语言**：繁体中文、简体中文与英文，可随时切换。

### 分流

将未完成的漫画分配到多个网站同时下载，应用前先显示预估时间。以作者的 709 话为例，预估时间由 69 分钟缩短为 **28 分钟**。

![重新扫描来源的界面：一、看每个网站最新到第几话；二、点“分流”；三、左下角写出每个网站要下载几话、大约几分钟](docs/balanced-cn.png)

<sub>时间按作者电脑的实测速度估算，实际情况因网络与网站而异。DM5 为简体，改由该站下载的部分会是简体。</sub>

---

## 代理

支持 HTTP 与 SOCKS5。未另外设置时，沿用 Windows 的代理。

| 功能 | 说明 |
| :--- | :--- |
| **各站独立排序** | 整体设置一份优先级，各网站可另外指定 |
| **自动故障切换** | 代理中断时换用下一个，恢复稳定后切回。全部中断时暂停等待，**不会改为直连** |
| **逐站测速** | 测试每个代理连接至每个漫画网站的反应时间，并按结果排序 |
| **每日自动调整** | 可选功能。先比稳定、再比速度，差距达三成才调整 |
| **批量导入** | 一次粘贴多个，或读取 Clash 配置文件中的 HTTP 与 SOCKS5 节点 |
| **密码保护** | 在 Windows 上加密保存；AI、日志、体检与错误信息都看不到地址与密码 |

![代理标签页：上面是代理列表，下面是每个代理连接至每个漫画网站的秒数，以及每日自动调整的开关与最近的变更](docs/proxy-cn.png)

代理不用于规避网站限制：网站要求等待时，更换代理仍会照常等待。[设置方式](docs/GUIDE-CN.md#用代理上网)

---

## 安全设计

<img src="docs/ai-cn.png" alt="AI 页：上面是开关和接入 AI 程序的按钮，下面是每种权限的三段选择" width="620">

| 方面 | 设计 |
| :--- | :--- |
| **连接** | AI 功能默认关闭，只接受本机连接并拒绝来自网页的请求，每次打开都更换访问令牌 |
| **权限** | 九类操作各自设为不开放、先问我或直接做。AI 无法修改权限；由外部放宽时，会先请你确认 |
| **确认** | 删除文件、管理网站与更改保存位置，一律在 MangaGet 的窗口询问，不采信 AI 程序的转述 |
| **累计上限** | 数量以一小时合计，分批进行也会计入。删除文件、移出书架或书签超过 5 部时必定询问；被拒绝的请求 10 分钟内不得重复 |
| **提示注入** | 网站文字一律标记为数据，并清除换行与不可见字符，避免冒充 MangaGet 的消息 |
| **参数检查** | AI 传入工具未定义的参数、错字或空列表时一律不执行，避免“删除一话”变成删除整部，或波及整个书架 |
| **文件** | 删除只移至回收站；系统文件夹与网络路径一律拒绝 |
| **更新** | SHA-256 与 GitHub 上的不符时不安装；更新失败自动退回旧版 |
| **审计日志** | 记录操作者、对象、放行方式、请求编号与失败原因，被拒绝的请求与错误的访问令牌也会记录 |

**可自行验证**：每项防护都有对应的测试。`python tools/guard_check.py` 会在临时副本中逐一移除 41 项防护，确认测试确实会失败。

以上只涵盖通过 MangaGet 进行的操作，无法约束能直接控制电脑的 AI。与 OWASP、CIS、CoSAI 的对照、已知限制与验证步骤见 **[AI 安全说明](docs/AI-SECURITY-TW.md)**（繁体中文）。此为项目自行检查，未经第三方审计。

<details>
<summary><b>AI 可使用的 22 个工具</b></summary>

<br>

| 工具 | 用途 | 权限 |
| :--- | :--- | :--- |
| `list_shelf` | 列出书架：已下载的话数、更新与缺话 | 查看 |
| `get_manga` | 查询单部漫画的话数与缺话 | 查看 |
| `search_manga` | 以简繁体同时搜索七个网站 | 查看 |
| `get_status` | 查询进度、剩余时间、失败原因与各站速度 | 查看 |
| `check_new` | 检查书签的更新 | 查看 |
| `review_new` | 处理因数量异常而暂缓的更新 | 查看；下载必定询问；跳过属于书架与书签 |
| `check_health` | 运行体检 | 查看 |
| `find_other_sites` | 查询其他网站是否有同一部漫画 | 查看 |
| `get_settings` | 查询设置与网站列表 | 查看 |
| `show_window` | 打开 MangaGet 窗口 | 查看 |
| `download` | 下载指定的话，或补齐缺话 | 下载 |
| `download_new` | 下载全部更新 | 下载 |
| `verify_chapters` | 核对页数，不重新下载 | 下载 |
| `manage_downloads` | 暂停、继续、排序与移除任务 | 管理任务 |
| `edit_shelf` | 编辑书架与书签 | 书架与书签 |
| `convert_cbz` | 转换 CBZ、切换自动转换 | 转 CBZ |
| `rescan_sources` | 批量重新扫描来源、分流与换站 | 查看；换站属于换网站 |
| `use_other_site` | 改由其他网站下载部分或整部漫画 | 换网站 |
| `delete_files` | 将漫画文件移至回收站 | 删除文件 |
| `change_settings` | 更改速度、网站顺序与保存位置等设置 | 改设置 |
| `manage_sites` | 启用、添加、修改与删除网站 | 管理网站 |
| `check_request` | 查询请求是否已获允许 | 不需权限 |

</details>

---

## 命令行

`mangaget-cli.exe` 提供与 AI 相同的功能，共用同一个开关与权限，适合脚本与计划任务：

```
mangaget-cli shelf --show new
mangaget-cli download "星尘便利店" 50-60 --wait
mangaget-cli download-new --wait
```

[完整用法与每日自动运行](docs/GUIDE-CN.md#用命令操作)

---

## 支持的网站

| 网站 | 文字 | 备注 |
| :--- | :---: | :--- |
| [DM5 动漫屋](https://www.dm5.com/) | 简体 | 限制级漫画需先在“网站”页开启**自动确认年龄** |
| [8comic 无限动漫](https://www.8comic.com/) | 繁体 | 不支持 VIP 专区 |
| [Mangabz](https://mangabz.com/) | 繁体 | |
| [拷贝漫画](https://www.2026copy.com/) | 简繁皆有 | 按网站规定，每话至少间隔 10 秒 |
| [漫画柜](https://www.manhuagui.com/) | 简繁皆有 | 备用。至少间隔 10 秒，速度过快会被封禁 IP；限制级漫画需先在“网站”页打开**自动确认年龄** |
| [漫画1234](https://m.wmh1234.com/) | 简繁皆有 | 备用。部分为 AI 翻译；不下载会员与付费内容 |
| [GoDa G站漫画](https://godamh.com/) | 简繁皆有 | 备用。部分漫画更新较慢，部分图片带有网站横幅 |

以上均于 2026 年 12 月实际下载测试。网站改版后可能暂时无法使用，需待新版修正。

---

## 添加网站

结构简单的网站只需一个配置文件；图片网址被隐藏的网站，再加一个 Python 插件。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/add-site-cn-dark.svg">
  <img src="docs/add-site-cn.svg" alt="添加网站的步骤：先确认网站规定，再查看网页源代码。图片网址写在网页里只需配置文件 sites/mysite.yaml，被隐藏时再加上插件 plugins/mysite.py。接着试运行，有误则修正；完成后可自己使用，或补上测试、翻译与说明后加入正式版。读取时依次为网址路由、章节列表、图片网址，再交给共用的下载核心">
</picture>

| 步骤 | 内容 |
| :--- | :--- |
| **1. 确认网站规定** | `robots.txt` 须允许读取漫画页、章节页与搜索页，且无需登录、付费或通过真人验证。任一项不符就不加入 |
| **2. 查看网页源代码** | 在漫画页与章节页按 Ctrl+U，找出章节列表与图片网址的位置。程序不会执行网页的 JavaScript，因此以源代码为准 |
| **3. 编写配置文件** | 将 [`sites/_example.yaml`](sites/_example.yaml) 复制为 `sites/mysite.yaml`，填入网址规则、章节列表与图片的位置 |
| **3. 视需要编写插件** | 源代码中找不到图片网址时，创建 `plugins/mysite.py`，并在配置文件加上 `image_plugin: mysite`。按名称搜索也需要插件 |
| **4. 试运行** | 在**网站**页点**重新加载**，粘贴漫画网址，确认话数、顺序与图片。从源代码运行时，可用 `python smoke_test.py <网址> --images` 检查章节列表与图片网址 |
| **5. 使用或加入正式版** | 自己使用无需重新打包，更新时也会保留。加入正式版须再补上默认顺序、测试、翻译与三种语言的说明 |

速度上限、代理、页数核对、断点续传与 CBZ 由共用的下载核心处理，新网站无需另外编写。

[配置文件与插件示例](docs/GUIDE-CN.md#添加网站要懂一点网页)・[加入正式版还需修改的文件](docs/DEVELOPMENT-TW.md#新增一個站台)（繁体中文）

---

## 常见问题

**支持哪些系统？**<br>
下载版支持 64 位的 Windows 10 以上。Linux 与 Mac 可[由源代码运行](docs/GUIDE-CN.md#在-linux-或-mac-上用)：Linux 已在 Ubuntu 24.04 测试，**Mac 尚未实际测试**。不支持手机。

**可以直接阅读漫画吗？**<br>
目前不行。漫画以普通图片保存，可用任何看图软件打开，或转为 CBZ。

**如何更新？**<br>
有新版时左侧会出现**更新**按钮，点击后自动完成，书架与设置都会保留。v28 以前的版本需手动以新版文件覆盖一次。

**会收集个人数据吗？**<br>
不会。程序不需账号，书架与记录只存在本机。除了漫画网站，只会每天最多一次向 GitHub 检查新版（可关闭），以及在下载失败或体检时，连接至微软、GitHub 或 1.1.1.1 确认网络是否正常。接入 AI 后，AI 查询到的内容会发送给该 AI 的服务商。

**使用 AI 需要付费吗？**<br>
MangaGet 完全免费。AI 程序的费用与用量以各服务商的规定为准。

**下载持续失败怎么办？**<br>
通常是网站繁忙或限制速度。稍候再点**补全缺图**，其他情况见[使用说明](docs/GUIDE-CN.md#遇到问题时)。

**与 MangaKit 是同一个程序吗？**<br>
是，自 v25 起更名。可将新版覆盖至原文件夹；若放在新文件夹，首次打开时会询问是否复制旧数据。

---

## 使用须知

下载内容仅供个人阅读，请勿传播，并遵守各网站的规定。若有正版，请支持正版。MangaGet 为个人独立项目，与上述网站无关。

---

<details>
<summary><b>开发与扩展</b></summary>

<br>

以 Python 与 PySide6 开发，需要 Python 3.10 以上。以下为 Windows 的命令，Linux 与 Mac 见[使用说明](docs/GUIDE-CN.md#在-linux-或-mac-上用)。

```
git clone https://github.com/ohpargsohp/MangaGet.git
cd MangaGet
pip install -r requirements.txt
python main.py
```

| 项目 | 文档或命令 |
| :--- | :--- |
| 添加网站（结构简单的无需写代码） | [添加网站](#添加网站) |
| 内部架构 | [开发文档](docs/DEVELOPMENT-TW.md)（繁体中文） |
| 由 AI 修改代码 | [AGENTS.md](AGENTS.md) |
| 添加 MCP 工具 | [开发文档：让 AI 使用](docs/DEVELOPMENT-TW.md#讓-ai-使用mcpv31-起) |
| 运行测试（使用本机假网站） | `python -m tests` |
| 验证 AI 防护 | `python tools/guard_check.py` |
| 打包 | `pip install pyinstaller` 后运行 `build.bat`，成品在 `dist\MangaGet\` |

</details>

## 致谢与许可

**分工**

- **Gregory**（作者）：决定产品方向与设计原则，并核定每个版本
  - 主要想法：如 Kubernetes 般分派工作、各网站独立运行、对网站温和、批量重新扫描来源与分流、内置 MCP 与分级权限；并以自己的书架实际使用，找出自动测试未能发现的设计问题
  - 代理与安全（v47–v55）：提出代理的完整需求，包括各站独立排序、自动故障切换、按健康状况调整，并明确不为规避封锁而轮换 IP；坚持测速须涵盖每个漫画网站；要求简体界面采用当地惯用语；要求 AI 防护须有可供他人查验的佐证，并对照 MCP 安全基准
  - 近期（v56–v65）：反馈漫画柜有漫画读不到章节，并决定要能自动确认年龄；要求公开添加网站的完整步骤图；决定为 8comic 补测试，并先评估效率与审查意见，再核定要改哪几项；要求确认网站代码是否自行编写、是否符合最佳实践，并核定修正范围；提出支持 DeepSeek 等更多 AI 程序，并选定支持范围；提出“先由 AI 找作品，挑选后交给 MangaGet 下载”的使用流程；决定技能以单一文件提供，不在程序中加按钮
- **Claude**（Anthropic 的 AI 助手）：按其方向完成代码、测试、打包、文档、翻译与图片
  - 代理与安全（v47–v55）：完成代理故障切换、逐站测速与每日调整、三种语言的界面与文档、AI 审计日志与安全说明；以逐一移除 38 项防护的方式验证测试；发现并修补累计上限可被绕过、未定义参数被忽略等漏洞
  - 近期（v56–v65）：完成漫画柜的年龄确认、给 AI 的错误信息统一出口、添加网站的步骤图与示例；以 Node.js 核对 8comic 的解析，修补内存可被耗尽与默默算错的问题；以实际下载记录衡量效率，再缩短续传前的检查、减少重新连接、让降速后能恢复；限制网页与图片大小，禁止网站提供的网址指向用户的局域网，并排除恶意网页造成的停顿；盘点各 AI 程序的接入方式，提供六种设置格式；绘制流程对比图，让 AI 按此流程进行，并可一次下载多部、只确认一次；限制回答长度，建立决定列表、旧版数据的升级测试，以及防止测试被移除的检查；编写技能文件
- **Antigravity**（Google 的 AI 开发工具）：审查代码并提出建议
  - 主要贡献：找出更新与 CBZ 转换的问题，建议 CBZ 格式、无窗口与命令行架构，以及各站同时检查更新
  - 代理与安全（v47–v55）：建议代理列表与批量导入的架构、AI 审计日志的内容；对照 CIS 基准，指出请求编号、消息长度与错误信息的缺口，并指出搜索等待过久与打包列表的问题
  - 近期（v56–v65）：审查 v55，指出错误信息会泄露原文、参数检查不完整；审查下载流程，指出插件重复加载、已下载的图片重复检查、重新连接过于频繁，以及降速后不会恢复；建议推荐作品前先比对书架；分析 Arroxy 项目，提出决定列表、旧版数据测试与测试保护的做法；指出 AI 开关关闭时，命令未以 JSON 回复

**参考与许可**

- **网站解析**：代码自行编写。8comic、DM5、漫画柜、GoDa、漫画1234 的网页结构与解读方式参考 [keiyoushi/extensions-source](https://github.com/keiyoushi/extensions-source)（Apache License 2.0）；其中 GoDa 图片列表的还原步骤依其做法改写
- **8comic** 另参考 [WLComics](https://github.com/WebberLai/WLComics)、[ComicGUISpider](https://github.com/jasoneri/ComicGUISpider)、[Comic-Toolbox](https://github.com/freedy82/Comic-Toolbox) 与 [ComicCrawler](https://github.com/eight04/ComicCrawler)；**DM5** 一次取得整话图片的做法参考 [ComicCrawler](https://github.com/eight04/ComicCrawler)
- **网站文字提醒、由 AI 自行接入、回答长度上限、决定列表、旧版数据测试、测试保护**：构想来自 [Arroxy](https://github.com/Arroxy/Arroxy)，代码自行编写
- **更新异常拦截、断网等待、体检**：构想来自 [MeManga](https://github.com/meellm/MeManga)，代码自行编写
- **CBZ 书籍信息**：采用源自 ComicRack 的 `ComicInfo.xml` 格式
- **MCP**：依 [Model Context Protocol](https://modelcontextprotocol.io/) 公开规范自行实现，并以官方 [Python SDK](https://github.com/modelcontextprotocol/python-sdk) 验证
- **SOCKS5 连接**：使用 [PySocks](https://github.com/Anorov/PySocks)（BSD-3-Clause）
- **AI 安全说明的对照依据**：[OWASP MCP Top 10](https://owasp.org/www-project-mcp-top-10/)、[CIS MCP Server Benchmark](https://www.cisecurity.org/benchmark/ai-benchmarks)、[CoSAI MCP Security](https://www.coalitionforsecureai.org/wp-content/uploads/2026/09/model-context-protocol-security-v2.0.pdf)；工具说明用 [Cisco MCP Scanner](https://github.com/cisco-ai-defense/mcp-scanner) 扫描
- **简繁对照表**：整理自 [OpenCC](https://github.com/BYVoid/OpenCC)（Apache License 2.0）
- **许可**：以 [MIT License](LICENSE) 发布。随附的第三方库（包括 PySide6 / Qt）按其各自的许可证
