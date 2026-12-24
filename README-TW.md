# MangaKit

[![版本：v21](https://img.shields.io/badge/Release-v21-2ea44f.svg)](https://github.com/ohpargsohp/MangaKit/releases)
[![平台：Windows](https://img.shields.io/badge/Platform-Windows-0078D4.svg)](#支援的網站與環境)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/)
[![授權：MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

![MangaKit 畫面](docs/preview.png)

> **打漫畫名稱或貼上網址、挑好章節，就能把圖片一張不漏地抓下來。整包免安裝，放隨身碟就能帶著走。**

用 **Python + PySide6** 寫的 Windows 桌面漫畫下載器。每個網站就是一個小小的設定檔，簡單的網站只要填 YAML，不用寫程式。

> ⬇️ **[下載最新的 Windows 免安裝版](https://github.com/ohpargsohp/MangaKit/releases/latest)**，不用裝 Python。步驟看[快速開始](#快速開始)。
>
> 📖 文件：**[English (`README.md`)](README.md)** · **[開發文件 (`docs/DEVELOPMENT-TW.md`)](docs/DEVELOPMENT-TW.md)** · **[網站設定範本 (`sites/_example.yaml`)](sites/_example.yaml)**

*截圖中的漫畫名稱與封面是測試用的假資料。*

---

## 它能做什麼

- **打名稱就能找**：直接輸入漫畫名稱，DM5 和 8comic 一起搜，**打簡體或繁體結果都一樣**。書架上已經有的會標出來。
- **每一張都確認**：整章的圖都在硬碟上，而且頭尾完整，才算下載完成。中途斷掉的話，下次**只補缺的或壞掉的那幾張**。
- **對網站客氣，速度自己調**：每個網站可以各自設定同時抓幾張圖、每話之間休息幾秒。網站忙線時會照它說的時間等，一直失敗就先停下來。
- **有新的一話會告訴你**：自動檢查書籤，有更新的會在封面標出來。點進去，新的話已經幫你選好。
- **關掉也不怕**：下載到一半關掉程式，沒下載完的任務下次還在，按一下就能繼續。
- **書架介面，封面是主角**：封面放大排滿整個畫面，直接看得到抓到幾成、有幾話新的。漫畫頁的顏色會跟著封面變，也有深色和淺色。
- **中文、英文都能用**：左側欄最下面就能切換，馬上生效，下載到一半也不會中斷。
- **加網站不用重新打包**：把 YAML 丟進 `sites/` 就好。會把圖片網址藏起來的網站，再到 `plugins/` 加一支小程式。
- **帶著走**：設定、歷史和下載的圖，預設都放在程式旁邊，不會寫進 `AppData`。

---

## 支援的網站與環境

✅ **已驗證**：在真正的網站上下載成功過。

| 網站 | 狀態 | 網址範例 | 說明 |
| :--- | :---: | :--- | :--- |
| **DM5 動漫屋** | ✅ | `https://www.dm5.com/manhua-…/` | 2026-12 驗證 |
| **8comic 無限動漫** | ✅ | `https://www.8comic.com/html/….html` | 2026-12 驗證；只支援公開閱讀頁，不支援 VIP 閱讀器 |

> **作業系統**：MangaKit 是為 **Windows** 做的。程式裡專屬 Windows 的部分不多，但 **macOS** 和 **Linux** 不在支援範圍，也沒有對應的打包方式。

**需要先準備**（從原始碼執行或自己打包時）：
- **Python 3.10 以上**
- [`requirements.txt`](requirements.txt) 裡的套件：PySide6、requests、beautifulsoup4、PyYAML
- **PyInstaller**，只有要打包成免安裝版才需要

---

## 主要特色

- **網站設定就是資料**：網址怎麼認、章節怎麼抓，都寫在 `sites/*.yaml`。複製一份就能新增，設 `enabled: false` 就停用，刪掉檔案就移除，重開也不會再出現。
- **外掛隨插隨用**：把新的 `.py` 丟進打包好的 `plugins/` 資料夾就能用，不必重新打包。前提是只用到標準庫和已經包進去的套件。
- **不用瀏覽器，也不用 Node.js**：DM5 壓縮過的 JavaScript 用純 Python 解開；8comic 的網頁腳本則交給內建的迷你 JavaScript 直譯器（[`core/minijs.py`](core/minijs.py)）執行。
- **能少問就少問**：DM5 一話只要讀一個網頁就拿到全部圖片網址，不用一頁一頁問；缺一張也只補那一張。拿不到時才改用原本的方法。
- **不會存錯圖**：8comic 的每張圖都會核對漫畫編號、話數和頁碼，對不上就算失敗，不會存下來。
- **會擋掉壞檔**：只下載到一半的檔案，或網站拿錯誤頁面充當圖片，都會被擋下來重抓。舊版留下的半張圖也會補好。
- **網站本身缺圖也講清楚**：如果是網站自己少了一兩張，這話照樣算完成，並告訴你缺哪幾張。
- **存檔不怕斷電**：書籤、歷史和設定都有備份，檔案壞了會自動救回來。
- **連線規則只寫一次**：瀏覽器標頭、逾時、重試都集中在 [`core/http_gateway.py`](core/http_gateway.py)，各網站可以另外調整。
- **當掉也查得到原因**：平常的紀錄在 `mangakit.log`；嚴重當機時，`mangakit_crash.log` 會留下每條執行緒當時停在哪裡。

---

## 架構

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/architecture-tw-dark.svg">
  <img src="docs/architecture-tw.svg" alt="MangaKit 架構圖：貼上網址或檢查書籤後，依序解析、下載、核對；有缺的圖會回到下載補齊" width="960">
</picture>

| 層 | 做什麼 | 寫在哪 | 要寫程式嗎？ |
| :--- | :--- | :--- | :--- |
| **1. 認網址** | 看網址決定是哪個網站 | `sites/*.yaml` 的 `url_patterns` | 不用 |
| **2. 章節清單** | 讀出作品名稱和各章連結 | `sites/*.yaml`（RSS 或 HTML 選擇器） | 多半不用 |
| **3. 圖片網址** | 找出圖片真正的位置 | `image_selector`，或 `plugins/<網站>.py` | 網站把網址藏起來時才要 |

---

## 快速開始

**下載免安裝版**（建議）

1. 打開[最新版本頁面](https://github.com/ohpargsohp/MangaKit/releases/latest)，在 **Assets** 底下下載 `MangaKit-v…-windows-x64.zip`。
2. 解壓到你喜歡的位置，例如 `D:\MangaKit` 或隨身碟。不要放在 `C:\Program Files`，因為程式會把設定存在自己旁邊，那裡通常不能寫入。
3. 點 `MangaKit.exe` 開啟。如果 Windows 跳出藍色警告，按**其他資訊 → 仍要執行**。會跳出來是因為程式沒有買數位簽章。

有新版時，左側欄下面會出現提醒，按一下就到下載頁面。要更新時，先關掉 MangaKit，再把新版的檔案複製到原本的資料夾覆蓋。設定、書籤和歷史都會保留。

**從原始碼執行**

```
git clone https://github.com/ohpargsohp/MangaKit.git
cd MangaKit
pip install -r requirements.txt
python main.py
```

**打包成免安裝版**（Windows）

```
pip install -r requirements.txt pyinstaller
build.bat
```

成品在 `dist\MangaKit\`。整個資料夾複製到哪裡都行，點 `MangaKit.exe` 就能開。

**下載第一部漫畫**

1. 輸入漫畫名稱，按**搜尋**，在結果裡點兩下封面。也可以直接貼上漫畫主頁網址，按**解析**。
2. 挑章節：`Shift` 選一段、`Ctrl` 加選，或按住滑鼠拖過去。
3. 按**下載**，到**下載任務**看進度。會從第 1 話開始抓，抓到一半就能先看；想先抓最新的，到**設定**改「下載順序」。排隊中的可以上移、下移，決定先下載誰。

### 用名稱搜尋

- **簡體、繁體都可以**：打「鬼滅之刃」或「鬼灭之刃」，找到的完全一樣。兩種寫法 MangaKit 都會拿去問，因為網站本身有的用簡體、有的用繁體，還有的混著用。
- **看得出來自哪裡**：書名下面寫著是哪個網站，以及有幾集或最新到第幾話。
- **不會重複抓**：已經有的會標**已在書架**；另一個網站的同一部會標**書架有同名**。
- **不太像的先收起來**：有的網站找不到時會拿名字有點像的湊數，按**另有 N 部不太像的**才會顯示。
- **找不到時**：換短一點的名稱試試，每個網站只看搜尋結果的第一頁。簡繁只換字、不換說法，兩岸譯名不同的（例如「間諜家家酒」和「间谍过家家」）要自己換個名稱再搜。

### 用書架找漫畫

- **打開漫畫**：下載過的都會出現在**下載**頁。點兩下封面，或把滑鼠移上去按**看章節**，就會重新讀取章節。
- **看進度**：封面最下面的藍線是抓到幾成，書名下面會寫還差幾話。抓齊後改寫硬碟上總共有幾話；你自己在檔案總管搬走或刪掉的，數字也會跟著變。
- **更多動作**：封面按右鍵有完整選單。用鍵盤的話，方向鍵選、`Enter` 打開。
- **藏起來的按鈕**：**下載任務**裡排隊中和已結束的任務，滑鼠移到那一行，才會出現開資料夾和移除的按鈕；排隊中的還有上移、下移。

### 追新的一話

1. 讀取漫畫後，按**加入書籤**。
2. 打開程式時會自動檢查書籤，一直開著的話每 6 小時再檢查一次。想馬上知道，就到**書籤**頁按**檢查更新**。
3. 有新話的封面會標出**新 N 話**。點兩下打開，再按**下載**就好。

檢查時一部一部來，中間會停一下，不會對網站猛發請求。不想自動檢查，可以到**設定**關掉。

### 新增網站

1. 把 `sites/_example.yaml` 複製成 `sites/mysite.yaml`。
2. 填好 `url_patterns`、`list_container`、`list_item`、`image_selector`。
3. 重開程式，或到**站台管理**按**重新載入**。

如果網站把圖片網址藏起來，就寫一支 `plugins/mysite.py`，裡面放 `resolve(gw, cfg, chapter_url)` 函式，再設定 `image_plugin: mysite`。同一支裡面加上 `search(gw, cfg, text)`，這個網站就能用名稱搜尋。外掛要遵守的規則寫在[開發文件](docs/DEVELOPMENT-TW.md)。

### 執行測試

```
python -m unittest discover -s tests -t .
```

測試用的是自己電腦上的假網站，不會連到真的網站。

---

## 遇到狀況時

- **任務說「未確認齊全」**：有幾話的圖還沒抓齊。按那一行的**補齊缺圖**，只會補缺的部分。
- **圖片數突然變成 0**：多半是網站改版，外掛要跟著改。診斷資訊會寫在 `mangakit.log`。
- **想找回刪掉的內建網站**：刪掉 `sites/_installed.json`，再重開程式。
- **書架寫「待核對」**：有資料夾，但還沒確認圖齊不齊，多半是很早以前或別的工具抓的。打開那部漫畫，選那幾話按**下載**，只會核對並補缺的。
- **看自己是第幾版**：左側欄最下面，或**設定**裡的「版本」。
- **要回報問題**：請附上 `mangakit.log` 和 `mangakit_crash.log`。裡面有你下載過的漫畫名稱和網址，附上前先看一下。
- **介面語言不對**：左側欄最下面有**中文**和 **English** 兩個按鈕，按一下就換。話名和網站名會維持原樣，才對得上已經下載的資料夾。
- **任務自己停下來，說「連續 3 話失敗」**：網站可能忙線，或暫時擋下載。過一陣子再按那一行的**補齊缺圖**，會從沒完成的地方接著抓。
- **想暫時關掉某個網站**：到**設定**，把那個網站卡片右上角的開關關掉。
- **開始一直下載失敗**：到**設定**把那個網站的「同時抓圖」調低、「每話休息」調長。抓太快可能會被網站暫時封鎖。

---

## 隱私與使用須知

- **不用帳號，也沒有中間伺服器**：MangaKit 不蒐集任何使用資料，也沒有自己的伺服器，只會連到你使用的漫畫網站和它放圖片的主機。搜尋的名稱只會送到這些網站，簡繁轉換在你的電腦上做。檢查書籤更新也是連同樣的網站，可以關掉。另外每天最多問一次 GitHub 有沒有新版，只看版本號、不會自己下載，在**設定**也能關掉。

| 資料 | 存在哪裡 |
| :--- | :--- |
| **設定、歷史、書籤、沒下載完的任務** | 程式旁邊的 JSON 檔 |
| **封面快取與紀錄檔** | 程式旁邊的 `cache/` 和 `*.log` |
| **下載的圖片** | 程式旁邊的 `Comic/`，或你自己選的資料夾 |

- **請尊重著作權**：下載內容只供個人閱讀，請不要再散布，並遵守各網站的使用規定。
- **與網站無關**：MangaKit 是獨立專案，和支援的網站沒有任何合作關係。

---

## 致謝與授權

- **作者**：Gregory
- **8comic 解析**：程式碼是重新寫的，做法參考了 [WLComics](https://github.com/WebberLai/WLComics)、[keiyoushi/extensions-source](https://github.com/keiyoushi/extensions-source)（DM5 封面位置也參考自此）、[ComicGUISpider](https://github.com/jasoneri/ComicGUISpider)、[Comic-Toolbox](https://github.com/freedy82/Comic-Toolbox) 和 [ComicCrawler](https://github.com/eight04/ComicCrawler)
- **簡繁對照表**：整理自 [OpenCC](https://github.com/BYVoid/OpenCC)（Apache License 2.0）
- **授權**：以 [MIT License](LICENSE) 釋出。打包進去的第三方套件（包括 PySide6 / Qt）仍依各自的授權。
