# MangaGet

### 把喜歡的漫畫整部抓回家，沒有網路也能看。

MangaGet 是 Windows 電腦上的漫畫下載器。打上漫畫名稱，挑好要哪幾話，按下載，剩下的交給它。漫畫會一話一個資料夾，整整齊齊存在你的電腦裡。

**免費、沒有廣告、不用註冊，解壓縮就能用。**

### [⬇️ 下載 Windows 版](https://github.com/ohpargsohp/MangaGet/releases/latest)

[使用說明](docs/GUIDE-TW.md)　·　[更新了什麼](https://github.com/ohpargsohp/MangaGet/releases)　·　[English](README.md)

![四個步驟：打名稱找漫畫、挑章節、下載、收進書架](docs/preview.png)

<sub>圖裡的漫畫名稱和封面都是假的，只是拿來示範。</sub>

---

## 這些麻煩，它幫你處理

| 你可能遇過 | 有了 MangaGet |
| :--- | :--- |
| 只記得漫畫叫什麼，不知道去哪裡找 | 打名稱就好，**四個網站一起幫你找**，簡體、繁體都行 |
| 看到精彩的地方，才發現少了幾頁 | **每一張圖都檢查過**，少了哪張就只補哪張 |
| 每個網站快慢、新舊都不一樣 | **自動挑最適合的**：先看誰有最新話，再照你排的順序 |
| 追到一半，網站掛了 | **換個網站接著追**，抓過的不用重來，整個書架也能一次換 |
| 每天一個一個去看有沒有更新 | **有新話會標在封面上**，按一下全部抓回來 |
| 漫畫存了一堆，忘了哪部在演什麼 | 變成一整面**封面書架**，滑鼠移上去就有劇情簡介 |
| 下載到一半要出門 | **直接關掉就好**，下次按一下從斷掉的地方繼續 |

以前用別的工具抓的漫畫也能放上書架，不會搬動你的檔案。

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
有新版時左邊會提醒你。關掉 MangaGet，把新版的檔案蓋過去就好，書架和設定都會留著。

**它會蒐集我的資料嗎？**<br>
不會。不用帳號，書架和紀錄都只存在你的電腦。它只會連到漫畫網站，另外每天最多問一次 GitHub 有沒有新版，這個可以關掉。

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

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/architecture-tw-dark.svg">
  <img src="docs/architecture-tw.svg" alt="MangaGet 架構圖：貼上網址或檢查書籤後，依序解析、下載、核對；有缺的圖會回到下載補齊" width="960">
</picture>

</details>

## 致謝與授權

- **作者**：Gregory
- **8comic 解析**：程式碼是重新寫的，做法參考了 [WLComics](https://github.com/WebberLai/WLComics)、[keiyoushi/extensions-source](https://github.com/keiyoushi/extensions-source)（DM5 封面位置也參考自此）、[ComicGUISpider](https://github.com/jasoneri/ComicGUISpider)、[Comic-Toolbox](https://github.com/freedy82/Comic-Toolbox) 和 [ComicCrawler](https://github.com/eight04/ComicCrawler)
- **簡繁對照表**：整理自 [OpenCC](https://github.com/BYVoid/OpenCC)（Apache License 2.0）
- **授權**：以 [MIT License](LICENSE) 釋出。打包進去的第三方套件（包括 PySide6 / Qt）仍依各自的授權。
