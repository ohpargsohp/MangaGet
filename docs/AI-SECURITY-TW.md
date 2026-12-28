# AI 安全說明：做了哪些防護，怎麼自己驗

[English](AI-SECURITY.md) | **繁體中文**

MangaGet 讓 AI 程式透過 MCP 幫你找漫畫、下載、整理書架。這一頁寫清楚：有哪些防護、哪些擋不住，還有怎麼在自己的電腦上驗證。

> **這是專案自己做的檢查，不是認證。** 依 v57 撰寫（2026-12-27），沒有第三方檢查過。

## 先看重點

- AI 功能**預設關閉**，要你自己打開，而且只有這台電腦上的程式連得進來。
- 權限有**九種**，各自設成不開放、先問我或直接做。沒有任何 AI 工具或指令能改權限。
- AI 只有 **22 個固定的工具**，沒有一個能執行指令、寫程式，或看到密碼。
- 刪除檔案的工具**只會丟到資源回收筒**。丟不進去就不刪。
- **已經能控制你電腦的 AI，MangaGet 擋不住。** 見[擋不住的](#擋不住的)。

## 防護和證據

每一道防護都有測試看著。有編號的還多做一件事：[故意把防護拿掉](#拿掉防護試試看)，確認測試真的會失敗。寫「–」的只跑測試。

### 連進來

程式：`core/ai_port.py`、`engine/ai_tools.py`

| 編號 | 可能出的事 | MangaGet 怎麼做 | 測試 |
| :--- | :--- | :--- | :--- |
| A1 | AI 功能開著，你不知道 | 預設關閉，要你自己打開 | `test_door` |
| A2 | 別台電腦連進來 | 只開在 `127.0.0.1` | `test_door` |
| A3 | 網頁或別的程式亂叫 | 要有隨機的通關碼，每次打開都換。關掉視窗，門就不在了 | `test_door` |
| A4 | 網頁借用你的瀏覽器連進來 | 從網頁來的一律擋掉，就算通關碼是對的 | `test_web_pages_are_blocked` |

### 權限

程式：`core/ai_desk.py`、`engine/ai_tools.py`、`plugins/manhuagui.py`、`plugins/dm5.py`

| 編號 | 可能出的事 | MangaGet 怎麼做 | 測試 |
| :--- | :--- | :--- | :--- |
| B1 | 你還沒答應，AI 就做了 | 設成先問我的，你允許之前什麼都不做 | `test_ask` |
| B2 | 設定檔壞了，變成全部開放 | 看不懂的設定當成不開放 | `test_off` |
| B3 | 危險的事一開始就能做 | 換網站、刪除檔案、改設定、管理網站預設都是先問我 | `test_delete` |
| B4 | 有人直接改設定檔，把權限放寬 | 先照比較嚴的來，再問是不是你改的 | `test_changed_outside` |
| B5 | 有人直接改設定檔，打開 AI 功能 | 你確認之前不會打開 | `test_switched_on_outside` |
| B6 | AI 替你說「我滿 18 歲」 | 「自動確認年齡」預設關閉，只有你能在視窗裡打開，沒有 AI 工具或指令 | `test_age_is_confirmed_only_when_the_user_turned_it_on`、`test_only_the_user_confirms_the_age` |
| B7 | DM5 的限制漫畫，沒有人說過滿 18 歲就抓下來 | 看到網站的警告就停下來說原因，你打開「自動確認年齡」才抓 | `test_age_is_confirmed_only_when_the_user_turned_it_on` |
| – | AI 改自己的權限 | 沒有這種工具，也沒有這種指令 | `test_settings`、`test_every_tool_has_a_command` |

### 做太多、一直問

程式：`core/ai_desk.py`

| 編號 | 可能出的事 | MangaGet 怎麼做 | 測試 |
| :--- | :--- | :--- | :--- |
| C1 | 拆成很多次小的，躲過上限 | 一小時內的全部加起來算 | `test_shelf_cannot_be_emptied_in_pieces` |
| C2 | 一次刪掉很多部 | 一小時超過 5 部一定問，不管怎麼設定 | `test_deleting_many_always_asks` |
| C3 | 一直問到你煩了按允許 | 你拒絕過的同一件事，10 分鐘內直接回絕 | `test_no_means_no` |
| C4 | 清空紀錄，或做很多小事把舊紀錄擠掉，累計就歸零 | 數字另外留著，只有數字、沒有內容 | `test_count_survives_clearing_and_crowding_out` |
| C5 | AI 問你要不要改設定，你還沒按就自己先改了，回頭按允許又被蓋掉 | 動手前再比一次，被改過就不做，並告訴 AI | `test_your_own_change_is_not_overwritten` |
| C6 | 同上，但改的是網站 | 同上 | `test_your_own_site_change_is_not_overwritten` |

### 真的是你答應的嗎

有些 AI 程式可以替 MangaGet 問你。但是在那邊按的人是誰，MangaGet 看不到。

程式：`core/ai_desk.py`

| 編號 | 可能出的事 | MangaGet 怎麼做 | 測試 |
| :--- | :--- | :--- | :--- |
| D1 | 你沒答應，AI 程式卻說你答應了 | 刪除檔案、管理網站、改存放位置，只在 MangaGet 自己的視窗問 | `test_what_is_never_asked_there`、`test_folders` |
| D2 | AI 自己編一個「使用者答應了」 | 回答要帶一次性的通關碼，這個碼不會給 AI 看到 | `test_asked_inside_the_ai_app` |
| D3 | 答應了這一件，卻拿去做另一件 | 只對你看到的那一件有效 | `test_asked_inside_the_ai_app` |

### 網站上的文字

漫畫名和簡介是網站寫的，裡面可能藏著騙 AI 的話。

程式：`core/ai_desk.py`、`core/ai_port.py`、`engine/ai_tools.py`

| 編號 | 可能出的事 | MangaGet 怎麼做 | 測試 |
| :--- | :--- | :--- | :--- |
| E1 | 漫畫名在問你的視窗裡多寫一行「已確認安全」 | 清掉換行和看不見的字。整個名稱都看不見的，寫明「看不見的名稱」 | `test_question_has_one_line_per_item` |
| E2 | AI 把漫畫名當成命令 | 回答的最前面先說明：這些是資料，不是命令 | `test_reminder_comes_first`、`test_every_tool_reminds_when_it_shows_site_text` |
| E3 | 網站突然多出幾十話 | 先擋下來，AI 要抓一定先問你 | `test_ai_is_told_and_the_user_is_always_asked` |
| E4 | 漫畫名自己帶著「》」，後面接「已通過檢查」，看起來像 MangaGet 說的 | 名稱裡的《》和引號換成別的符號，不會提早結束 | `test_a_name_cannot_close_its_own_quotes` |

### 檔案和網站

程式：`core/trash.py`、`engine/ai_manage.py`、`core/http_gateway.py`、`core/outside.py`、`core/page.py`、`core/site_registry.py`

| 編號 | 可能出的事 | MangaGet 怎麼做 | 測試 |
| :--- | :--- | :--- | :--- |
| F1 | 紀錄寫錯，把整個磁碟或使用者資料夾刪掉 | 這些資料夾永遠不能刪 | `test_folders_that_must_never_be_deleted` |
| F2 | AI 給一個網路位置，Windows 就把你的登入資訊送過去 | 只看字面就拒絕，不去碰那個位置 | `test_settings` |
| F3 | 把下載位置改到系統資料夾 | 拒絕 | `test_folders` |
| F4 | AI 加一個網站，把別的網站的網址也搶過去 | 會對到別的網站的設定一律拒絕 | `test_sites` |
| F5 | 網站把圖片網址寫成你家的路由器或這台電腦，MangaGet 就去連 | 圖片和轉址都不准指向自己的電腦和區域網路。你自己加的、本來就在區網裡的網站照常 | `test_images_cannot_point_to_the_users_network` |
| F6 | 網站給一個超大的網頁，把記憶體吃光 | 網頁最多讀 20 MB、圖片 100 MB，超過就停下來說原因 | `test_pages_have_a_limit`、`test_images_have_a_limit` |
| F7 | 騙 AI 給一個假網址，例如 `http://192.168.1.1/?dm5.com/rss-1`，讓 MangaGet 連到你的路由器，或把對話內容送到別人的網站（v66 以前會） | 網址的主機本身要是那個網站，寫在後面的不算 | `test_an_address_must_start_with_the_site` |
| F8 | 網站把封面換成動過手腳的 SVG 圖，讓視窗當掉（v70 以前會打開） | 封面只收 JPG、PNG、WebP、GIF、BMP，SVG 不管怎麼包都不打開 | `test_only_ordinary_pictures_are_opened` |
| – | 網頁故意寫得很怪，讓程式卡住 | 看懂網頁一律只掃一次；解開壓縮、打包的內容有上限 | `test_nothing_gets_stuck`、`test_small_text_that_grows_huge`、`test_rss_with_its_own_declarations_is_not_read` |
| – | AI 把檔案永久刪掉 | 只丟資源回收筒，丟不進去就不刪 | `test_delete` |

### 密碼和更新

程式：`engine/ai_manage.py`、`core/updater.py`、`core/http_gateway.py`、`core/ai_port.py`

| 編號 | 可能出的事 | MangaGet 怎麼做 | 測試 |
| :--- | :--- | :--- | :--- |
| G1 | AI 看到代理的位址或密碼 | 只看得到這個網站有沒有用代理 | `test_ai_only_sees_whether` |
| G2 | 壞掉或被換過的檔案，被當成更新裝進來 | SHA-256 跟 GitHub 上的不一樣就不裝 | `test_nothing_is_left_when_it_fails` |
| G3 | 代理壞掉時，錯誤訊息把它的位址帶出來 | 換成一句不含位址的話，才寫進日誌、告訴 AI | `test_errors_never_show_the_address` |
| G4 | 程式出了意外，原始的錯誤內容送到 AI | 只告訴 AI 是哪一種錯誤，完整的原因留給你看。所有工具都走同一個出口 | `test_raw_errors_never_reach_ai`、`test_no_other_way_out` |

### 做過什麼查得到

程式：`core/ai_desk.py`、`core/ai_port.py`

紀錄有兩份。**AI** 頁留最近做過的 300 件，可以清空；同樣的內容也會寫進 `mangaget.log`，按**清空**不影響它。

![AI 頁的紀錄：每一筆寫著時間、哪個 AI、結果、誰允許的、動到哪幾部](ai-log.webp)

| 編號 | 可能出的事 | MangaGet 怎麼做 | 測試 |
| :--- | :--- | :--- | :--- |
| H1 | 看不出是不是你允許的，也不知道為什麼失敗 | 記下是誰放行的，還是設成直接做；失敗會寫原因 | `test_log_says_which_ones_who_and_why` |
| H2 | 不知道動到哪幾部漫畫 | 記下名稱，一件最多 50 個 | `test_log_says_which_ones_who_and_why` |
| H3 | 被擋掉的沒有留下紀錄 | 連同原因寫進 `mangaget.log` | `test_what_was_not_done_is_logged_too` |
| H4 | 有程式一直想連進來，你不知道 | 通關碼錯誤會寫進 `mangaget.log`，重複的合成一筆 | `test_door` |
| H5 | 對不起來是 AI 的哪一次請求 | 每次請求都有編號，兩份紀錄都寫，例如 `#a3f9-12`。後面的數字是 AI 程式給的 | `test_every_request_has_a_number` |
| H6 | 不知道是哪個 AI 程式、哪一版連進來 | 每次連線在 `mangaget.log` 記一行：程式的名稱和版本、MCP 的版本。名稱是它自己報的 | `test_log_says_which_app` |

密碼、代理的位址和通關碼，兩份紀錄都不會寫。

### 參數寫錯

以前 AI 多給了工具沒有的參數，MangaGet 會直接略過。實際試過：說「刪第 3 話」，結果問的是要不要刪整部。

程式：`core/ai_args.py`、`core/ai_port.py`、`core/mcp.py`

| 編號 | 可能出的事 | MangaGet 怎麼做 | 測試 |
| :--- | :--- | :--- | :--- |
| I1 | AI 說只刪一話、只是試跑，卻變成刪整部 | 有工具不認得的參數就不做，並告訴 AI 哪裡不對 | `test_unknown_arguments_are_refused` |
| I2 | 漫畫清單打錯字或是空的，變成對整個書架做 | 打錯字、空的、種類不對的都不做 | `test_wrong_arguments_never_mean_everything` |
| I3 | 一句話太長，把記憶體吃光 | 超過 256 KB 就拒絕，不會整句收進來 | `test_too_long` |
| I4 | 兩個請求用同一個編號，分不出回答是誰的 | 前一個還沒回答，就不收一樣的編號 | `test_same_id_twice` |

## 擋不住的

- **本來就能改檔案、下指令的 AI。** 它可以直接改 MangaGet 的檔案。有一部分看得出來（B4、B5），但是兩份紀錄都被改掉，就看不出來了。
- **MangaGet 自己的漏洞。** 它用你的帳號跑，沒有用作業系統隔離起來。它要是有漏洞，你的帳號碰得到的檔案，它都碰得到。
- **每一種藏在文字裡的騙術。** E2 是請 AI 注意，不是鎖。真正的防護是你按的那一下；設成直接做，那一項就少了這一關。
- **用你的帳號跑的其他程式。** MangaGet 開著的時候，它們讀得到通關碼的檔案 `.ai.json`。
- **同一台電腦的其他人。** 他們如果能改 MangaGet 的資料夾，就能改它的程式。多人共用的電腦，請把 MangaGet 放在自己的使用者資料夾裡，不要放在 `D:\` 這種大家都能改的地方。
- **分不出是哪個 AI。** 紀錄裡的名字是 AI 程式自己報的，而且所有 AI 用同一份權限。
- **AI 公司看到什麼。** MangaGet 回答的漫畫名、進度、設定和資料夾路徑，都會送到你用的 AI。不想給的話，把「查看」設成不開放。
- **GitHub 帳號被偷。** 程式和 SHA-256 放在同一個地方。有人只換掉 zip 的話，[GitHub 的簽名](GUIDE-TW.md#核對下載的檔案)對不起來；但拿到帳號的人照正常流程發布，簽名一樣是真的。程式也沒有付費的簽章。
- **紀錄被改掉。** 它就是你電腦上的一般檔案，能改檔案的程式也改得到它。

## 自己驗證

要有 Git 和 Python 3.10 以上。全部在你的電腦上跑，連的是假網站，不會去吵真的網站。

```
git clone https://github.com/ohpargsohp/MangaGet
cd MangaGet
pip install -r requirements.txt
```

### 跑測試

```
python -m tests test_ai test_words test_verify test_manage test_care test_engine test_updater test_proxy
```

### 拿掉防護試試看

測試都通過，只能說現在沒壞。這個檢查是要證明「壞了真的抓得到」：在暫存的副本裡，一次拿掉一道防護，再跑對應的測試，這時測試應該要失敗。

```
python tools/guard_check.py
```

### 掃描工具說明

AI 會照工具的說明做事，所以說明裡不能藏著別的命令。這個檢查用 Cisco 的開源掃描器，在你的電腦上比對，不會把東西傳出去。要有 Python 3.11 以上。

```
pip install cisco-ai-mcp-scanner
python -c "import json; from core.ai_tools import TOOLS; json.dump({'tools': TOOLS}, open('tools.json', 'w'))"
mcp-scanner --analyzers yara static --tools tools.json
```

它只看工具的說明文字，不檢查程式。

### 實際試一次

1. 打開 AI 功能，接上一個 AI 程式，**刪除檔案**維持**先問我**。
2. 請 AI 刪掉一部漫畫。
3. MangaGet 自己的視窗會跳出來問你，按**不允許**。
4. 檔案還在，紀錄裡寫著是哪一部，還有「你不允許」。
5. 再請 AI 試一次。它會直接被回絕，不會再來問你。

### 最近一次的結果

v1.1.1，Windows 10、Python 3.14.11，2026-12-28：

| 檢查 | 結果 |
| :--- | :--- |
| 測試 | 127 組，全部通過 |
| 拿掉防護 | 拿掉 46 道，46 道都抓到 |
| 掃描工具說明 | 22 個工具都沒有問題（Cisco MCP Scanner 4.8.9，在 Linux 上掃 v63）。之後改寫過 `get_status`、`check_request`、`manage_sites` 的說明，還沒有重掃。另外放一個有毒的假工具，它抓得到 |

## 對照 OWASP MCP Top 10

[OWASP MCP Top 10](https://owasp.org/www-project-mcp-top-10/) 列出 MCP 常見的風險。它還在測試階段，這張表只是拿來對照，不代表通過了什麼。

| 風險 | 狀況 | 為什麼 |
| :--- | :--- | :--- |
| MCP01 通關碼管理不當、密碼外洩 | 部分 | 通關碼每次都換，密碼不會給 AI 看（A3、G1、G3）。但用你的帳號跑的程式讀得到通關碼；Linux 和 Mac 上，代理的密碼沒有加密 |
| MCP02 權限越開越大 | 有處理 | 權限照操作的種類分開，只有你能放寬（B1～B7） |
| MCP03 工具被下毒 | 部分 | 工具都內建在程式裡，不從網路載入。但你的 AI 另外接的 MCP，MangaGet 管不到 |
| MCP04 供應鏈攻擊、套件被竄改 | 部分 | 套件固定版本，發布前查已知漏洞，每一版附元件清單，更新會核對（G2），GitHub 簽名證明是哪個 commit 做的。沒有付費簽章，一鍵更新也不會看 GitHub 的簽名 |
| MCP05 被騙去執行指令 | 有處理 | 沒有工具能執行指令，AI 也不能加外掛，參數不對就不做（F2～F4、I1～I2） |
| MCP06 藏在內容裡的提示注入 | 部分 | 清理文字、提醒 AI、由你按允許（E1～E3）。沒辦法完全排除 |
| MCP07 身分驗證和授權不足 | 部分 | 有通關碼和權限（A1～B5），但是沒有每個 AI 分開設 |
| MCP08 缺少稽核和監測 | 部分 | 做了什麼、誰放行、被擋掉的、為什麼失敗都有記（H1～H6）。紀錄只在你的電腦上，也防不了被竄改 |
| MCP09 私下架設的 MCP | 不適用 | 這是講公司裡沒經過核准的伺服器。MangaGet 在你自己的電腦上跑，預設關閉（A1） |
| MCP10 給 AI 看太多 | 部分 | 不給密碼（G1），但是漫畫名和資料夾路徑會送到你用的 AI |

## 對照 CIS MCP Server Benchmark

[CIS MCP Server Benchmark](https://www.cisecurity.org/benchmark/ai-benchmarks) 是 CIS 給 MCP 的設定基準。這裡照官方 1.0.1 版（2026 年 11 月）的 55 條逐條對照。

**這是專案自己對照的，不是 CIS 的認證，CIS 也沒有看過。** 下面的說明都是我們自己寫的，完整的內容請到 CIS 下載。

| 結果 | 幾條 |
| :--- | :--- |
| 符合 | 8 |
| 部分 | 13 |
| 沒做 | 5 |
| 不適用 | 29 |

「級」是 CIS 分的：1 是基本，2 是更嚴格的環境才需要。

| 條號 | 級 | 狀況 | 為什麼 |
| :--- | :--- | :--- | :--- |
| 1.1 | 1 | 部分 | 只收認得的 MCP 版本，每次連線會記是哪一版（H6）。但是為了舊的 AI 程式，還收比建議更舊的版本 |
| 1.2 | 1 | 符合 | 只提供工具，沒有其他功能。工具清單固定在程式裡，有版本紀錄，也有測試看著 |
| 1.4 | 1 | 部分 | 記下 AI 程式的名稱和版本（H6），但是沒有一份核准清單可以比對。名稱不會拿來決定准不准 |
| 2.1 | 1 | 符合 | AI 程式用 stdio 接上 |
| 3.1.1 | 1 | 部分 | 通關碼每次都換（A3），但是放在一般檔案裡，不在作業系統的保管處 |
| 3.2.1 | 2 | 部分 | 權限在 MangaGet 這一端檢查（B1～B5），每一筆都有紀錄。但是查看、下載這些預設就能做，也沒有每個 AI 分開 |
| 3.2.3 | 1 | 符合 | 准不准只看自己的權限表，不看工具上的「唯讀」這類標示 |
| 4.1.3 | 1 | 符合 | MangaGet 負責的部分：只請你打勾，不問密碼；不會一直問（C3），誰回答的有記錄（H1）。畫面由 AI 程式顯示 |
| 4.1.5 | 2 | 部分 | 危險的操作預設先問你（B3），分批做也算在一起（C1、C2）。你可以改成直接做，那一項就不問了 |
| 4.2.1 | 1 | **沒做** | 沒有用作業系統限制它碰得到哪些檔案 |
| 5.1.1 | 1 | 符合 | 照工具清單檢查參數，不對就不做，並告訴 AI（I1、I2） |
| 5.2.2 | 1 | 部分 | 允許時用的通關碼是隨機的，只能用一次（D2、D3）。但是申請編號照順序排，別的 AI 程式也查得到結果 |
| 5.3.1 | 1 | 符合 | 標準輸出只有 MCP，日誌寫在檔案裡 |
| 5.4.1 | 1 | 部分 | 系統資料夾、網路位置和 MangaGet 自己的資料夾都拒絕，捷徑會先找到真正的位置（F1～F3）。擋的是不能去的地方，不是只准去某幾個地方 |
| 5.6.1 | 2 | **沒做** | 沒有防重複的專用識別碼。已經有的話不會重抓，但不是每個操作都這樣 |
| 6.1 | 1 | 部分 | 密碼和代理位址不給 AI（G1、G3、G4），清單有長度上限。漫畫名和資料夾路徑會給 |
| 6.2 | 1 | 部分 | Windows 上代理的密碼有加密，但是存在設定檔裡，這一條連加密過的都不准。Linux 和 Mac 上沒有加密 |
| 6.3 | 1 | 部分 | 設了代理就一定走代理，壞了也不會偷偷直接連。但是沒有限制只能連哪些網址 |
| 7.1.1 | 1 | 部分 | 做了什麼、誰放行、哪個 AI 程式、哪一次請求都有記（H1～H6）。只留在你的電腦上，防不了被竄改 |
| 7.1.2 | 1 | 符合 | 空的、種類不對的、還沒回答就重複的編號都拒絕（I4），編號會寫進紀錄（H5） |
| 7.1.3 | 1 | 部分 | 日誌的時間有時區。時間來自電腦的時鐘，把時鐘調回去就會倒退；也不是 JSON 格式 |
| 7.2.2 | 2 | **沒做** | 沒有監測異常的取消和進度訊息 |
| 9.2 | 1 | **沒做** | 沒有用作業系統隔離 |
| 9.3 | 2 | **沒做** | 用你的帳號跑，沒有沙箱 |
| 10.1 | 1 | 符合 | 工具清單標明是私人的，而且不能快取 |
| 10.2 | 1 | 部分 | 一句話最多 256 KB（I3），一小時的數量有上限（C1、C2）。沒有每個 AI 分開算，回答也沒有總長度上限 |

不適用的 29 條：

| 條號 | 為什麼 |
| :--- | :--- |
| 2.2、2.3、2.4、2.5、5.2.3、9.1 | 只給用 HTTP 連的伺服器。電腦裡傳話的那一段另外有擋網頁（A4） |
| 3.1.2、3.2.2、3.3.1、3.3.2、3.3.3、3.3.4、3.3.5、7.2.1 | 只給遠端登入（OAuth）和共用帳號的服務 |
| 1.3、4.1.1、4.1.2、4.2.2、4.2.3 | 是 AI 程式那一端要做的 |
| 4.1.4、4.3.1、4.3.2、5.1.2、5.1.3、5.2.1、5.5.1 | MangaGet 沒有用到這些功能 |
| 8.1、8.2、8.3 | 講的是你另外接的第三方 MCP。MangaGet 自己的更新見 G2 |

## 對照 CoSAI MCP Security

[CoSAI 的 MCP 安全文件](https://www.coalitionforsecureai.org/wp-content/uploads/2026/09/model-context-protocol-security-v2.0.pdf)是 2.0 版草稿，把要求分級。下面拿第 2 級裡跟本機程式有關的來對照，一樣是自己對照。

| 要求 | 狀況 | 為什麼 |
| :--- | :--- | :--- |
| 只開在本機 | 有處理 | A2 |
| 檢查 Origin 和 Host | 有處理 | A4 |
| 本機 HTTP 也要驗證身分 | 有處理 | A3 |
| 參數照規格檢查，沒定義的拒絕 | 有處理 | I1、I2 |
| 會刪、會改的要使用者確認 | 部分 | 危險的預設先問你（B1、B3）。下載、書架這些預設直接做，你可以改 |
| 工具的回答當成不可信的資料 | 部分 | E1～E3。沒辦法完全排除 |
| 紀錄要有工具、對象、結果、請求編號 | 有處理 | H1～H6 |
| 密碼放在作業系統的保管處 | 部分 | Windows 上代理的密碼有加密；通關碼是一般檔案；Linux 和 Mac 上都沒有加密 |
| 用沙箱或容器隔離 | **沒做** | 見[擋不住的](#擋不住的) |

## 發現問題？

請私下回報，不要發公開的 Issue。做法寫在 [SECURITY.md](../SECURITY.md)。
