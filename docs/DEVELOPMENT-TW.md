# MangaKit 開發文件

> 給要改程式、加新網站，或想知道內部怎麼運作的人看。只想下載漫畫的話，看 [README-TW.md](../README-TW.md) 就夠了。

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

第 3 層是設定檔的能力天花板。像 DM5 這種把圖片網址包在混淆 JS 裡的，沒有任何 schema 表達得了，所以保留 plugin 機制。`plugins/dm5.py` 內含一個純 Python 的 Dean-Edwards packer 解包器，免 JS 引擎依賴。

## 自動測試（v15 起）

```
python -m unittest discover -s tests -t .
```

不需要額外套件，也不會連到真的網站（`tests/helper.py` 會在本機開一個假網站）。改完程式先跑這個，再用下面的冒煙測試確認真的網站。

| 檔案 | 測什麼 |
|------|--------|
| `tests/test_storage.py` | 書籤、歷史、設定寫到一半斷電能不能救回 |
| `tests/test_images.py` | 壞圖判斷、`.done` 標記、舊標記升級 |
| `tests/test_download.py` | 完整下載流程：斷線、404、降速、停止、連線重用 |
| `tests/test_dm5.py` | DM5 三種拿網址的方法、什麼時候換下一種，並數每種情況送出幾次請求 |
| `tests/test_updates.py` | 書籤更新：怎樣才算新的一話、失敗處理、檢查間隔 |
| `tests/test_window.py` | 主視窗：任務清單關掉再開、書籤標示、檢查途中關閉 |
| `tests/test_shelf.py` | 書架話數、下載順序、特殊檔名、新版提醒、忙線時不連網 |
| `tests/test_i18n.py` | 中英文介面：有沒有漏翻、切換後對不對、最小視窗放不放得下 |
| `tests/test_app.py` | 內建檔案放置、刪掉的網站不復活、網站卡住時能關閉 |

## 冒煙測試

```
python smoke_test.py                      # 僅測章節清單解析
python smoke_test.py <URL> --images       # 連圖片解析一起測
```

Exit code 0=通過 1=失敗，可串進批次腳本。

## 新增一個站台（無反爬的簡單站）

1. 複製 `sites/_example.yaml` 為 `sites/mysite.yaml`
2. 填 `url_patterns`、`list_container`、`list_item`、`image_selector`
3. `enabled: true`，存檔，重啟或按 GUI「重新載入」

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

設定頁「各網站的開關與速度」，存在 `settings.json` 的 `site_speed`，不會改動 `sites/*.yaml`：

| 項目 | 範圍 | 預設 | 說明 |
|------|------|------|------|
| 同時抓圖 | 1–16 | 4 | 整個網站合計同時下載幾張圖，不管同時下載幾部 |
| 同時查網址 | 1–8 | 3 | 同上，只有要逐頁查網址的站（DM5 的老方法）才有 |
| 每話休息 | 0–60 秒 | 2 | 下載完一話，休息多久再下載下一話；已下載過而跳過的話不用休息 |

有失敗時會先逐一補做，並把這個任務之後的數量減半（404 除外，那是網站沒有這張圖）。`mangakit.log` 的「章節完成」會分別記錄查網址與下載各花幾秒。

## 對網站溫和（v18 起）

同一個網站的所有任務共用一個 `core/http_gateway.py` 的 `SiteGate`，每個請求都從這裡過。v20 起，讀章節清單、檢查書籤、抓封面也走同一個閘門（`dl.gate_of(站台代號)`）；網站正要求暫停時按「解析」，會直接說要等幾秒：

| 狀況 | 程式怎麼做 |
|------|------------|
| 網站回 429／503 並附 `Retry-After` | 照它說的時間等，期間整個網站暫停（`gate.hold`） |
| 要等超過 5 分鐘（`MAX_HOLD`） | 不在原地等，任務直接停下來並說明要等多久；時間沒到，重按開始也不會再敲門 |
| 一話裡連續 5 張抓失敗（`IMAGE_GIVE_UP`） | 剩下的不再送出，這話先放棄 |
| 連續 3 話失敗（`GIVE_UP_AFTER`） | 任務先停在「部分完成」。只算連不上、忙線、403；網站沒放某幾話不算，後面照常下載 |

plugin 作者：要同時查多頁時，宣告 `PARALLEL_LOOKUP = True` 並用 `gw.map(fn, items)`（`fn(gw, item)`），不要自己開執行緒；
被網站拒絕時呼叫 `gw.slow_down()`。`postprocess()` 可能被多條執行緒同時呼叫，請勿共用可變狀態。

## 怎麼判斷一章「下載完整」（v9 起）

整章每一張圖都確認在硬碟上之後，才會在章節資料夾寫一個隱藏的 `.done` 標記。

| 資料夾狀態 | 程式怎麼做 |
|------------|------------|
| 有 `.done`，圖也都在 | 直接跳過，不連網 |
| 有圖、沒有 `.done`（舊版下載的，或中途中斷） | 問網站應有幾張；齊了就補上標記，缺了只補缺的 |
| 有 `.done`，但是 v14 以前蓋的 | 補檢查一次每張圖的結尾；沒問題就升級標記，有半張圖就只重抓那張 |
| 網站只缺一兩張（確認兩次都是 404） | 照樣蓋 `.done`，缺的頁碼記在 `site_missing`，之後不再重試，也不降速 |
| 網站問不到張數（下架、改版） | 舊圖保留不動，列為「未確認齊全」 |

只要有一章沒確認齊全，任務狀態就是「部分完成」，章節名稱會列在日誌；按「補齊缺圖」或「全部開始」只會補沒齊的。
想強制重新核對某一章（包括網站後來補上缺圖），刪掉該資料夾的 `.done` 即可。
缺的張數超過一成時多半是網址過期或網站改版，一律當作沒下載完，不會蓋 `.done`。

圖片是否完整由 `core/image_check.py` 判斷：只看頭尾、不解碼。網站沒說檔案多大、結尾又不見時會重抓一次；兩次完全相同，代表網站上的原檔就是那樣，照存。

plugin 作者：`resolve()` 可回傳 `core.parser_engine.ImageList(urls, expected=總張數)`，核心才分得出「查到一半斷掉」；

`resolve()` 多收一個 `have=frozenset()` 參數的話，核心會傳入硬碟上已有的頁碼：這些頁可以不查，網址放空字串（位置要留著），`expected` 一定要給。
v17 的 `count_images(gw, cfg, chapter_url)` 仍然支援，但有 `have` 就不需要。這些都是選用，回傳一般 list 的舊 plugin 照常可用。

## 存檔與內建檔案（v15 起）

- **JSON 一律用 `core/safe_json.py` 讀寫**，不要直接 `write_text()`。它會先寫暫存檔再換名，並保留 `.bak`；檔案壞了自動改讀備份，壞檔留成 `.broken`。
- **內建的 `sites/`、`plugins/` 檔案只會放一次**，放過哪些記在各資料夾的 `_installed.json`。使用者刪掉的不會再補回來；日後新增的內建檔案仍會放進去。
- **需要等待時用 `gw.cancel.wait(秒數)`**，不要用 `time.sleep()`，這樣按停止或關閉視窗才能馬上中斷。

## 書籤更新與任務清單（v16 起）

| 檔案 | 負責什麼 |
|------|----------|
| `core/updates.py` | `UpdateBook` 記住看過哪些話（存 `updates.json`）；`UpdateChecker` 在背景一部一部讀章節清單 |
| `core/task_store.py` | 把沒下載完的任務存進 `tasks.json`，重開時放回清單 |

- **怎樣算新的一話**：網址路徑和話名都沒看過才算。第一次檢查沒有比較對象，只先記住目前有哪些話。「看過」只增不減，網站偶爾只回一半清單也不會誤報。
- **對網站客氣一點**：同一網站兩部之間隔 3 秒（`SITE_PAUSE`），連續失敗 3 次這一輪就不再問，自動檢查間隔 6 小時（`CHECK_EVERY`）。
- **還原的任務不會自己開始**，要使用者按「繼續下載」。站台設定不見時，任務會先原樣保留，設定回來後重開就會出現。
- 新站台不用做任何事就支援更新檢查，它用的就是平常讀章節清單的 `parse_chapter_list()`。

## 中英文介面（v17 起）

| 檔案 | 負責什麼 |
|------|----------|
| `core/lang_en.py` | 中文原文 → 英文的對照表 |
| `core/i18n.py` | `tr()`：把原文換成目前的語言 |
| `gui/lang.py` | 讓畫面元件跟著語言走，切換時不必重開 |

程式裡一律寫中文，要給人看的文字這樣處理：

- **一般訊息**：`tr("已選 {n} 話", n=3)`。會變動的內容用 `{名稱}` 傳，不要用 f-string 先組好，否則查不到對照。
- **畫面上的固定文字**：`label("設定")`、`button("下載", …)` 直接寫中文就好；之後要改字用 `put(元件, "…", n=3)`，不要用 `setText()`，切換語言時才會跟著變。
- **任務說明**：用 `task.say("…", n=3)`，存的是原文，換語言或重開後都能重新翻譯。
- **漫畫名、話名絕對不要翻譯**，它們會變成資料夾名稱。
- 只寫進 `mangakit.log` 的診斷（`log.info(...)`）維持中文。

漏翻時 `tests/test_i18n.py` 會列出檔名和行號。plugin 可以 `from core.i18n import tr`；沒有對照的文字會原樣顯示，不會出錯。
改了內建 plugin，記得把舊檔的 SHA-256 加進 `main.py` 的 `_OLD_BUILTIN`，使用者蓋上新版時才會換新。

## 版本、打包與發布（v20 起）

| 檔案 | 負責什麼 |
|------|----------|
| `core/__init__.py` | `VERSION`，發布新版時只改這裡 |
| `core/version.py` | 每天最多問一次 GitHub 最新是第幾版 |
| `MangaKit.spec` | 打包設定；`UNUSED_MODULES`、`UNUSED_LIBS` 是拿掉的東西 |
| `tools/release.py` | 打包、放授權檔、真的打開來檢查、壓成 zip |
| `requirements-build.txt` | 打包用的固定版本；換版本時 `licenses/` 要一起更新 |
| `.github/workflows/windows.yml` | 在 GitHub 的 Windows 上做同樣的事 |

發布新版：改 `VERSION` → 推到 `main` → 推同號的標籤（例如 `git tag v21`、`git push origin v21`）。
GitHub 會測試、打包，建立一份**草稿** Release 並放好 zip；看過沒問題再按 Publish，使用者才看得到。

打包後少了某個檔案時，先看 `MangaKit.spec` 是不是把它拿掉了。用到新的 Qt 模組（例如 QtNetwork）也要從清單裡移除。

## 介面與封面（v10 起）

| 檔案 | 負責什麼 |
|------|----------|
| `gui/theme.py` | 深淺兩套配色、樣式表、圖示、陰影、程式標誌。改顏色只動這裡 |
| `gui/widgets.py` | 共用小元件：文字、按鈕、滑動開關、數字調整、章節格 |
| `gui/shelf.py` | 書架（封面牆）和漫畫頁最上面的橫幅 |
| `gui/task_cards.py` | 任務卡：正在抓的大卡、排隊中和已結束的一行卡 |
| `gui/saved.py` | 背景數「硬碟上有幾話」（看 `.done` 標記），書架用 |
| `gui/covers.py` | 背景抓封面、快取在 `cache/covers/`（可隨時整個刪掉，會自動重建） |
| `gui/settings_pages.py` | 設定與站台管理兩頁 |
| `gui/main_window.py` | 其他四個分頁與整體操作 |

書架風（v19）的幾個約定：

- **每頁只有一個實心的主按鈕**（`name="primary"`）。其他用預設的灰底、`text`（沒有底色）或 `link`（藍字）。
- **左右對齊**：頁面邊界是 `MARGINS`，標題列右邊留 `EDGE`；可捲動的內容用 `scroll_area()`，捲軸出現時寬度才不會跳。
- **封面上的按鈕是畫出來的**，不是真的元件，點擊位置由 `CoverWall.action_rects()` 決定；鍵盤用 Enter 和選單鍵。
- **任務換區時換一張新卡**（`group_of()`：`run`／`wait`／`end`），卡片自己不會變形。
- **排隊順序就是下載順序**：執行緒池裡排的是號碼牌（`_NextTask`），輪到時才挑清單最上面還在等的任務。
- 使用者的螢幕可能很矮（1920×1080 放大 150% 只剩 1280×720），新增畫面時請用 860×560 檢查。

封面來源依序是：網站封面 → 已下載的第一頁 → 自動畫的網點封面。新站台不必設定就會自動猜；
猜不到時在 yaml 填 `cover_selector`，或在 plugin 提供 `cover_url(gw, cfg, comic_url)`。

## DM5（動漫屋）

依請求數由少到多有三種拿法，前一種不行才用下一種（`plugins/dm5.py`）：

1. **手機版網頁**：一頁就有整話的圖片網址，每話 1 次請求。
2. **一般版章節頁直接附圖**：條漫類才有。
3. **`chapterfun.ashx`**：老方法，每兩頁問一次；只缺幾頁時只問那幾頁。

手機版沒寫總頁數，所以每個任務的第一話、張數突然少一半以上的話、以及檔名不是從 1 開始的話，會多讀一次一般版來核對；對不上就整個任務不用手機版。

## 8comic（無限動漫）

貼漫畫頁網址即可，例如 `https://www.8comic.com/html/21689.html`。

- 圖片網址由網頁上一段每次都會改變數名稱的 JS 算出；`plugins/eightcomic.py` 用 `core/minijs.py`（純 Python 的迷你 JS 直譯器）照著執行，所以不怕改名，也不需要瀏覽器或 Node.js。
- 閱讀頁必須帶 `Referer: https://www.8comic.com/`，否則網站會回一頁不相干的文章。
- 只使用網站公開的閱讀頁；主站的 VIP 閱讀器不支援。
- 要求的話數不存在時，網站腳本會默默給最後一話的圖；plugin 會逐張核對漫畫編號、話數與頁碼，不符就當失敗，不會存錯圖。

`core/minijs.py` 可供其他 plugin 使用：`Interpreter({"函式名": python函式}).run(js原始碼)` 回傳全域變數。

## 已知限制

`plugins/dm5.py` 與 `plugins/eightcomic.py`（2026-12）都已在實站驗證可下載。第 3 層本質脆弱，會隨站台改版失效，這是所有漫畫爬蟲的共同宿命，非本架構特有。圖片數變成 0 時，日誌會印出診斷資訊。
