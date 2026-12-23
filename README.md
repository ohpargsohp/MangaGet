# MangaKit

Windows 桌面漫畫下載器，用 Python + PySide6 寫成，可打包成免安裝版。貼上漫畫主頁網址，就會列出所有章節供你挑選下載。

![MangaKit 畫面](docs/preview.png)

*截圖中的漫畫名稱與封面是測試用的假資料。*

| 支援的網站 | 網址範例 |
|---|---|
| DM5 動漫屋 | `https://www.dm5.com/manhua-…/` |
| 8comic 無限動漫 | `https://www.8comic.com/html/….html` |

- 逐張確認圖片齊全，中斷後只補缺的
- 每個網站可分開設定同時下載數，被網站擋下時自動降速
- 封面書架、書籤、下載歷史、深淺色介面
- 新增網站只要加一個設定檔，需要特殊處理的再寫一支 plugin

請尊重著作權，下載內容僅供個人閱讀。

## 為什麼是這個架構

延續重構 JComicDownloader 時得到的兩個核心教訓，並針對「新增/刪除可解析網站」這個需求做了外部化設計。

**站台設定外部化（本專案的主軸）。** 每個站台是 `sites/` 底下的一個 `.yaml` 檔。新增站台 = 複製 `_example.yaml` 改個名；停用 = `enabled: false`；刪除 = 刪檔。GUI 的「站台管理」分頁做的就是這件事的視覺化。路由不再依賴任何隱藏的 enum，而是對設定檔的 `url_patterns` 正則比對——可見、確定、版本可控。

**HTTP 出口政策單一控制點。** `core/http_gateway.py` 是所有請求的唯一出口，UA / Accept-Language / timeout / retry 只定義一次，站台可局部覆寫。這根治了舊架構「同一政策散落多處導致漂移」的老問題。

## Parser 的三層與可外部化程度

| 層 | 做什麼 | 在哪 | 可設定化 |
|----|--------|------|----------|
| 1 URL 路由 | 網址 → 選站台 | `sites/*.yaml` 的 `url_patterns` | 100% 純資料 |
| 2 章節清單 | 抓頁面 → 標題+連結 | `parser_engine` 讀 yaml（rss / html selector） | 多數宣告式 |
| 3 圖片位址 | 破解反爬、還原圖片直鏈 | `plugins/<site>.py` | 命令式，需寫程式 |

第 3 層是設定檔的能力天花板。像 DM5 的 `chapterfun.ashx` + 混淆 JS 這種反爬，沒有任何 schema 表達得了，所以保留 plugin 機制。`plugins/dm5.py` 內含一個純 Python 的 Dean-Edwards packer 解包器，免 JS 引擎依賴。

## 開發環境執行

```
pip install -r requirements.txt
python main.py
```

## 冒煙測試

```
python smoke_test.py                      # 僅測章節清單解析
python smoke_test.py <URL> --images       # 連圖片解析一起測
```

Exit code 0=通過 1=失敗，可串進批次腳本。

## 打包成免安裝版

```
pip install pyinstaller
build.bat
```

產出 `dist\MangaKit\`，整個資料夾複製到隨身碟即可。用 `--onedir` 而非 `--onefile`：啟動快、體積透明，且使用者能直接編輯 `dist\MangaKit\sites\` 底下的站台設定。

## 新增一個站台（無反爬的簡單站）

1. 複製 `sites/_example.yaml` 為 `sites/mysite.yaml`
2. 填 `url_patterns`、`list_container`、`list_item`、`image_selector`
3. `enabled: true`，存檔，重啟或按 GUI「重新載入設定」

需要破解反爬（第 3 層）的站台，另在 `plugins/` 寫一個 `resolve(gw, cfg, chapter_url)` 函式，並在 yaml 設 `image_plugin: mysite`。

## ⚠️ 外部熱插 plugin 的開發鐵律

本工具支援把新寫的 `.py` 直接丟進 `dist\MangaKit\plugins\`、免重打包即生效。但這是 frozen Python 應用，有兩條不可逾越的物理邊界：

1. **相依天花板**：執行期熱插的 plugin **只能** import Python 標準庫、以及打包內已存在的函式庫（`requests`、`beautifulsoup4`、`PyYAML`、`core.*`）。引用任何未打包的第三方庫（如 `pycryptodome`、`lxml`），使用者執行時會直接 `ModuleNotFoundError`。若新 plugin 需要新的第三方庫，必須把該庫加進打包環境並重新建置（放進原始碼樹的 `plugins/` 後跑 `build.bat`，`MangaKit.spec` 會於建置期自動掃描收錄）。
2. **併發模型**：plugin 一律維持同步阻塞式函式（在 worker 執行緒中被呼叫），**禁止**改寫為 `async/await`。若特定站台需要加速，由核心層以章內執行緒池實作安全並行，不動 plugin 介面。
3. **plugin 裡絕對不要碰 GUI**：`resolve()` 跑在背景下載執行緒。要輸出訊息一律用 `gw.log(...)`，它已保證執行緒安全（訊息會排隊交給主執行緒顯示）。不要 import PySide6、不要彈視窗。

建置相關：plugin 的 hiddenimports 由 `MangaKit.spec` 於建置期動態掃描產生（`_` 開頭檔案不收錄），`main.py` 與 `build.bat` 在新增 plugin 時**不需要**任何修改。

## 程式當掉時看哪裡

exe 旁邊有兩個日誌檔，回報問題時兩個都附上：

| 檔案 | 記錄什麼 |
|------|----------|
| `mangakit.log` | 一般流程：解析、下載進度、重試、每章記憶體用量，以及 Qt 自己的警告（`[Qt]` 開頭） |
| `mangakit_crash.log` | **C 層當機專用**。視窗無聲消失時，這裡會記下「當下每條執行緒正在跑哪一行程式」，通常一眼就能定位兇手 |

`mangakit_crash.log` 每次啟動只會多一行「=== 啟動 時間 ===」；底下若接著出現 `Fatal Python error`，就是那次當機的現場。

## 執行緒鐵律（v8 起）

背景執行緒（解析、下載 worker、plugin）**絕對不能直接碰任何畫面元件**。兩條安全的路：
1. 透過 signal，並以 `Qt.QueuedConnection` 連接到主視窗的方法。
2. 呼叫 `gw.log()` / `MainWindow._log()`——它已保證執行緒安全（寫檔＋排隊交給主執行緒顯示）。

v6 的「下載到一半視窗消失」正是因為第 2 條路當時沒有做到執行緒安全。

## 下載速度（v14 起各站分開設定）

設定頁「各站台的下載速度」，存在 `settings.json` 的 `site_speed`，不會改動 `sites/*.yaml`：

| 項目 | 範圍 | 預設 | 說明 |
|------|------|------|------|
| 同時抓圖 | 1–16 | 4 | 每話同時下載幾張圖 |
| 同時查網址 | 1–8 | 3 | 只有要逐頁查網址的站（DM5）才有 |

有失敗時會先逐一補做，並把這個任務之後的數量減半。`mangakit.log` 的「章節完成」會分別記錄查網址與下載各花幾秒。

plugin 作者：要同時查多頁時，宣告 `PARALLEL_LOOKUP = True` 並用 `gw.map(fn, items)`（`fn(gw, item)`），不要自己開執行緒；
被網站拒絕時呼叫 `gw.slow_down()`。`postprocess()` 可能被多條執行緒同時呼叫，請勿共用可變狀態。

## 怎麼判斷一章「下載完整」（v9 起）

整章每一張圖都確認在硬碟上之後，才會在章節資料夾寫一個隱藏的 `.done` 標記。

| 資料夾狀態 | 程式怎麼做 |
|------------|------------|
| 有 `.done`，圖也都在 | 直接跳過，不連網 |
| 有圖、沒有 `.done`（舊版下載的，或中途中斷） | 問網站應有幾張；齊了就補上標記，缺了只補缺的 |
| 網站問不到張數（下架、改版） | 舊圖保留不動，列為「未確認齊全」 |

只要有一章沒確認齊全，任務狀態就是「部分完成」，章節名稱會列在日誌；按「全部開始」只會補沒齊的。
想強制重新核對某一章，刪掉該資料夾的 `.done` 即可。

plugin 作者：`resolve()` 可回傳 `core.parser_engine.ImageList(urls, expected=總張數)`，核心才分得出「查到一半斷掉」；
另可提供 `count_images(gw, cfg, chapter_url)`，讓舊資料夾只花一次請求就能核對。兩者都是選用，回傳一般 list 的舊 plugin 照常可用。

## 介面與封面（v10 起）

| 檔案 | 負責什麼 |
|------|----------|
| `gui/theme.py` | 深淺兩套配色、樣式表、圖示、程式標誌。改顏色只動這裡 |
| `gui/widgets.py` | 章節格、封面牆、任務卡 |
| `gui/covers.py` | 背景抓封面、快取在 `cache/covers/`（可隨時整個刪掉，會自動重建） |
| `gui/main_window.py` | 六個分頁的版面與操作 |

封面來源依序是：網站封面 → 已下載的第一頁 → 自動畫的網點封面。新站台不必設定就會自動猜；
猜不到時在 yaml 填 `cover_selector`，或在 plugin 提供 `cover_url(gw, cfg, comic_url)`。

## 8comic（無限動漫）

貼漫畫頁網址即可，例如 `https://www.8comic.com/html/21689.html`。

- 圖片網址由網頁上一段每次都會改變數名稱的 JS 算出；`plugins/eightcomic.py` 用 `core/minijs.py`（純 Python 的迷你 JS 直譯器）照著執行，所以不怕改名，也不需要瀏覽器或 Node.js。
- 閱讀頁必須帶 `Referer: https://www.8comic.com/`，否則網站會回一頁不相干的文章。
- 只使用網站公開的閱讀頁；主站的 VIP 閱讀器不支援。
- 要求的話數不存在時，網站腳本會默默給最後一話的圖；plugin 會逐張核對漫畫編號、話數與頁碼，不符就當失敗，不會存錯圖。

`core/minijs.py` 可供其他 plugin 使用：`Interpreter({"函式名": python函式}).run(js原始碼)` 回傳全域變數。

## 已知限制

`plugins/dm5.py` 已在實站驗證可下載（2026-10）；`plugins/eightcomic.py` 以網站 2026-11 的真實頁面存檔驗證。第 3 層本質脆弱，會隨站台改版失效，這是所有漫畫爬蟲的共同宿命，非本架構特有。圖片數變成 0 時，日誌會印出診斷資訊。

## 致謝

8comic 的解析做法參考了以下開源專案，程式碼為重新撰寫：

- [WebberLai/WLComics](https://github.com/WebberLai/WLComics)
- [keiyoushi/extensions-source](https://github.com/keiyoushi/extensions-source)（DM5 封面位置也參考自此）
- [jasoneri/ComicGUISpider](https://github.com/jasoneri/ComicGUISpider)
- [freedy82/Comic-Toolbox](https://github.com/freedy82/Comic-Toolbox)
- [eight04/ComicCrawler](https://github.com/eight04/ComicCrawler)
