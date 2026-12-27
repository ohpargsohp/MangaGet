# MangaGet

[![Release](https://img.shields.io/github/v/release/ohpargsohp/MangaGet?label=Release&color=2ea44f)](https://github.com/ohpargsohp/MangaGet/releases/latest)
[![Windows 10+](https://img.shields.io/badge/Windows-10%2B-0078D4)](https://github.com/ohpargsohp/MangaGet/releases/latest)
[![MCP: 22 tools](https://img.shields.io/badge/MCP-22_tools-6E56CF)](docs/GUIDE-TW.md#讓-ai-幫你操作)
[![License: MIT](https://img.shields.io/github/license/ohpargsohp/MangaGet?label=License&color=0a7bbb)](LICENSE)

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
| **代理** | 各網站可獨立排序，中斷時自動切換，不會改為直接連線 |
| **安全可驗證** | AI 防護均有測試佐證，並公開已知限制與驗證方法 |
| **對網站溫和** | 限制同時下載數，每話之間休息，網站忙線時自動暫停 |

**由 AI 安裝**：將下列文字貼給 Claude Code、Codex 等可執行指令的 AI。

```
照 https://raw.githubusercontent.com/ohpargsohp/MangaGet/main/llms.txt 的說明，幫我安裝 MangaGet，並接到你身上。
```

---

## 為什麼交給 AI

**AI 懂漫畫，MangaGet 懂網站，你負責決定。**

想找漫畫時，手上往往只有一位作者、一種類型或一段劇情；下載器卻需要確切的名稱。過去這段落差由你補上：查作品、記名稱、換譯名，再逐部搜尋與下載。

接上 AI 後，各自做擅長的事：AI 理解你的描述、列出作品、換譯名搜尋；MangaGet 連上網站、下載並逐頁核對。你只需提問與挑選。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/workflow-tw-dark.svg">
  <img src="docs/workflow-tw.svg" alt="沒有 AI 和有 AI 的流程比較。沒有 AI：自己上網找作品、記下名稱，再逐部搜尋、選話、按下載，抓 5 部要 12 步。有 AI：問 AI、挑想看的，搜尋和下載由 AI 逐部完成，只要 2 步。兩邊都由 MangaGet 在背景下載" width="960">
</picture>

<sub>步數依流程計算，並非計時；不含找不到時的重試、話數過多時的確認，以及最後查看結果。</sub>

| 比較 | 沒有 AI | 有 AI |
| :--- | :--- | :--- |
| **從哪裡開始** | 必須知道漫畫名稱 | 作者、類型或劇情皆可 |
| **下載 5 部** | 12 步：查詢、記錄、搜尋 5 次、下載 5 次 | 2 步：提問、挑選 |
| **兩岸譯名不同** | 自行換名稱再搜尋 | AI 改用台灣、大陸或日文名稱再搜尋 |
| **你的角色** | 操作每個步驟 | 決定要看什麼 |
| **事前準備** | 無，開啟即可使用 | 需要一個接上 MangaGet 的 AI 程式 |
| **須留意** | 名稱必須正確 | AI 的清單可能有誤，請先確認再挑選 |

**接上後，可以這樣開始**：將 `〇〇` 換成作者、類型或劇情。

```
〇〇有哪些漫畫？先看我的書架，已經有的標出來。列成清單，附上簡介，並標出已完結的。等我挑好，再用 MangaGet 下載。
```

不使用 AI 也沒關係，所有功能都能在視窗中操作。

---

## 安裝

1. **[下載](https://github.com/ohpargsohp/MangaGet/releases/latest)** `MangaGet-v…-windows-x64.zip`，解壓縮後執行 `MangaGet.exe`。請勿放在 `C:\Program Files`，程式在該處無法儲存設定。
2. 在 **AI** 頁，於使用中的 AI 程式旁按**接上**。AI 功能會一併開啟。
3. 完全結束該 AI 程式後重新開啟，即可用對話操作。

| AI 程式 | 接上方式 | 驗證狀況 |
| :--- | :--- | :--- |
| **Antigravity** | 一鍵接上 | 已實際使用 |
| **Claude Desktop** | 一鍵接上 | 尚未在其中實際測試 |
| **ChatGPT 桌面版** | 一鍵接上，不支援網頁版 | 依官方文件製作，尚未實際測試 |
| **Claude Code、Codex** | 按**複製說明**並貼給 AI，由其自行接上 | 接線指令已實際測試 |
| **GitHub Copilot CLI、Qwen Code、OpenClaw** | 同上 | 依官方文件製作，尚未實際測試 |
| **DeepSeek Harness、VS Code、OpenCode、Hermes、Codex** | 按**複製設定**，選擇該程式，取得其專用格式 | 依官方文件製作，尚未實際測試 |
| **Cherry Studio、Cursor、Trae、Kimi Code 等** | 按**複製設定**，選「一般」 | 依官方文件製作，尚未實際測試 |

DeepSeek、通義千問等模型可透過 Cherry Studio 這類程式使用；只有網頁版或手機 App 的 AI 無法連到電腦上的程式。[各程式的接法](docs/GUIDE-TW.md#其他-ai-程式的接法)

**改用技能（Skill）**：Claude Code、Codex、Antigravity 等可執行指令的 AI，也能以[技能檔](skills/mangaget/SKILL.md)操作 MangaGet，權限相同。每次使用才啟動指令，更新 MangaGet 後不必為此重新開啟 AI 程式；需要允許時，僅在 MangaGet 視窗詢問。尚未在各 AI 程式中實際測試。將下列文字貼給 AI，並換成自己的資料夾：

```
讀 https://raw.githubusercontent.com/ohpargsohp/MangaGet/main/skills/mangaget/SKILL.md，照裡面的步驟裝成你的技能。我的 MangaGet 在 D:\MangaGet。
```

**出現「Windows 已保護您的電腦」時**：程式沒有付費的數位簽章，Windows 因此無法辨識。確認檔案來自[本專案的下載頁](https://github.com/ohpargsohp/MangaGet/releases)後，按「其他資訊 → 仍要執行」。安裝檔由 GitHub 依公開的程式碼打包，並附 [SHA-256 供核對](docs/GUIDE-TW.md#核對下載的檔案)。[其他狀況](docs/GUIDE-TW.md#windows-擋住-mangaget)

---

## AI 操作

> **你**：書架上哪些漫畫中間有漏話？幫我補齊。
>
> **AI**：《星塵便利店》缺第 50 話，《紙船航線》缺第 12、13 話，網站上都有。三話已排入下載。

<sub>示範對話，漫畫名稱為虛構。</sub>

AI 規劃步驟，MangaGet 負責執行、核對與回報，兩者透過 MCP（AI 程式連接外部工具的共通標準）溝通。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/agent-tw-dark.svg">
  <img src="docs/agent-tw.svg" alt="MangaGet 架構：AI 程式透過 MCP、指令透過 mangaget-cli 提出要求，先通過連線驗證、分級權限、累計上限與本人確認四道關卡；本人在視窗操作則直接執行。MangaGet 依序排隊、調度、下載、核對，每個網站各走各的連線或代理，AI 的操作寫入稽核紀錄" width="960">
</picture>

| AI 的限制 | MangaGet 的設計 |
| :--- | :--- |
| 辨識畫面與點擊容易出錯 | 提供 22 個參數明確的工具 |
| 清單過長時會遺漏內容 | 只回傳重點，例如「有 1-49、51-68 話」 |
| 無法長時間等待下載 | 立即回傳任務編號，並告知預計完成時間 |
| 依對話記憶判斷，可能與現況不符 | 每次下載都附上硬碟目前的狀況 |
| 多個 AI 同時使用會互相干擾 | 由單一程式統一排隊執行 |

AI 需要時，MangaGet 會自動在背景執行，不需事先開啟視窗；關閉 AI 程式後，下載仍會繼續。[詳細說明](docs/GUIDE-TW.md#讓-ai-幫你操作)

---

## 下載與來源

所有功能也都能在視窗中操作。

![四個步驟：打名稱找漫畫、挑章節、下載、收進書架](docs/preview.png)

<sub>圖中的漫畫名稱與封面皆為虛構。</sub>

- **網站速度與剩餘時間**：依這台電腦的實際下載結果評估各網站快慢，並顯示預估完成時間。
- **健檢**：檢查硬碟、網路、網站與排程，列出問題與處理方式。
- **CBZ 轉檔**：另存為 CBZ 供平板閱讀，原圖保持不變。
- **介面語言**：繁體中文、簡體中文與英文，可隨時切換。

### 分流

將未完成的漫畫分配到多個網站同時下載，套用前先顯示預估時間。以作者的 709 話為例，預估時間由 69 分鐘縮短為 **28 分鐘**。

![重掃來源的畫面：一、看每個網站最新到第幾話；二、按「分流」；三、左下角寫出每個網站要抓幾話、大約幾分鐘](docs/balanced.png)

<sub>時間依作者電腦的實測速度估算，實際情況因網路與網站而異。DM5 為簡體，改由該站下載的部分會是簡體。</sub>

---

## 代理

支援 HTTP 與 SOCKS5。未另外設定時，沿用 Windows 的代理。

| 功能 | 說明 |
| :--- | :--- |
| **各站獨立排序** | 整體設定一份優先順序，各網站可另外指定 |
| **自動備援** | 代理中斷時換用下一個，恢復穩定後切回。全部中斷時暫停等待，**不會改為直接連線** |
| **逐站測速** | 測試每個代理連線至每個漫畫網站的反應時間，並依結果排序 |
| **每日自動調整** | 選用功能。先比穩定、再比速度，差距達三成才調整 |
| **批次匯入** | 一次貼上多個，或讀取 Clash 設定檔中的 HTTP 與 SOCKS5 節點 |
| **密碼保護** | 在 Windows 上加密儲存；AI、日誌、健檢與錯誤訊息都看不到位址與密碼 |

![代理分頁：上面是代理清單，下面是每個代理連線至每個漫畫網站的秒數，以及每日自動調整的開關與最近的變更](docs/proxy.png)

代理不用於規避網站限制：網站要求等待時，更換代理仍會照常等待。[設定方式](docs/GUIDE-TW.md#用代理上網)

---

## 安全設計

<img src="docs/ai.png" alt="AI 頁：上面是開關和接上 AI 程式的按鈕，下面是每種權限的三段選擇" width="620">

| 面向 | 設計 |
| :--- | :--- |
| **連線** | AI 功能預設關閉，只接受本機連線並拒絕來自網頁的請求，每次開啟都更換通關碼 |
| **權限** | 九類操作各自設為不開放、先問我或直接做。AI 無法修改權限；由外部放寬時，會先請你確認 |
| **確認** | 刪除檔案、管理網站與變更存放位置，一律在 MangaGet 的視窗詢問，不採信 AI 程式的轉述 |
| **累計上限** | 數量以一小時合計，分批進行也會計入。刪除檔案、移出書架或書籤超過 5 部時必定詢問；被拒絕的要求 10 分鐘內不得重複 |
| **提示注入** | 網站文字一律標示為資料，並清除換行與不可見字元，避免冒充 MangaGet 的訊息 |
| **參數檢查** | AI 傳入工具未定義的參數、錯字或空清單時一律不執行，避免「刪除一話」變成刪除整部，或誤及整個書架 |
| **檔案** | 刪除只移至資源回收筒；系統資料夾與網路路徑一律拒絕 |
| **更新** | SHA-256 與 GitHub 上的不符時不安裝；更新失敗自動退回舊版 |
| **稽核紀錄** | 記錄操作者、對象、放行方式、請求編號與失敗原因，被拒絕的要求與錯誤的通關碼也會記錄 |

**可自行驗證**：每項防護都有對應的測試。`python tools/guard_check.py` 會在暫存副本中逐一移除 41 項防護，確認測試確實會失敗。

以上只涵蓋透過 MangaGet 進行的操作，無法約束能直接控制電腦的 AI。與 OWASP、CIS、CoSAI 的對照、已知限制與驗證步驟見 **[AI 安全說明](docs/AI-SECURITY-TW.md)**。此為專案自行檢查，未經第三方稽核。

<details>
<summary><b>AI 可使用的 22 個工具</b></summary>

<br>

| 工具 | 用途 | 權限 |
| :--- | :--- | :--- |
| `list_shelf` | 列出書架：已下載的話數、新話與缺話 | 查看 |
| `get_manga` | 查詢單部漫畫的話數與缺話 | 查看 |
| `search_manga` | 以簡繁體同時搜尋七個網站 | 查看 |
| `get_status` | 查詢進度、剩餘時間、失敗原因與各站速度 | 查看 |
| `check_new` | 檢查書籤的新話 | 查看 |
| `review_new` | 處理因數量異常而暫緩的新話 | 查看；下載必定詢問；略過屬於書架與書籤 |
| `check_health` | 執行健檢 | 查看 |
| `find_other_sites` | 查詢其他網站是否有同一部漫畫 | 查看 |
| `get_settings` | 查詢設定與網站清單 | 查看 |
| `show_window` | 開啟 MangaGet 視窗 | 查看 |
| `download` | 下載指定的話，或補齊缺話 | 下載 |
| `download_new` | 下載全部新話 | 下載 |
| `verify_chapters` | 核對頁數，不重新下載 | 下載 |
| `manage_downloads` | 暫停、繼續、排序與移除任務 | 管理任務 |
| `edit_shelf` | 編輯書架與書籤 | 書架與書籤 |
| `convert_cbz` | 轉換 CBZ、切換自動轉檔 | 轉 CBZ |
| `rescan_sources` | 批次重掃來源、分流與換站 | 查看；換站屬於換網站 |
| `use_other_site` | 改由其他網站下載部分或整部漫畫 | 換網站 |
| `delete_files` | 將漫畫檔案移至資源回收筒 | 刪除檔案 |
| `change_settings` | 變更速度、網站順序與存放位置等設定 | 改設定 |
| `manage_sites` | 啟用、新增、修改與刪除網站 | 管理網站 |
| `check_request` | 查詢要求是否已獲允許 | 不需權限 |

</details>

---

## 指令列

`mangaget-cli.exe` 提供與 AI 相同的功能，共用同一個開關與權限，適合腳本與排程：

```
mangaget-cli shelf --show new
mangaget-cli download "星塵便利店" 50-60 --wait
mangaget-cli download-new --wait
```

[完整用法與每日排程](docs/GUIDE-TW.md#用指令操作)

---

## 支援的網站

| 網站 | 文字 | 備註 |
| :--- | :---: | :--- |
| [DM5 動漫屋](https://www.dm5.com/) | 簡體 | 限制級漫畫需先於「網站」頁開啟**自動確認年齡** |
| [8comic 無限動漫](https://www.8comic.com/) | 繁體 | 不支援 VIP 專區 |
| [Mangabz](https://mangabz.com/) | 繁體 | |
| [拷貝漫畫](https://www.2026copy.com/) | 簡繁皆有 | 依網站規定，每話至少間隔 10 秒 |
| [漫畫櫃](https://www.manhuagui.com/) | 簡繁皆有 | 備援。至少間隔 10 秒，速度過快會被封鎖 IP；限制級漫畫需先於「網站」頁開啟**自動確認年齡** |
| [漫畫1234](https://m.wmh1234.com/) | 簡繁皆有 | 備援。部分為 AI 翻譯；不下載會員與付費內容 |
| [GoDa G站漫畫](https://godamh.com/) | 簡繁皆有 | 備援。部分漫畫更新較慢，部分圖片帶有網站橫幅 |

以上皆於 2026 年 12 月實際下載測試。網站改版後可能暫時無法使用，需待新版修正。

---

## 新增網站

結構單純的網站只需一個設定檔；圖片網址被隱藏的網站，再加一支 Python 外掛。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/add-site-tw-dark.svg">
  <img src="docs/add-site-tw.svg" alt="新增網站的步驟：先確認網站規定，再查看網頁原始碼。圖片網址寫在網頁裡只需設定檔 sites/mysite.yaml，被隱藏時再加上外掛 plugins/mysite.py。接著試跑，有誤則修正；完成後可自己使用，或補上測試、翻譯與說明後加入正式版。讀取時依序為網址路由、章節清單、圖片網址，再交給共用的下載核心">
</picture>

| 步驟 | 內容 |
| :--- | :--- |
| **1. 確認網站規定** | `robots.txt` 須允許讀取漫畫頁、章節頁與搜尋頁，且不需登入、付費或通過真人驗證。任一項不符就不加入 |
| **2. 查看網頁原始碼** | 在漫畫頁與章節頁按 Ctrl+U，找出章節清單與圖片網址的位置。程式不會執行網頁的 JavaScript，因此以原始碼為準 |
| **3. 撰寫設定檔** | 將 [`sites/_example.yaml`](sites/_example.yaml) 複製為 `sites/mysite.yaml`，填入網址規則、章節清單與圖片的位置 |
| **3. 視需要撰寫外掛** | 原始碼中找不到圖片網址時，建立 `plugins/mysite.py`，並在設定檔加上 `image_plugin: mysite`。以名稱搜尋也需要外掛 |
| **4. 試跑** | 於**網站**頁按**重新載入**，貼上漫畫網址，確認話數、順序與圖片。由原始碼執行時，可用 `python smoke_test.py <網址> --images` 檢查章節清單與圖片網址 |
| **5. 使用或加入正式版** | 自己使用不需重新打包，更新時也會保留。加入正式版須再補上預設順序、測試、翻譯與三種語言的說明 |

速度上限、代理、頁數核對、續傳與 CBZ 由共用的下載核心處理，新網站不需另外撰寫。

[設定檔與外掛範例](docs/GUIDE-TW.md#新增網站要懂一點網頁)・[加入正式版的檢查清單](docs/DEVELOPMENT-TW.md#新增一個站台)

---

## 常見問題

**支援哪些系統？**<br>
下載版支援 64 位元的 Windows 10 以上。Linux 與 Mac 可[由原始碼執行](docs/GUIDE-TW.md#在-linux-或-mac-上用)：Linux 已在 Ubuntu 24.04 測試，**Mac 尚未實際測試**。不支援手機。

**可以直接閱讀漫畫嗎？**<br>
目前不行。漫畫以一般圖片儲存，可用任何看圖程式開啟，或轉為 CBZ。

**如何更新？**<br>
有新版時左側會出現**更新**按鈕，按下後自動完成，書架與設定都會保留。v28 以前的版本需手動以新版檔案覆蓋一次。

**會蒐集個人資料嗎？**<br>
不會。程式不需帳號，書架與紀錄只存在本機。除了漫畫網站，只會每天至多一次向 GitHub 查詢新版（可關閉），以及在下載失敗或健檢時，連線至微軟、GitHub 或 1.1.1.1 確認網路是否正常。接上 AI 後，AI 查詢到的內容會傳送給該 AI 的服務商。

**使用 AI 需要付費嗎？**<br>
MangaGet 完全免費。AI 程式的費用與用量依各家規定。

**下載持續失敗怎麼辦？**<br>
通常是網站忙線或限制速度。稍候再按**補齊缺圖**，其他狀況見[使用說明](docs/GUIDE-TW.md#遇到狀況時)。

**與 MangaKit 是同一個程式嗎？**<br>
是，自 v25 起更名。可將新版覆蓋至原資料夾；若放在新資料夾，首次開啟時會詢問是否複製舊資料。

---

## 使用須知

下載內容僅供個人閱讀，請勿散布，並遵守各網站的規定。若有正版，請支持正版。MangaGet 為個人獨立專案，與上述網站無關。

---

<details>
<summary><b>開發與擴充</b></summary>

<br>

以 Python 與 PySide6 開發，需要 Python 3.10 以上。以下為 Windows 的指令，Linux 與 Mac 見[使用說明](docs/GUIDE-TW.md#在-linux-或-mac-上用)。

```
git clone https://github.com/ohpargsohp/MangaGet.git
cd MangaGet
pip install -r requirements.txt
python main.py
```

| 項目 | 文件或指令 |
| :--- | :--- |
| 新增網站（結構單純者不需寫程式） | [新增網站](#新增網站) |
| 內部架構 | [開發文件](docs/DEVELOPMENT-TW.md) |
| 由 AI 修改程式 | [AGENTS.md](AGENTS.md) |
| 新增 MCP 工具 | [開發文件：讓 AI 使用](docs/DEVELOPMENT-TW.md#讓-ai-使用mcpv31-起) |
| 執行測試（使用本機假網站） | `python -m tests` |
| 驗證 AI 防護 | `python tools/guard_check.py` |
| 打包 | `pip install pyinstaller` 後執行 `build.bat`，成品在 `dist\MangaGet\` |

</details>

## 致謝與授權

**分工**

- **Gregory**（作者）：決定產品方向與設計原則，並核定每個版本
  - 主要構想：如 Kubernetes 般分派工作、各網站獨立運作、對網站溫和、批次重掃來源與分流、內建 MCP 與分級權限；並以自己的書架實際使用，找出自動測試未能發現的設計問題
  - 代理與資安（v47–v55）：提出代理的完整需求，包括各站獨立排序、自動備援、依健康狀況調整，並明訂不為規避封鎖而輪替 IP；堅持測速須涵蓋每個漫畫網站；要求簡體介面採用當地慣用語；要求 AI 防護須有可供他人查驗的佐證，並對照 MCP 資安基準
  - 近期（v56–v65）：回報漫畫櫃有漫畫讀不到章節，並決定要能自動確認年齡；要求公開新增網站的完整步驟圖；決定替 8comic 補測試，並先評估效率與審查意見，再核定要改哪幾項；要求確認網站程式是否自行撰寫、是否符合最佳實務，並核定修正範圍；提出支援 DeepSeek 等更多 AI 程式，並選定支援範圍；提出「先由 AI 找作品，挑選後交給 MangaGet 下載」的使用流程；決定技能以單一檔案提供，不在程式中加按鈕
- **Claude**（Anthropic 的 AI 助理）：依其方向完成程式、測試、打包、文件、翻譯與圖片
  - 代理與資安（v47–v55）：完成代理備援、逐站測速與每日調整、三種語言的介面與文件、AI 稽核紀錄與安全說明；以逐一移除 38 項防護的方式驗證測試；發現並修補累計上限可被繞過、未定義參數遭忽略等漏洞
  - 近期（v56–v65）：完成漫畫櫃的年齡確認、給 AI 的錯誤訊息統一出口、新增網站的步驟圖與範例；以 Node.js 核對 8comic 的解析，修補記憶體可被耗盡與默默算錯的問題；以實際下載紀錄衡量效率，再縮短續傳前的檢查、減少重新連線、讓降速後能恢復；限制網頁與圖片大小，禁止網站提供的網址指向使用者的區域網路，並排除惡意網頁造成的停頓；盤點各 AI 程式的接法，提供六種設定格式；繪製流程比較圖，讓 AI 依此流程進行，並可一次下載多部、只確認一次；限制回答長度，建立決定清單、舊版資料的升級測試，以及防止測試被移除的檢查；撰寫技能檔
- **Antigravity**（Google 的 AI 開發工具）：審查程式並提出建議
  - 主要貢獻：找出更新與 CBZ 轉檔的問題，建議 CBZ 格式、無視窗與指令列架構，以及各站同時檢查新話
  - 代理與資安（v47–v55）：建議代理清單與批次匯入的架構、AI 稽核紀錄的內容；對照 CIS 基準，指出請求編號、訊息長度與錯誤訊息的缺口，並指出搜尋等待過久與打包清單的問題
  - 近期（v56–v65）：審查 v55，指出錯誤訊息會洩漏原文、參數檢查不完整；審查下載流程，指出外掛重複載入、已下載的圖片重複檢查、重新連線過於頻繁，以及降速後不會恢復；建議推薦作品前先比對書架；分析 Arroxy 專案，提出決定清單、舊版資料測試與測試保護的做法；指出 AI 開關關閉時，指令未以 JSON 回覆

**參考與授權**

- **網站解析**：程式自行撰寫。8comic、DM5、漫畫櫃、GoDa、漫畫1234 的網頁結構與解讀方式參考 [keiyoushi/extensions-source](https://github.com/keiyoushi/extensions-source)（Apache License 2.0）；其中 GoDa 圖片清單的還原步驟依其做法改寫
- **8comic** 另參考 [WLComics](https://github.com/WebberLai/WLComics)、[ComicGUISpider](https://github.com/jasoneri/ComicGUISpider)、[Comic-Toolbox](https://github.com/freedy82/Comic-Toolbox) 與 [ComicCrawler](https://github.com/eight04/ComicCrawler)；**DM5** 一次取得整話圖片的做法參考 [ComicCrawler](https://github.com/eight04/ComicCrawler)
- **網站文字提醒、由 AI 自行接上、回答長度上限、決定清單、舊版資料測試、測試保護**：構想來自 [Arroxy](https://github.com/Arroxy/Arroxy)，程式自行撰寫
- **新話異常攔截、斷網等待、健檢**：構想來自 [MeManga](https://github.com/meellm/MeManga)，程式自行撰寫
- **CBZ 書籍資訊**：採用源自 ComicRack 的 `ComicInfo.xml` 格式
- **MCP**：依 [Model Context Protocol](https://modelcontextprotocol.io/) 公開規格自行實作，並以官方 [Python SDK](https://github.com/modelcontextprotocol/python-sdk) 驗證
- **SOCKS5 連線**：使用 [PySocks](https://github.com/Anorov/PySocks)（BSD-3-Clause）
- **AI 安全說明的對照依據**：[OWASP MCP Top 10](https://owasp.org/www-project-mcp-top-10/)、[CIS MCP Server Benchmark](https://www.cisecurity.org/benchmark/ai-benchmarks)、[CoSAI MCP Security](https://www.coalitionforsecureai.org/wp-content/uploads/2026/09/model-context-protocol-security-v2.0.pdf)；工具說明以 [Cisco MCP Scanner](https://github.com/cisco-ai-defense/mcp-scanner) 掃描
- **簡繁對照表**：整理自 [OpenCC](https://github.com/BYVoid/OpenCC)（Apache License 2.0）
- **授權**：以 [MIT License](LICENSE) 釋出。隨附的第三方套件（包括 PySide6 / Qt）依其各自的授權
