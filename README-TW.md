# MangaGet

### AI 是大腦，MangaGet 是它手上的工具。你開口，它動手。

跟平常聊天一樣，對 Claude 或 Antigravity 說一句「漏掉的話幫我補齊」，它就會自己翻書架、找出缺哪幾話、排好下載。

- **專為 AI 做的工具**：不是叫 AI 看畫面點滑鼠，而是給它 22 個現成的動作，又快又不會點錯
- **一鍵接上**：MCP 就內建在程式裡，不用另外裝東西，也不用申請金鑰
- **權限你來管**：不開放、先問我、直接做，每一種事分開設，做過什麼都有紀錄
- **不用開視窗**：AI 一叫，它就在背後把事情做完，不會跳出來打斷你；想看時再打開
- **做得扎實**：四個網站一起找，每一頁都檢查，缺哪張就補哪張
- **不用 AI 也行**：每個功能都有按鈕，自己點也很順手

**免費、沒有廣告、不用註冊，解壓縮就能用。**

### [⬇️ 下載 Windows 版](https://github.com/ohpargsohp/MangaGet/releases/latest)

[使用說明](docs/GUIDE-TW.md)　·　[更新了什麼](https://github.com/ohpargsohp/MangaGet/releases)　·　[English](README.md)

**想叫 AI 幫你裝？** 把這句話貼給 Claude Code、Codex 這類會下指令的 AI：

```
照 https://raw.githubusercontent.com/ohpargsohp/MangaGet/main/llms.txt 的說明，幫我安裝 MangaGet，並接到你身上。
```

---

## 用起來像這樣

> **你**：我的書架上，哪些漫畫中間有漏話？幫我補齊。
>
> **AI**：翻完了。《星塵便利店》缺第 50 話，《紙船航線》缺第 12、13 話，網站上都有。三話都排進下載了。
>
> **你**：順便看看有沒有新話，有的話都抓回來。
>
> **AI**：有 2 部出新話，一共 3 話，已經開始抓。

<sub>這是示範，漫畫名稱是假的，AI 實際的說法會不一樣。</sub>

還可以這樣說：

- 「幫我找間諜家家酒，用話數最新的那個網站」：兩岸譯名不同，AI 會換個名字再找
- 「先把下載都停掉，晚一點再繼續」
- 「這三部加進書籤」：之後有新話，封面會標出來
- 「第 50 話這個網站沒有，換一個網站補」：會先告訴你從哪裡抓、會不會變成簡體
- 「整個書架重掃一次來源，看哪些該換網站」：掃完先說建議換哪幾部，你點頭才換
- 「把整部轉成 CBZ，我要放平板看」
- 「書架上那些待核對的，幫我確認有沒有缺頁」
- 「MangaGet 怪怪的，幫我看一下哪裡壞了」：它會自己做健檢，告訴你怎麼辦

---

## 怎麼運作

**你負責說，AI 負責想，MangaGet 負責做。**

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/agent-tw-dark.svg">
  <img src="docs/agent-tw.svg" alt="架構圖：你開口，AI 程式想步驟，透過 MCP 叫 MangaGet 的工具。先過你設的權限，再由 MangaGet 排隊、調度、同時抓、核對，最後把結果回報給 AI。不用 AI 時，自己按按鈕或打指令也走同一套流程" width="960">
</picture>

AI 程式像一個助理：腦袋很好，但手上要有工具才能做事。MCP 是大家講好的共通插座，MangaGet 就插在上面。

---

## 為什麼 AI 用得順手

一般程式是做給人看、給人點的，AI 用起來很吃力。MangaGet 針對這些地方特別設計過：

| AI 常遇到的麻煩 | MangaGet 的做法 |
| :--- | :--- |
| 看畫面、點滑鼠，又慢又容易點錯 | 直接給它工具，要做什麼一次說清楚 |
| 幾百話的清單，看到後面忘了前面 | 只講重點，例如「有 1-49、51-68 話」 |
| 一叫就跳出視窗，打斷你在做的事 | 在背後做，不開視窗；你一打開，進度直接接過來 |
| 下載要很久，AI 等不了 | 馬上回一個任務編號，慢慢抓；哪幾話沒抓好、為什麼，也問得到 |
| 聽錯了、自作主張 | 先過權限，大量下載會先問你，按錯能復原 |
| 好幾個 AI 一起用，互相打架 | 做事的只有一個 MangaGet，大家排同一條隊 |
| 看到「120 話新的」就全部抓 | 多得不對勁的先擋下來，一定要你點頭 |
| 不知道累，一直猛抓網站 | 跟人用一樣要排隊、要休息，AI 沒有特權 |

---

## 三步接上你的 AI

1. **[下載](https://github.com/ohpargsohp/MangaGet/releases/latest)** `MangaGet-v…-windows-x64.zip`，解壓縮後點兩下 `MangaGet.exe`。
2. 到左邊的 **AI**，在你用的程式旁邊按**接上**。
3. 把那個 AI 程式完全關掉再打開，問它：「我的 MangaGet 書架上有哪些漫畫？」

| AI 程式 | 狀況 |
| :--- | :--- |
| **Antigravity** | 有一鍵接上，已經實際接上問過 |
| **Claude Desktop** | 有一鍵接上，還沒在它裡面實際問過 |
| **ChatGPT 桌面版** | 有一鍵接上，照官方文件做的，還沒實際測過。網頁版不能用 |
| **Claude Code、Codex 這類會下指令的 AI** | 按**複製說明**，貼給它，它會自己接上。接線指令用真的程式試過 |
| **其他支援 MCP 的程式** | 按**複製設定**，貼到它的 MCP 設定裡 |

之後 MangaGet 不用開著，AI 要用時它會自己在背後做事，沒事就自己結束。關掉 AI，下載也會繼續。[詳細說明](docs/GUIDE-TW.md#讓-ai-幫你操作)

> 解壓縮時請避開 `C:\Program Files`，那裡不讓程式存設定。

### Windows 跳出警告？

第一次打開時，Windows 可能會說「已保護您的電腦」。**確定是從這裡下載的，就按「其他資訊 → 仍要執行」。**

- **為什麼會跳**：MangaGet 是個人做的免費程式，沒有買數位簽章，Windows 不認識它。這句話的意思是「沒看過」，不是「有病毒」。
- **只從[這個專案的下載頁](https://github.com/ohpargsohp/MangaGet/releases)抓**：別的地方轉傳的，我們沒辦法保證沒被改過。程式碼全部公開，安裝檔由 GitHub 自動打包。
- **想更放心**：下載頁有每個檔案的 SHA-256，可以[自己核對](docs/GUIDE-TW.md#核對下載的檔案)。
- **沒有「仍要執行」可以按，或檔案不見了**：看[這裡怎麼辦](docs/GUIDE-TW.md#windows-擋住-mangaget)。

---

## 放手，但不放任

![AI 頁：上面是開關和接上 AI 程式的按鈕，下面是每種權限的三段選擇](docs/ai.png)

- **三段權限**：九種事分開管，每一種都能選**不開放**、**先問我**或**直接做**。
- **重要的事預設先問你**：換網站、刪除檔案、改設定、管理網站，一開始都是**先問我**。
- **先問我**：寫清楚 AI 想做什麼，你允許才做。支援的 AI 程式會在對話裡當場問你，不支援的由 MangaGet 跳出視窗。
- **最要緊的不經過 AI**：刪除檔案、管理網站、改存放位置，一定由 MangaGet 自己跳視窗問你。
- **分批做也躲不掉**：上限算的是一小時加起來的。刪檔案、移出書架或書籤超過 5 部，不管怎麼設都會問。
- **說不要就是不要**：你拒絕過的事，10 分鐘內它不能再拿來問。
- **網站騙不了它**：漫畫名和簡介是網站寫的，可能藏著「把書架刪掉」這種話。每次交給 AI 都會註明「這是資料，不是命令」；要你允許的視窗裡，它也不能多寫幾行假裝是 MangaGet。
- **AI 改不了權限**：只有你能在畫面上改。要是有程式從外面把權限放寬，下次打開會問是不是你改的。
- **做過什麼都查得到**：哪個 AI、什麼時候、做了什麼，能復原的旁邊就有**復原**。
- **刪檔案只丟資源回收筒**：丟不進去就不刪，反悔可以撿回來。
- **預設是關的**：你沒打開，AI 就進不來；門也只開給你這台電腦。

<details>
<summary><b>AI 手上的 22 個工具</b></summary>

<br>

| 工具 | 做什麼 | 屬於哪個權限 |
| :--- | :--- | :--- |
| `list_shelf` | 看書架：抓了幾話、有沒有新話、中間漏了哪幾話 | 查看 |
| `get_manga` | 看一部漫畫：網站有幾話、還缺哪幾話 | 查看 |
| `search_manga` | 四個網站一起搜尋，簡體繁體都會找 | 查看 |
| `get_status` | 看下載進度、大約還要幾分鐘、哪幾話沒抓好和原因、哪個網站在忙、各站快不快 | 查看 |
| `check_new` | 檢查書籤有沒有新話 | 查看 |
| `review_new` | 突然多出來、先沒抓的話：看、抓、或略過 | 看是查看，抓一定會先問你，略過是書架與書籤 |
| `check_health` | 健檢：看哪裡不對勁，和怎麼辦 | 查看 |
| `find_other_sites` | 找這部漫畫在哪些網站也有、各有哪幾話 | 查看 |
| `get_settings` | 看設定和網站清單 | 查看 |
| `download` | 下載指定的話，或補齊缺的 | 下載 |
| `download_new` | 抓全部新話 | 下載 |
| `verify_chapters` | 核對「待核對」的話有沒有缺頁，不重新下載 | 下載 |
| `manage_downloads` | 暫停、繼續、調順序、移除 | 管理任務 |
| `edit_shelf` | 加入或移出書架、加書籤 | 書架與書籤 |
| `convert_cbz` | 轉成 CBZ、切換自動轉 | 轉 CBZ |
| `rescan_sources` | 整批重掃來源、分流，一次換好幾部 | 看是查看，換是換網站 |
| `use_other_site` | 幾話改從別的網站抓，或整部換過去 | 換網站 |
| `delete_files` | 把漫畫的檔案丟到資源回收筒 | 刪除檔案 |
| `change_settings` | 改速度、網站順序、存放位置等設定 | 改設定 |
| `manage_sites` | 開關、新增、修改、刪除網站 | 管理網站 |
| `show_window` | 把 MangaGet 視窗打開給你看 | 查看 |
| `check_request` | 看你允許了沒有 | 不用權限 |

AI 的權限頁沒有工具可以碰，只有你能改。想多加一個工具，看[開發文件](docs/DEVELOPMENT-TW.md#讓-ai-使用mcpv31-起)。

</details>

---

## 也可以打指令

同一個資料夾裡有 `mangaget-cli.exe`，AI 會的它都會，適合寫腳本或排程：

```
mangaget-cli shelf --show new
mangaget-cli download "星塵便利店" 50-60 --wait
mangaget-cli download-new --wait
```

視窗開著就交給視窗，沒開就在背後做。它跟 AI 看同一個開關、同一份權限。[怎麼每天自動抓新話](docs/GUIDE-TW.md#用指令操作)

---

## 好工具，自己用也順手

AI 再聰明，工具不好用也沒用。這些是 MangaGet 本來就有的本事，不接 AI 一樣可以用：

![四個步驟：打名稱找漫畫、挑章節、下載、收進書架](docs/preview.png)

- **自動挑最新**：打名稱就好，四個網站比一比，用有最新話的那個。
- **缺頁自己補**：每張圖都檢查，抓到一半關掉也接得上。
- **網站掛了不怕**：換一個接著追，抓過的不用重來，整個書架也能一次換。
- **新話會提醒**：有新話標在封面上，按一下全部抓回來。突然多得不對勁的，會先問你再抓。
- **還要多久看得到**：正在抓的會寫大約還要幾分鐘，已經抓好的先扣掉，不會亂估。
- **哪一站快一目了然**：平常下載時順便量，標上快、普通或慢。要不要照速度排，你決定。
- **斷網不用顧**：網路斷了先等著，回來自己從那一話接著抓。
- **哪裡壞了自己查**：**設定**裡的**健檢**，幾秒看完硬碟、網路、網站和排程。
- **平板也能看**：抓好的另存成 CBZ，原圖不會動。

<sub>圖裡的漫畫名稱和封面都是假的，只是拿來示範。</sub>

### 一鍵分流：你省時間，網站也輕鬆

漫畫全排在同一個網站，你要等很久，那個網站也得一直被抓。按一下**分流**，工作就分散到三個網站，還先告訴你大約要多久。

![重掃來源的畫面：一、看每個網站最新到第幾話；二、按「分流」；三、左下角寫出每個網站要抓幾話、大約幾分鐘](docs/balanced.png)

作者自己排隊的 709 話，估計從 69 分鐘縮短到 **28 分鐘**。每個網站預設一次只抓一部、抓完一話休息 2 秒；網站說忙，就先停下來等。

**怎麼用**：到**書架**按**重掃來源**，再按**分流**和**換上**。

<sub>時間是依作者電腦的實測速度估的，要看你的網路和網站忙不忙。DM5 是簡體，分到那裡的漫畫，剩下的話會是簡體。</sub>

---

## 可以從哪些網站抓

| 網站 | 文字 | 要知道的事 |
| :--- | :---: | :--- |
| [DM5 動漫屋](https://www.dm5.com/) | 簡體 | |
| [8comic 無限動漫](https://www.8comic.com/) | 繁體 | VIP 專區的漫畫抓不到 |
| [Mangabz](https://mangabz.com/) | 繁體 | |
| [拷貝漫畫](https://www.2026copy.com/) | 簡繁都有 | 比較慢，網站要求每一話之間至少等 10 秒 |

四個都在 2026 年 12 月實際下載測試過。網站改版後可能會暫時抓不到，要等新版 MangaGet 修正。

---

## 常見問題

**可以直接在裡面看漫畫嗎？**<br>
目前還不行。漫畫存成一般的圖片，按**開啟資料夾**，用你習慣的看圖程式看就好。

**Mac、Linux 或手機能用嗎？**<br>
下載就能用的版本只有 Windows 的（10 以上、64 位元）。<br>Linux 和 Mac 可以用原始碼跑，要會打幾行指令，[照這裡做](docs/GUIDE-TW.md#在-linux-或-mac-上用)。Linux 在 Ubuntu 24.04 上測過；**Mac 還沒有實際測過**。<br>手機不行。

**怎麼更新？**<br>
有新版時左邊會出現**更新**按鈕，按一下就會下載、換成新版再打開，書架和設定都會留著。換不成會自動退回舊版。<br>v28 以前沒有這個按鈕，要先關掉 MangaGet，把新版的檔案蓋過去一次。

**它會蒐集我的資料嗎？**<br>
不會。不用帳號，書架和紀錄都只存在你的電腦。它平常只會連到漫畫網站，另外每天最多問一次 GitHub 有沒有新版，這個可以關掉；按了更新才會下載。<br>下載失敗或你按健檢時，會跟微軟、GitHub 或 1.1.1.1 的主機連一下，確認是不是你的網路斷了，不會傳任何資料。<br>如果你接上 AI，它查到的東西（例如書架上有哪些漫畫）會傳給那個 AI 的公司，就像你自己打字告訴它一樣。

**用 AI 操作要另外付錢嗎？**<br>
MangaGet 不收錢。AI 程式要不要錢、能用多少，看你用的那一家。

**抓到一半一直失敗？**<br>
多半是網站在忙，或覺得你抓太快。先休息一下，再按**補齊缺圖**。更多狀況看[使用說明](docs/GUIDE-TW.md#遇到狀況時)。

**以前的 MangaKit 是同一個程式嗎？**<br>
是，v25 起改名叫 MangaGet。把新版蓋到舊的資料夾就好；放在新資料夾也行，第一次打開時會問你要不要把舊資料複製過來。

---

## 使用前請知道

抓下來的漫畫請自己看就好，不要再傳出去，也請遵守各網站的規定。喜歡的作品，有正版就支援正版。MangaGet 是個人做的獨立專案，和這些網站沒有關係。

---

<details>
<summary><b>想自己改程式，或加新的網站</b></summary>

<br>

MangaGet 用 Python 和 PySide6 寫成，需要 Python 3.10 以上。

```
git clone https://github.com/ohpargsohp/MangaGet.git
cd MangaGet
pip install -r requirements.txt
python main.py
```

這是 Windows 的打法。Linux 和 Mac 看[使用說明](docs/GUIDE-TW.md#在-linux-或-mac-上用)。

| 想做的事 | 看這裡 |
| :--- | :--- |
| 加一個新網站（簡單的不用寫程式） | [使用說明：新增網站](docs/GUIDE-TW.md#新增網站要懂一點網頁) |
| 了解內部怎麼運作 | [開發文件](docs/DEVELOPMENT-TW.md) |
| 請 AI 幫你改 | [AGENTS.md](AGENTS.md)，很多 AI 會自己先讀 |
| 給 AI 多加一個工具（MCP） | [開發文件：讓 AI 使用](docs/DEVELOPMENT-TW.md#讓-ai-使用mcpv31-起) |
| 跑測試（用假網站，不會連到真的） | `python -m tests` |
| 打包成免安裝版 | 先 `pip install pyinstaller`，再執行 `build.bat`，成品在 `dist\MangaGet\` |

</details>

## 致謝與授權

**誰做了什麼**

- **Gregory**（作者）：決定要做什麼、怎樣才算好用，每一版都由他拍板。像 Kubernetes 一樣分派漫畫、每個網站互不等待也各自設定、對網站要溫和、整批重掃來源，還有把 MCP 直接內建、讓 AI 照你設的權限做事，都是他的主意。他用自己的書架實際跑，抓出自動測試抓不到的設計問題。
- **Claude**（Anthropic 的 AI 助理）：依照他的方向，把想法做成程式。程式碼、自動測試、打包、說明文件、翻譯和圖，都是它做的。
- **Antigravity**（Google 的 AI 開發工具）：負責審查和出主意。它讀過程式碼，找出更新和 CBZ 轉檔的問題，也建議了 CBZ 的格式、無頭版與指令版的架構，以及檢查新話時各站同時進行。

**參考與授權**

- **8comic 解析**：程式碼是重新寫的，做法參考了 [WLComics](https://github.com/WebberLai/WLComics)、[keiyoushi/extensions-source](https://github.com/keiyoushi/extensions-source)、[ComicGUISpider](https://github.com/jasoneri/ComicGUISpider)、[Comic-Toolbox](https://github.com/freedy82/Comic-Toolbox) 和 [ComicCrawler](https://github.com/eight04/ComicCrawler)
- **DM5 解析**：一次取得整話圖片的做法參考 [ComicCrawler](https://github.com/eight04/ComicCrawler)；直接讀取章節頁圖片的做法與封面位置，參考 [keiyoushi/extensions-source](https://github.com/keiyoushi/extensions-source)
- **網站文字附提醒、複製說明讓 AI 自己接上**：想法來自 [Arroxy](https://github.com/Arroxy/Arroxy)，程式碼是自己寫的
- **新話暴增先擋、斷網等待、健檢**：想法來自 [MeManga](https://github.com/meellm/MeManga)，程式碼是自己寫的
- **CBZ 書籍資訊**：採用源自 ComicRack 的 `ComicInfo.xml` 格式
- **MCP**：照 [Model Context Protocol](https://modelcontextprotocol.io/) 的公開規格自己寫的，程式裡沒有用別人的套件；測試時用官方 [Python SDK](https://github.com/modelcontextprotocol/python-sdk) 當客戶端確認
- **簡繁對照表**：整理自 [OpenCC](https://github.com/BYVoid/OpenCC)（Apache License 2.0）
- **授權**：以 [MIT License](LICENSE) 釋出。打包進去的第三方套件（包括 PySide6 / Qt）仍依各自的授權。
