# file-finder-tui 弱點掃描

## 2026-12-23 停不下來的正規表示式

| 項目 | 風險 | 處理與驗證 |
| --- | --- | --- |
| `regex:` 寫法爆量 | Python 的 `re` 比對到一半無法中斷。`regex:^(a+)+$` 遇到 29 個字的檔名要跑近 10 秒，每多 2 個字時間變 4 到 5 倍；取消、改搜尋字都停不下來，背景持續占用 CPU | 有重複的括號時，搜尋前先拿重複的字試跑，時間隨長度倍增就拒絕並說明怎麼改寫（`test_regex_that_would_never_finish_is_refused`）。常見寫法不受影響（`test_everyday_regex_with_groups_still_works`）。最愛分頁共用同一個檢查 |
| 較慢但會結束的寫法 | 每 50,000 筆才檢查一次取消，改搜尋字後舊搜尋仍跑很久 | 正規表示式、萬用字元等逐筆呼叫的條件改為每 2,000 筆檢查一次（`test_regex_search_notices_cancel_sooner_than_keyword_search`） |

剩餘限制：試跑只用重複的單字與寫法中出現的詞，不保證找出所有極端寫法；正規表示式由使用者自行輸入，沒有外部來源。

## 2026-12-10 搜尋歷史

新增最近 10 筆搜尋歷史，保存在 `preferences.json` 的 `history`。

| 項目 | 風險 | 處理與驗證 |
| --- | --- | --- |
| 歷史內容 | 查詢文字可能透露在找的檔名或專案，屬個人資料 | 只存在本機設定檔旁的 `preferences.json`，已排除 Git；畫面上可用 Delete 逐筆刪除。不上傳、不寫入索引快取 |
| 讀取被竄改的檔案 | 異常內容造成大量記憶體使用或終端控制碼注入 | 沿用 2 MiB 讀取上限；載入時只接受文字、最多 10 筆、每筆最多 500 字，略過含控制字元或孤立 surrogate 的項目；顯示時再經 `display_text()` 轉義。歷史格式錯誤只略過歷史，不影響類型設定 |
| 寫入 | 和類型設定同時寫入時互相覆蓋或留下半份檔案 | 類型與歷史由同一把鎖保護，每次寫入完整內容；暫存檔、`fsync`、`os.replace` 原子替換，失敗保留原檔 |
| 何時記錄 | 打字中途的片段被保存 | 停止輸入 2 秒或實際使用結果才記錄；按 Esc 放棄的查詢不記錄（`test_escape_before_idle_does_not_record_partial_query`） |

驗證：Linux 全套 207 通過、2 略過；Bandit 仍為 5 項低風險（與上一節相同，皆為 subprocess 提示），pyflakes 無警告。

## 2026-12-05 混合版（hybrid-flat-index）複核

本分支保留原介面，將 `backend.py` 拆成 `finder/` 套件，目錄快取改為平面索引。以下為這次改動的安全影響；原有 FF-01～FF-03 防護與測試全部保留。

| 改動 | 風險 | 處理與驗證 |
| --- | --- | --- |
| 平面索引 SQLite 快取 `.file-finder-flat-index.sqlite3` | 被竄改或外來的資料庫可能注入異常路徑、造成大量記憶體使用，或被本程式覆寫 | 只用 JSON 與 SQL 參數，不使用 pickle（`test_cache_never_uses_pickle`）。載入時驗證版本、設定簽章、每筆名稱（拒絕 NUL、`/`、`\`、孤立 surrogate）、型別與時間；任一分塊非文字、超過 64 MiB 或總數超過 5,000,000 筆即整份拒絕並重新掃描。表格不符或版本不同的資料庫保留原檔不覆寫。快取路徑本身與父路徑若為連結／reparse point 則拒絕讀寫。保存在單一交易內整份替換，取消或不完整的掃描不保存 |
| `Ctrl+F5` 清除快取 | 誤刪使用者檔案 | 只對本程式的兩個資料表執行 SQL DELETE，不刪除任何檔案（`test_clear_only_removes_cache_records_not_source_files`） |
| 掃描整個 `C:\` | 跟隨 junction 跨出範圍或形成循環；大量無權限資料夾 | 掃描不跟隨符號連結與 reparse point，並計數顯示；讀取錯誤單獨計數，最多保留 10,000 筆，不中斷掃描 |
| 類型偏好 `preferences.json` | 異常內容或寫入失敗覆蓋原檔 | 2 MiB 讀取上限、副檔名逐項驗證（不允許路徑字元與控制字元）；暫存檔、`fsync`、`os.replace` 原子保存，失敗保留原檔；損壞時退回預設值 |
| `Ctrl+K` 複製路徑 | 執行到工作目錄或 PATH 中的假 `clip.exe`；把路徑當指令執行 | `clip.exe` 只從 Windows 系統目錄（`GetSystemDirectoryW`）取得，參數為固定清單、不經 shell；路徑只以 UTF-16 文字送入 stdin，5 秒逾時。不開啟或執行選取的項目 |
| 搜尋語法 `regex:` | 使用者輸入的正規表示式錯誤或過慢 | 語法錯誤顯示為「搜尋語法錯誤」不會讓程式結束；搜尋在背景執行緒進行，新輸入會取消舊搜尋。正規表示式只比對檔名，仍可能因極端寫法變慢，屬使用者自行輸入（2026-12-23 更正：正在比對的那一筆其實取消不了，處理方式見上方該日期的說明） |
| `excludes` 設定 | 非預期的萬用字元 | 只做名稱或完整路徑比對（`fnmatch`），不執行；清單最多 1,000 項 |

工具：Bandit 1.9.4 掃描 `main.py launch.py finder ui`，沒有中、高風險；5 項低風險都是 subprocess 使用提示，其中 3 項為原有的 `launch.py`，2 項為上述以固定系統路徑呼叫 `clip.exe`。pip-audit 2.10.1 檢查 `requirements.txt`，沒有已知漏洞。pyflakes 無警告。

驗證：Linux／Python 3.12.14 全套測試 201 通過、2 略過（Windows junction）；`test_launcher.py` 3 項需要 Windows 專用的 `subprocess.CREATE_NO_WINDOW`，在 Linux 失敗，main 分支相同。

Windows 複核（2026-12-05，使用者的 Windows 電腦，另建暫時虛擬環境）：pip-audit 無已知漏洞；Bandit 高 0、中 0、低 5（同上）；公開 repo 的 main 沒有金鑰、`.env`、個人設定、收藏、偏好或索引檔，也沒有個人路徑。歷史中 2026-09-29 曾提交的 config.json／favorites.json 只含範例路徑與空收藏，9/30 已移除。Windows 全套測試 205 通過、1 略過（建立 symlink 需管理員權限，已另以 reparse 屬性測試涵蓋）。

壓力與資源：索引常駐記憶體，100 萬筆約 410 MB、300 萬筆約 880 MB；快取上限 5,000,000 筆、單一分塊 64 MiB，超過即整份拒絕，避免異常快取耗盡記憶體。高負載下沒有發現錯誤、死結或結果錯誤；詳細數字見 README「壓力測試」。

剩餘限制：索引快取未加密，內含路徑與檔名，須以 Windows 帳戶與檔案權限保護（已排除 Git）。背景重掃不是即時監看，搜尋結果可能落後檔案系統最多一個重掃間隔；開啟前仍會檢查目標本身。以下為先前的紀錄，其中提到的 `backend.py`、200 筆上限、目錄快取與 1,000,000 筆還原上限，已由本節取代。

## 2026-10-02 Windows 啟動器修正（先前紀錄）

本機已修正兩項可重現的啟動器風險：以 Windows API 取得 PowerShell 與 Windows Terminal 的固定位置，避免工作目錄／PATH 中的同名 EXE 被選中；以 `-I` 隔離模式查詢 Textual 套件 metadata，避免探測時執行工作目錄或 PYTHONPATH 中的同名 Python 模組。BAT 只呼叫專案 `.venv`，PowerShell 不載入 profile，TUI 忽略外來 Python 環境設定與使用者套件。

工具專用環境為 Python 3.12.14、SQLite 3.53.1。未改動影片產線的 Python 或套件。九個執行套件以各自實際版本查詢 OSV，均沒有匹配的公開漏洞紀錄；這不涵蓋 Python／SQLite 原生執行環境或未知漏洞。所有檔案類型開啟前均要求確認，預設取消；直接路徑增加父路徑 reparse point 檢查。Windows 開啟交付期間，以檔案 handle 鎖住目標與父路徑，拒絕刪除／改名替換；測試確認交付後釋放鎖定。

驗證：140 項測試通過、1 項略過；包含隔離模組探測、同名 EXE 搜尋、dry-run 不啟動視窗、父路徑拒絕與實際 Windows handle 替換測試。被略過的是需要特殊權限的實際 symlink 測試，Windows reparse 屬性另有覆蓋。測試資料均位於暫存目錄，沒有執行不可信 EXE 或真實關聯程式。

剩餘限制：handle 只涵蓋交給 Windows 開啟的期間；關聯程式之後可能非同步重新開啟路徑，本工具無法替外部程式提供完整沙箱。一般名稱掃描仍為操作前檢查，不能完全消除持續改寫路徑的競態。索引、收藏與設定是未加密的本機資料，必須以 Windows 帳戶／檔案權限保護，均排除 Git。以下保留原始報告；其中副檔名確認與直接目標檢查的描述，以上述修正為準。

掃描日期：2026-10-01（Asia/Taipei）。原始掃描基準：`83ed05acc35ccda5a7ec45e26248b1cead9f9ead`，包含 PR #3 的索引與清單更新；3 項修正已隨 PR #4 合併至 main（`ea67731`）。以下保留原始掃描結果，並記錄後續索引保存與介面優化的複核。

## 範圍與方法

- 檢查 `main.py`、`backend.py`、`requirements.txt`、設定／收藏處理、路徑枚舉、背景工作及開啟檔案的流程。
- `pip-audit 2.10.1` 解析 requirements 與間接相依，使用預設 PyPI／PyPA 已知漏洞資料比對；9 項皆成功比對，沒有略過套件。
- `Bandit 1.9.4` 掃描兩個程式；修正前後均無警告。另人工檢查程式執行、外部文字輸出、連結與 JSON 信任邊界，透過暫存資料及 headless Textual 重現。
- 執行環境：Linux、Python 3.12.14、Textual 8.2.8。未取得使用者 Windows 虛擬環境，也未操作真實網路磁碟、啟動真實檔案關聯程式或執行不可信檔案。
- 對目前追蹤的程式做基本憑證字串檢查，未發現明顯硬編碼憑證；未使用專用秘密掃描器檢查完整 Git 歷史。

## 結果與修正

未發現本次解析之相依套件的已知漏洞。人工驗證發現 3 項可重現的程式風險，已加入防護。等級為本專案威脅情境的人工評估，並非 CVE 或 CVSS 評分。

| 編號 | 等級 | 修正前的問題與條件 | 修正及驗證 |
| --- | --- | --- | --- |
| FF-01 | 中 | 外部文字中的終端 ESC、控制字元或 Unicode 方向控制字元未轉義。即使 `markup=False`，設定根目錄名稱中的 `hello\x1b[2J.txt` 仍可原樣進入終端輸出，可能改變畫面或誤導檔名辨識。攻擊者需能影響設定名稱或讀取範圍內的名稱／路徑；未驗證程式碼執行或終端特定攻擊。 | 外部名稱、路徑、錯誤、確認視窗、狀態與 `--check` 輸出使用 `display_text()`，將控制字元顯示成文字。實際路徑保持原值。以 headless compositor 的最終輸出確認惡意名稱中的原始序列不再出現。 |
| FF-02 | 低 | 子項目枚舉會排除連結，但直接指定的根目錄／收藏／檔案開啟使用跟隨連結的檢查，排除規則不一致。直接瀏覽測試用根目錄 symlink 可列出目標檔名；直接開啟檔案 symlink 會呼叫 opener 替身。未驗證 Windows 對捷徑／連結的實際執行效果。 | 新讀取的根目錄與直接操作先用 `lstat()` 檢查 symlink／Windows reparse 屬性；瀏覽也在讀取快取前重新檢查直接目標。被替換成一般檔案的快取資料夾回報錯誤。POSIX 實際連結與模擬 Windows reparse 屬性均確認不枚舉／不開啟；父路徑及競態限制見下節。 |
| FF-03 | 低 | 收藏 JSON 接受含 NUL 的絕對路徑，後續檔案系統呼叫可拋出未處理的 `ValueError`；深度過大的 JSON 可拋出 `RecursionError`。整份 JSON 無大小上限，可能消耗過多記憶體。需要能更改本機設定／收藏資料。 | 驗證路徑、拒絕 NUL／孤立 surrogate；JSON 最多讀取 2 MiB + 1 位元組，超限或過深提供可處理的錯誤。收藏保存也套用大小限制，失敗保留原檔與記憶體資料。介面測試確認無效收藏不會令程式退出。 |

## 相依套件清單

這是掃描當日以 Linux／Python 3.12.14 解析的安裝版本；間接相依未固定在 requirements，其他日期或 Python 版本的解析結果可能不同。

| 套件 | 版本 | 已知漏洞數 |
| --- | --- | --- |
| textual | 8.2.8 | 0 |
| platformdirs | 4.12.2 | 0 |
| pygments | 2.21.0 | 0 |
| typing-extensions | 4.16.0 | 0 |
| markdown-it-py | 4.2.0 | 0 |
| mdurl | 0.1.2 | 0 |
| linkify-it-py | 2.2.0 | 0 |
| rich | 15.0.0 | 0 |
| mdit-py-plugins | 0.6.1 | 0 |

## 剩餘限制

- `os.startfile()` 交由 Windows 檔案關聯處理；副檔名確認清單不是程式執行安全邊界，也無法涵蓋自訂關聯或所有可執行類型。一般文件及其關聯程式仍可能有巨集或漏洞。更嚴格的策略需要另行決定是否全部開啟都確認或限制可開啟類型；本次保留既有操作流程。
- 路徑檢查與 `scandir()`／`startfile()` 之間仍存在 TOCTOU 競態；未以 Windows handle 鎖定物件，也未完整拒絕所有父路徑的 reparse point。直接目標檢查降低已存在連結的繞過，不能保證對抗持續改寫路徑的攻擊者。一般快取搜尋只比對記憶體名稱；啟動背景核對及 F5 另會讀取檔案系統 metadata。
- 大量資料夾子項目、記憶體索引與背景檔案系統呼叫仍可能消耗時間／記憶體；本次沒有新增瀏覽筆數限制，以保留完整資料夾清單。網路呼叫等待仍取決於 Windows 逾時。
- 本次沒有發現使用 `eval`、shell 命令拼接、pickle 載入或網路服務入口；這不等於所有外部關聯程式都安全。
- 套件掃描只涵蓋當時資料庫已公開的漏洞，靜態工具也可能漏報。尚未實測使用者的 Windows Terminal、ACL、網路磁碟或實際 junction 操作；跨平台模擬不能取代 Windows 驗收。

## 索引保存與介面優化後複核

- 新增的 SQLite 由 Python 標準函式庫提供，沒有增加第三方執行依賴。所有路徑／快取內容以 SQL 參數傳入，不拼接成 SQL；快取內容使用 JSON，不使用 pickle 或執行程式碼。
- 快取只還原目前根目錄／收藏範圍；驗證絕對路徑、直接父目錄、型別、時間與 schema 版本。每份記錄最多 64 MiB，啟動還原最多 1,000,000 個項目，超限整份跳過。直接快取檔若為 symlink／reparse point，也拒絕讀寫。
- 異常或外來資料庫保留原檔，退回記憶體搜尋。索引內的路徑、檔名、類型與時間屬個人資料，快取已排除 Git 追蹤；若需要更嚴格的本機保密，須另行評估檔案系統權限或加密。
- `Ctrl+F5` 的 SQL DELETE 只移除本程式的索引紀錄，不刪除原始檔案／資料夾。程式中的檔案 unlink 僅清理本次建立的收藏暫存檔；收藏更新只替換 favorites.json。搜尋、核對及瀏覽不寫入搜尋檔案。
- 滑鼠單擊不開啟；雙擊／Enter 維持既有執行類型確認。`Ctrl+O` 只將父資料夾交給 Windows 開啟，不啟動選取檔案；外部關聯程式與路徑競態限制仍適用。
- 背景核對使用每個已索引目錄的時間及身分，不單憑根目錄時間；它不是持續監看或安全驗證。檔案內容修改但父目錄時間不變時，顯示的修改時間需要 F5 核對；不可靠的時間戳記需要 Ctrl+F5 完整重建。
- 更新後再次執行 Bandit，未發現警告；原有終端輸出、異常 JSON、直接連結等安全回歸測試保留。最新全套驗證數字見功能 PR 描述；以下 110 筆為原始安全修正的驗證紀錄。

## 重跑方式

在開發用虛擬環境安裝工具後執行；不需要改動 `requirements.txt`：

```powershell
python -m pip install pip-audit==2.10.1 bandit==1.9.4 pytest
python -m pip_audit -r requirements.txt --strict
python -m bandit -r main.py launch.py finder ui
python -m pytest -q
python -m compileall -q main.py finder ui tests
```

最後一次全套測試：110 通過、1 略過（Windows junction）；編譯檢查及 `git diff --check` 通過。安全測試使用暫存檔案與 opener 替身，不執行實際不可信程式。

## 參考

- [PyPA pip-audit 的能力及安全模型](https://github.com/pypa/pip-audit)
- [Python JSON：處理不可信資料的資源風險](https://docs.python.org/3.12/library/json.html)
- [Python os.startfile 的檔案關聯行為](https://docs.python.org/3/library/os.html#os.startfile)
- [Microsoft：符號連結對檔案系統操作的影響](https://learn.microsoft.com/en-us/windows/win32/fileio/symbolic-link-effects-on-file-systems-functions)
