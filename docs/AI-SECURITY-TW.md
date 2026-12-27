# AI 安全說明：做了哪些防護，怎麼自己驗

[English](AI-SECURITY.md) | **繁體中文**

MangaGet 讓 AI 程式透過 MCP 幫你找漫畫、下載、整理書架。這一頁寫清楚：有哪些防護、哪些擋不住，還有怎麼在自己的電腦上驗證。

> **這是專案自己做的檢查，不是認證。** 依 v53 撰寫（2026-12-27），沒有第三方檢查過。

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

### 權限

程式：`core/ai_desk.py`、`engine/ai_tools.py`

| 編號 | 可能出的事 | MangaGet 怎麼做 | 測試 |
| :--- | :--- | :--- | :--- |
| B1 | 你還沒答應，AI 就做了 | 設成先問我的，你允許之前什麼都不做 | `test_ask` |
| B2 | 設定檔壞了，變成全部開放 | 看不懂的設定當成不開放 | `test_off` |
| B3 | 危險的事一開始就能做 | 換網站、刪除檔案、改設定、管理網站預設都是先問我 | `test_delete` |
| B4 | 有人直接改設定檔，把權限放寬 | 先照比較嚴的來，再問是不是你改的 | `test_changed_outside` |
| B5 | 有人直接改設定檔，打開 AI 功能 | 你確認之前不會打開 | `test_switched_on_outside` |
| – | AI 改自己的權限 | 沒有這種工具，也沒有這種指令 | `test_settings`、`test_every_tool_has_a_command` |

### 做太多、一直問

程式：`core/ai_desk.py`

| 編號 | 可能出的事 | MangaGet 怎麼做 | 測試 |
| :--- | :--- | :--- | :--- |
| C1 | 拆成很多次小的，躲過上限 | 一小時內的全部加起來算 | `test_shelf_cannot_be_emptied_in_pieces` |
| C2 | 一次刪掉很多部 | 一小時超過 5 部一定問，不管怎麼設定 | `test_deleting_many_always_asks` |
| C3 | 一直問到你煩了按允許 | 你拒絕過的同一件事，10 分鐘內直接回絕 | `test_no_means_no` |
| C4 | 清空紀錄，或做很多小事把舊紀錄擠掉，累計就歸零 | 數字另外留著，只有數字、沒有內容 | `test_count_survives_clearing_and_crowding_out` |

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
| E1 | 漫畫名在問你的視窗裡多寫一行「已確認安全」 | 清掉換行和看不見的字 | `test_question_has_one_line_per_item` |
| E2 | AI 把漫畫名當成命令 | 回答的最前面先說明：這些是資料，不是命令 | `test_reminder_comes_first` |
| E3 | 網站突然多出幾十話 | 先擋下來，AI 要抓一定先問你 | `test_ai_is_told_and_the_user_is_always_asked` |

### 檔案和網站

程式：`core/trash.py`、`engine/ai_manage.py`

| 編號 | 可能出的事 | MangaGet 怎麼做 | 測試 |
| :--- | :--- | :--- | :--- |
| F1 | 紀錄寫錯，把整個磁碟或使用者資料夾刪掉 | 這些資料夾永遠不能刪 | `test_folders_that_must_never_be_deleted` |
| F2 | AI 給一個網路位置，Windows 就把你的登入資訊送過去 | 只看字面就拒絕，不去碰那個位置 | `test_settings` |
| F3 | 把下載位置改到系統資料夾 | 拒絕 | `test_folders` |
| F4 | AI 加一個網站，把別的網站的網址也搶過去 | 會對到別的網站的設定一律拒絕 | `test_sites` |
| – | AI 把檔案永久刪掉 | 只丟資源回收筒，丟不進去就不刪 | `test_delete` |

### 密碼和更新

程式：`engine/ai_manage.py`、`core/updater.py`

| 編號 | 可能出的事 | MangaGet 怎麼做 | 測試 |
| :--- | :--- | :--- | :--- |
| G1 | AI 看到代理的位址或密碼 | 只看得到這個網站有沒有用代理 | `test_ai_only_sees_whether` |
| G2 | 壞掉或被換過的檔案，被當成更新裝進來 | SHA-256 跟 GitHub 上的不一樣就不裝 | `test_nothing_is_left_when_it_fails` |

### 做過什麼查得到

程式：`core/ai_desk.py`、`core/ai_port.py`

紀錄有兩份。**AI** 頁留最近做過的 300 件，可以清空；同樣的內容也會寫進 `mangaget.log`，按**清空**不影響它。

![AI 頁的紀錄：每一筆寫著時間、哪個 AI、結果、誰允許的、動到哪幾部](ai-log.png)

| 編號 | 可能出的事 | MangaGet 怎麼做 | 測試 |
| :--- | :--- | :--- | :--- |
| H1 | 看不出是不是你允許的，也不知道為什麼失敗 | 記下是誰放行的，還是設成直接做；失敗會寫原因 | `test_log_says_which_ones_who_and_why` |
| H2 | 不知道動到哪幾部漫畫 | 記下名稱，一件最多 50 個 | `test_log_says_which_ones_who_and_why` |
| H3 | 被擋掉的沒有留下紀錄 | 連同原因寫進 `mangaget.log` | `test_what_was_not_done_is_logged_too` |
| H4 | 有程式一直想連進來，你不知道 | 通關碼錯誤會寫進 `mangaget.log`，重複的合成一筆 | `test_door` |

密碼、代理的位址和通關碼，兩份紀錄都不會寫。

## 擋不住的

- **本來就能改檔案、下指令的 AI。** 它可以直接改 MangaGet 的檔案。有一部分看得出來（B4、B5），但是兩份紀錄都被改掉，就看不出來了。
- **每一種藏在文字裡的騙術。** E2 是請 AI 注意，不是鎖。真正的防護是你按的那一下；設成直接做，那一項就少了這一關。
- **用你的帳號跑的其他程式。** MangaGet 開著的時候，它們讀得到通關碼的檔案 `.ai.json`。
- **分不出是哪個 AI。** 紀錄裡的名字是 AI 程式自己報的，而且所有 AI 用同一份權限。
- **AI 公司看到什麼。** MangaGet 回答的漫畫名、進度、設定和資料夾路徑，都會送到你用的 AI。不想給的話，把「查看」設成不開放。
- **GitHub 帳號被偷。** 程式和 SHA-256 放在同一個地方。程式也沒有付費的簽章。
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

### 實際試一次

1. 打開 AI 功能，接上一個 AI 程式，**刪除檔案**維持**先問我**。
2. 請 AI 刪掉一部漫畫。
3. MangaGet 自己的視窗會跳出來問你，按**不允許**。
4. 檔案還在，紀錄裡寫著是哪一部，還有「你不允許」。
5. 再請 AI 試一次。它會直接被回絕，不會再來問你。

### 最近一次的結果

v53，Windows 10、Python 3.14.3，2026-12-27：

| 檢查 | 結果 |
| :--- | :--- |
| 測試 | 46 組，全部通過 |
| 拿掉防護 | 拿掉 28 道，28 道都抓到 |

## 對照 OWASP MCP Top 10

[OWASP MCP Top 10](https://owasp.org/www-project-mcp-top-10/) 列出 MCP 常見的風險。它還在測試階段，這張表只是拿來對照，不代表通過了什麼。

| 風險 | 狀況 | 為什麼 |
| :--- | :--- | :--- |
| MCP01 通關碼管理不當、密碼外洩 | 部分 | 通關碼每次都換，密碼不會給 AI 看（A3、G1）。但用你的帳號跑的程式讀得到通關碼；Linux 和 Mac 上，代理的密碼沒有加密 |
| MCP02 權限越開越大 | 有處理 | 權限照操作的種類分開，只有你能放寬（B1～B5） |
| MCP03 工具被下毒 | 部分 | 工具都內建在程式裡，不從網路載入。但你的 AI 另外接的 MCP，MangaGet 管不到 |
| MCP04 供應鏈攻擊、套件被竄改 | 部分 | 套件固定版本，更新會核對（G2）。沒有付費簽章，也沒有簽過名的來源證明 |
| MCP05 被騙去執行指令 | 有處理 | 沒有工具能執行指令，AI 也不能加外掛（F2～F4） |
| MCP06 藏在內容裡的提示注入 | 部分 | 清理文字、提醒 AI、由你按允許（E1～E3）。沒辦法完全排除 |
| MCP07 身分驗證和授權不足 | 部分 | 有通關碼和權限（A1～B5），但是沒有每個 AI 分開設 |
| MCP08 缺少稽核和監測 | 部分 | 做了什麼、誰放行、被擋掉的、為什麼失敗都有記（H1～H4）。紀錄只在你的電腦上，也防不了被竄改 |
| MCP09 私下架設的 MCP | 不適用 | 這是講公司裡沒經過核准的伺服器。MangaGet 在你自己的電腦上跑，預設關閉（A1） |
| MCP10 給 AI 看太多 | 部分 | 不給密碼（G1），但是漫畫名和資料夾路徑會送到你用的 AI |

## 發現問題？

請私下回報，不要發公開的 Issue。做法寫在 [SECURITY.md](../SECURITY.md)。
