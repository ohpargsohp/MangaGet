# MangaGet

### 四個網站一起找、一起抓，每一頁都檢查。

- **一鍵分流**：工作分散到三個網站，你不用乾等，也不會一直猛抓同一個網站
- **自動挑最新**：打名稱就好，四個網站比一比，用有最新話的那個
- **缺頁自己補**：每張圖都檢查，缺哪張只補哪張，抓到一半關掉也接得上
- **網站掛了不怕**：換一個接著追，抓過的不用重來，整個書架也能一次換
- **新話會提醒**：有新話標在封面上，按一下全部抓回來
- **平板也能看**：抓好的另存成 CBZ，要不要自動轉由你決定，原圖不會動

**免費、沒有廣告、不用註冊，解壓縮就能用。**

### [⬇️ 下載 Windows 版](https://github.com/ohpargsohp/MangaGet/releases/latest)

[使用說明](docs/GUIDE-TW.md)　·　[更新了什麼](https://github.com/ohpargsohp/MangaGet/releases)　·　[English](README.md)

---

## 一鍵分流，你省時間，網站也輕鬆

漫畫全排在同一個網站，你要等很久，那個網站也得一直被抓。按一下**分流**，MangaGet 就把工作分散到三個網站，還先告訴你大約要多久。

![重掃來源的畫面：一、看每個網站最新到第幾話；二、按「分流」；三、左下角寫出每個網站要抓幾話、大約幾分鐘](docs/balanced.png)

- **不猛抓同一個網站**：每個網站只負責一部分，預設一次只抓一部、抓完一話休息 2 秒。網站說忙，就先停下來等。
- **只分給夠新的**：比別人舊的網站不會分到，不用擔心少了話。
- **照速度分，不是硬分一樣多**：不然快的早就抓完，你還在等最慢的。
- **各抓各的**：每個網站自己一條隊伍，哪個慢了、掛了，都不會拖到別人。

**實際例子**：作者自己排隊的 709 話，估計從 69 分鐘縮短到 **28 分鐘**。

**怎麼用**：到**書架**按**重掃來源**，再按**分流**和**換上**。

<sub>時間是依作者電腦的實測速度估的，要看你的網路和網站忙不忙。DM5 是簡體，分到那裡的漫畫，剩下的話會是簡體。</sub>

---

## 用起來像這樣

![四個步驟：打名稱找漫畫、挑章節、下載、收進書架](docs/preview.png)

抓好的漫畫會變成一整面封面書架，滑鼠移上去就有劇情簡介。以前用別的工具抓的也能放上來，不會搬動你的檔案。

<sub>圖裡的漫畫名稱和封面都是假的，只是拿來示範。</sub>

---

## 背後怎麼運作

像一間有調度員的工廠：漫畫先排隊，調度員看哪個網站最新、哪個比較快，再把工作分下去。每一話都驗收過，才算完成。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/architecture-tw-dark.svg">
  <img src="docs/architecture-tw.svg" alt="架構圖：漫畫先排隊，分派給 DM5、8comic、Mangabz，各抓各的、互不等待；每一頁都核對過才收進書架，缺的只補缺的" width="960">
</picture>

<sub>這套做法借自 Kubernetes 的排程和工作佇列。想看細節：[開發文件](docs/DEVELOPMENT-TW.md#架構總覽)</sub>

---

## 三步就能開始

1. **[下載](https://github.com/ohpargsohp/MangaGet/releases/latest)** 最新版的 `MangaGet-v…-windows-x64.zip`，解壓縮到喜歡的地方，隨身碟也可以。
2. 點兩下 `MangaGet.exe`。第一次開如果跳出藍色警告，按**其他資訊 → 仍要執行**。
3. 打漫畫名稱，按**搜尋**，點兩下封面，挑好章節，按**下載**。

> 會跳藍色警告，是因為這個程式沒有花錢買 Windows 的認證，不是偵測到病毒。解壓縮時請避開 `C:\Program Files`，那裡不讓程式存設定。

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

**手機或 Mac 能用嗎？**<br>
不行，只有 Windows 10 以上的 64 位元電腦可以用。

**怎麼更新？**<br>
有新版時左邊會出現**更新**按鈕，按一下就會下載、換成新版再打開，書架和設定都會留著。換不成會自動退回舊版。<br>v28 以前沒有這個按鈕，要先關掉 MangaGet，把新版的檔案蓋過去一次。

**它會蒐集我的資料嗎？**<br>
不會。不用帳號，書架和紀錄都只存在你的電腦。它只會連到漫畫網站，另外每天最多問一次 GitHub 有沒有新版，這個可以關掉；按了更新才會下載。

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

| 想做的事 | 看這裡 |
| :--- | :--- |
| 加一個新網站（簡單的不用寫程式） | [使用說明：新增網站](docs/GUIDE-TW.md#新增網站要懂一點網頁) |
| 了解內部怎麼運作 | [開發文件](docs/DEVELOPMENT-TW.md) |
| 跑測試（用假網站，不會連到真的） | `python -m tests` |
| 打包成免安裝版 | 先 `pip install pyinstaller`，再執行 `build.bat`，成品在 `dist\MangaGet\` |

</details>

## 致謝與授權

**誰做了什麼**

- **Gregory**（作者）：決定要做什麼、怎樣才算好用，每一版都由他拍板。像 Kubernetes 一樣把漫畫分派給各網站、每個網站互不等待、整個書架一次重掃來源，都是他的主意。他用自己的書架實際跑，抓出自動測試抓不到的設計問題。
- **Claude**（Anthropic 的 AI 助理）：依照他的方向，把想法做成程式。程式碼、自動測試、打包、說明文件、翻譯和圖，都是它做的。

**參考與授權**

- **8comic 解析**：程式碼是重新寫的，做法參考了 [WLComics](https://github.com/WebberLai/WLComics)、[keiyoushi/extensions-source](https://github.com/keiyoushi/extensions-source)、[ComicGUISpider](https://github.com/jasoneri/ComicGUISpider)、[Comic-Toolbox](https://github.com/freedy82/Comic-Toolbox) 和 [ComicCrawler](https://github.com/eight04/ComicCrawler)
- **DM5 解析**：一次取得整話圖片的做法參考 [ComicCrawler](https://github.com/eight04/ComicCrawler)；直接讀取章節頁圖片的做法與封面位置，參考 [keiyoushi/extensions-source](https://github.com/keiyoushi/extensions-source)
- **CBZ 書籍資訊**：採用源自 ComicRack 的 `ComicInfo.xml` 格式
- **簡繁對照表**：整理自 [OpenCC](https://github.com/BYVoid/OpenCC)（Apache License 2.0）
- **授權**：以 [MIT License](LICENSE) 釋出。打包進去的第三方套件（包括 PySide6 / Qt）仍依各自的授權。
