# MangaGet

*Vibe coded. Vibe used. Human approved.*

**Windows 漫畫下載器，可由 AI 直接操作。**

支援 DM5、8comic、Mangabz、拷貝漫畫、漫畫櫃、漫畫1234、GoDa，涵蓋搜尋、下載、補缺與新話追蹤。可自行操作，也可交給 Claude、Antigravity 等支援 MCP 的 AI 程式。

### [⬇️ 下載 Windows 版](https://github.com/ohpargsohp/MangaGet/releases/latest)

免費、無廣告、免註冊，解壓縮即可使用。

[使用說明](docs/GUIDE-TW.md)　·　[更新紀錄](https://github.com/ohpargsohp/MangaGet/releases)　·　[简体中文](README-CN.md)　·　[English](README.md)

| 特色 | 說明 |
| :--- | :--- |
| **AI 操作** | 內建 MCP 與 22 個工具，一鍵接上，不需金鑰 |
| **權限控管** | 九類操作可分別設為不開放、先問我或直接做，並保留紀錄 |
| **七站搜尋** | 同時搜尋七個網站，簡繁皆可，優先採用有最新話的來源 |
| **完整下載** | 逐張檢查，只補缺頁；斷網恢復後自動接續 |
| **更換來源** | 單部或整個書架皆可換站，已下載的不必重抓 |
| **新話追蹤** | 自動檢查書籤；新話數量異常時，先確認再下載 |
| **背景執行** | 由 AI 或指令啟動時不需開視窗，全部完成後跳出通知 |
| **對網站溫和** | 限制同時下載數，每話之間休息，網站忙線時自動暫停 |

**由 AI 安裝**：將下列文字貼給 Claude Code、Codex 等可執行指令的 AI。

```
照 https://raw.githubusercontent.com/ohpargsohp/MangaGet/main/llms.txt 的說明，幫我安裝 MangaGet，並接到你身上。
```

---

## 安裝與接上 AI

1. **[下載](https://github.com/ohpargsohp/MangaGet/releases/latest)** `MangaGet-v…-windows-x64.zip`，解壓縮後點兩下 `MangaGet.exe`。
2. 到左邊的 **AI**，在你用的程式旁邊按**接上**。
3. 把那個 AI 程式完全關掉再打開，問它：「我的 MangaGet 書架上有哪些漫畫？」

| AI 程式 | 狀況 |
| :--- | :--- |
| **Antigravity** | 一鍵接上，已實際使用過 |
| **Claude Desktop** | 一鍵接上，尚未在其中實際測試 |
| **ChatGPT 桌面版** | 一鍵接上，依官方文件製作，尚未實際測試；不支援網頁版 |
| **Claude Code、Codex 等可執行指令的 AI** | 按**複製說明**並貼給它，由它自行接上；接線指令已用實際程式測試 |
| **其他支援 MCP 的程式** | 按**複製設定**，貼到該程式的 MCP 設定 |

接上後不需保持 MangaGet 開啟。AI 需要時會在背景執行，閒置後自動結束；關閉 AI 程式，下載仍會繼續。[詳細說明](docs/GUIDE-TW.md#讓-ai-幫你操作)

> 請勿解壓縮到 `C:\Program Files`，程式在該處無法儲存設定。

### 出現 Windows 警告

第一次打開時，Windows 可能會說「已保護您的電腦」。**確定是從這裡下載的，就按「其他資訊 → 仍要執行」。**

- **原因**：MangaGet 是個人製作的免費程式，沒有付費的數位簽章，因此 Windows 無法辨識。這代表「沒看過」，不是「有病毒」。
- **只從[這個專案的下載頁](https://github.com/ohpargsohp/MangaGet/releases)取得**：其他地方轉傳的檔案，無法保證未經修改。程式碼全部公開，安裝檔由 GitHub 自動打包。
- **核對檔案**：下載頁列有每個檔案的 SHA-256，可以[自行核對](docs/GUIDE-TW.md#核對下載的檔案)。
- **沒有「仍要執行」，或檔案消失**：請見[處理方式](docs/GUIDE-TW.md#windows-擋住-mangaget)。

---

## 使用範例

> **你**：我的書架上，哪些漫畫中間有漏話？幫我補齊。
>
> **AI**：《星塵便利店》缺第 50 話，《紙船航線》缺第 12、13 話，網站上都有。三話都排進下載了。
>
> **你**：順便看看有沒有新話，有的話都抓回來。
>
> **AI**：有 2 部出新話，一共 3 話，已經開始抓。

<sub>此為示範，漫畫名稱為虛構，AI 的實際回答會有所不同。</sub>

其他可以交給 AI 的事：

- 「幫我找間諜家家酒，用話數最新的那個網站」
- 「第 50 話這個網站沒有，換一個網站補」
- 「整個書架重掃一次來源，看哪些該換網站」
- 「把整部轉成 CBZ，我要放平板看」
- 「MangaGet 怪怪的，幫我看一下哪裡壞了」

---

## 畫面與操作

不使用 AI 時，所有功能都能在視窗中操作。

![四個步驟：打名稱找漫畫、挑章節、下載、收進書架](docs/preview.png)

<sub>圖中的漫畫名稱與封面皆為虛構。</sub>

除了開頭列出的特色，另外提供：

- **剩餘時間**：下載中顯示預估所需分鐘數，已下載的不列入計算。
- **網站速度**：依這台電腦的實際下載結果，標示各網站為快、普通或慢，可依此排序。
- **代理**：支援 HTTP 與 SOCKS5，可批次匯入，整體或各網站分別排定優先順序。中斷時依序切換，恢復後自動切回；全部中斷時會等待，不會自行改為直接連線。可測試各代理連線至每個漫畫網站的反應時間，並依結果排序；也可開啟每日自動測試與調整。
- **介面語言**：繁體中文、簡體中文與英文，可隨時切換，不影響下載中的任務。
- **健檢**：檢查硬碟、網路、網站與排程，列出問題與處理方式。
- **CBZ 轉檔**：另存為 CBZ 供平板閱讀，原圖保持不變。

### 分流下載

將還沒抓完的漫畫分散到多個網站同時下載，並在套用前顯示預估時間。以作者排隊中的 709 話為例，預估時間由 69 分鐘縮短為 **28 分鐘**。

![重掃來源的畫面：一、看每個網站最新到第幾話；二、按「分流」；三、左下角寫出每個網站要抓幾話、大約幾分鐘](docs/balanced.png)

操作方式：在**書架**按**重掃來源**，依序選擇**分流**與**換上**。

<sub>時間依作者電腦的實測速度估算，實際情況因網路與網站而異。DM5 為簡體，改由該站下載的部分會是簡體。</sub>

---

## 權限與安全

![AI 頁：上面是開關和接上 AI 程式的按鈕，下面是每種權限的三段選擇](docs/ai.png)

- **三段權限**：九類操作各自設為不開放、先問我或直接做。換網站、刪除檔案、改設定、管理網站預設為先問我。
- **詢問方式**：列出 AI 要做的事，允許後才執行。支援的 AI 程式會在對話中詢問，其他由 MangaGet 跳出視窗；刪除檔案、管理網站與變更存放位置，一律在 MangaGet 的視窗詢問。
- **累計上限**：數量以一小時合計，分批進行也會計入。刪除檔案、移出書架或書籤超過 5 部時必定詢問；拒絕後 10 分鐘內不得再問同一件事。
- **權限保護**：AI 功能預設關閉，只接受本機連線。AI 無法修改權限；若有其他程式放寬權限，下次開啟時會請你確認。
- **防止網站文字誤導**：漫畫名稱與簡介交給 AI 時，一律標示為資料而非指令，也無法在詢問視窗中假冒 MangaGet 的訊息。
- **紀錄與復原**：記錄哪個 AI 在何時做了什麼，可復原的操作提供**復原**。刪除檔案只會移至資源回收筒。

以上只管得到透過 MangaGet 進行的操作。能直接控制整台電腦的 AI 不受此限。[AI 安全說明](docs/AI-SECURITY-TW.md)列出每項防護、對應的測試、無法防範的情況，以及自行驗證的方法。

<details>
<summary><b>AI 手上的 22 個工具</b></summary>

<br>

| 工具 | 做什麼 | 屬於哪個權限 |
| :--- | :--- | :--- |
| `list_shelf` | 看書架：抓了幾話、有沒有新話、中間漏了哪幾話 | 查看 |
| `get_manga` | 看一部漫畫：網站有幾話、還缺哪幾話 | 查看 |
| `search_manga` | 七個網站一起搜尋，簡體繁體都會找 | 查看 |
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

## 運作方式

AI 規劃步驟，MangaGet 執行並回報結果，兩者透過 MCP（AI 程式連接外部工具的共通標準）溝通。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/agent-tw-dark.svg">
  <img src="docs/agent-tw.svg" alt="架構圖：你開口，AI 程式想步驟，透過 MCP 叫 MangaGet 的工具。先過你設的權限，再由 MangaGet 排隊、調度、同時抓、核對，最後把結果回報給 AI。不用 AI 時，自己按按鈕或打指令也走同一套流程" width="960">
</picture>

針對 AI 的使用方式，MangaGet 做了以下設計：

| AI 的限制 | MangaGet 的做法 |
| :--- | :--- |
| 看畫面、點滑鼠又慢又容易出錯 | 直接提供工具，指令明確 |
| 清單過長時會遺漏內容 | 只回傳重點，例如「有 1-49、51-68 話」 |
| 無法長時間等待下載 | 立即回傳任務編號，在背景執行，並告知預計完成時間 |
| 憑對話記憶判斷，可能與現況不符 | 每次下載都附上硬碟目前的實際狀況 |
| 多個 AI 同時使用會互相干擾 | 由單一 MangaGet 統一排隊執行 |

---

## 指令操作

同一資料夾內的 `mangaget-cli.exe` 提供與 AI 相同的功能，適合腳本與排程：

```
mangaget-cli shelf --show new
mangaget-cli download "星塵便利店" 50-60 --wait
mangaget-cli download-new --wait
```

視窗開啟時由視窗執行，否則在背景執行；與 AI 共用同一個開關與權限。[怎麼每天自動抓新話](docs/GUIDE-TW.md#用指令操作)

---

## 支援的網站

| 網站 | 文字 | 要知道的事 |
| :--- | :---: | :--- |
| [DM5 動漫屋](https://www.dm5.com/) | 簡體 | |
| [8comic 無限動漫](https://www.8comic.com/) | 繁體 | VIP 專區的漫畫抓不到 |
| [Mangabz](https://mangabz.com/) | 繁體 | |
| [拷貝漫畫](https://www.2026copy.com/) | 簡繁都有 | 比較慢，網站要求每一話之間至少等 10 秒 |
| [漫畫櫃](https://www.manhuagui.com/) | 簡繁都有 | 預設排在後面，當備援用。網站同樣要求至少隔 10 秒，抓太快會被封 IP |
| [漫畫1234](https://m.wmh1234.com/) | 簡繁都有 | 備援。有些話是 AI 翻譯；要會員或付費的話不會抓 |
| [GoDa G站漫畫](https://godamh.com/) | 簡繁都有 | 預設排最後，當備援用。有些漫畫比別站舊，有些圖上有網站自己加的橫幅 |

七個都在 2026 年 12 月實際下載測試過。網站改版後可能會暫時抓不到，要等新版 MangaGet 修正。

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
