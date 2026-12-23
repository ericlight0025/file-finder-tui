# file_finder_tui

![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![TUI Textual](https://img.shields.io/badge/TUI-Textual-5A4FCF)
![索引 SQLite](https://img.shields.io/badge/%E7%B4%A2%E5%BC%95-SQLite-003B57?logo=sqlite&logoColor=white)
![測試 pytest](https://img.shields.io/badge/%E6%B8%AC%E8%A9%A6-pytest-0A9EDC?logo=pytest&logoColor=white)
![Windows 10 | 11](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6?logo=windows&logoColor=white)
![License MIT](https://img.shields.io/badge/License-MIT-yellow)

**技術標籤：** `Python 3.12+` `Textual` `Rich` `SQLite 平面索引` `背景執行緒掃描` `多關鍵字搜尋` `ext: 搜尋語法` `JSON 設定` `pytest` `Windows 10/11` `Windows Terminal` `MIT`

極簡 Windows 檔名搜尋與資料夾瀏覽工具。使用 Python 3.12 以上與 Textual，執行時只有 Textual 一項直接第三方依賴。搜尋設定的根目錄（可以是整個 `C:\`），不讀取檔案內容。

`hybrid-flat-index` 分支保留原本的 Textual 介面、分頁與全部鍵盤操作，索引改用「平面索引」：啟動時在背景把根目錄下的所有資料夾與符合「類型」的檔案名稱讀入記憶體，之後每次打字只比對記憶體，不再逐一讀取資料夾。索引以 SQLite 保存在設定檔旁的 `.file-finder-flat-index.sqlite3`，重開程式立即可用，再於背景重新掃描。收藏寫入 `favorites.json`，類型欄寫入 `preferences.json`，三者都在設定檔旁。

## 畫面

以下截圖都使用假資料（`D:\示範` 下的虛構專案），不是任何人的實際檔案。

| 首頁：設定的根目錄 | 搜尋：所有關鍵字都要符合 |
| --- | --- |
| ![首頁](docs/screenshots/home.png) | ![搜尋](docs/screenshots/search.png) |
| **搜尋語法：`ext:sql 契變` 只看 SQL** | **資料夾瀏覽：路徑只在上方** |
| ![搜尋語法](docs/screenshots/syntax.png) | ![資料夾瀏覽](docs/screenshots/browse.png) |
| **最近搜尋：Ctrl+R 叫出最近 10 筆** | |
| ![最近搜尋](docs/screenshots/history.png) | |

## 分支與版本

| 分支 | 內容 |
| --- | --- |
| `main` | 目前版本（2026-12-05 起）：原介面＋平面索引。日常使用與更新都用這個分支 |
| `legacy-main` | 改版前的最後一版（`0c20d4d`，PR #8 合併後）：目錄快取、200 筆結果上限、類型選單。只保留參考，不再更新 |
| `hybrid-flat-index` | 開發新版時用的分支，內容已併入 `main`，可忽略 |
| `codex/*`、`fix/*` | 舊版各次 PR 的開發分支，均已合併，只是歷史紀錄 |

`main` 是由 `legacy-main` 直接往前接上新版，沒有改寫歷史，所以兩者的共同歷史完全相同。

### 日常更新

```powershell
Set-Location 'C:\path\to\file-finder-tui'
git pull
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

`config.json`、`favorites.json`、`preferences.json` 與索引快取都被 `.gitignore` 排除，`git pull` 不會覆蓋，也不會被提交。

### 從舊版升級

1. 原本的 `config.json`、`favorites.json` 可以直接沿用。`max_scan_entries` 已不使用，保留也不會出錯；可另外加上 `extensions`、`excludes`、`refresh_minutes`（說明見「安裝與設定」）。
2. 舊的目錄快取 `.file-finder-index.sqlite3` 不再使用，可以刪除；新版會在第一次啟動時於背景建立 `.file-finder-flat-index.sqlite3`。
3. 「類型」從下拉選單改為可輸入的欄位，畫面上的值會存到 `preferences.json`，優先於 `config.json` 的 `extensions`。
4. F5／Ctrl+F5 的意思改為「立即重掃」／「清除快取重建」；新增 Ctrl+K 複製路徑、Ctrl+R 最近搜尋。其他按鍵與舊版相同。

### 需要舊版時

舊版資料夾若還在追蹤 `main`，執行 `git pull` 會變成新版。要留在舊版，請改用 `legacy-main`：

```powershell
git switch -c legacy-main --track origin/legacy-main
```

或另外 clone 一份：`git clone -b legacy-main https://github.com/ericlight0025/file-finder-tui.git file_finder_tui_legacy`。

### 提交注意

本 repo 是公開的。提交前請確認 `git config user.email` 是 GitHub 的 noreply 信箱，截圖只用假資料，不要提交個人設定、收藏或索引檔。

## 實作方式與範圍

程式切成「不依賴介面的 `finder/` 套件」與「Textual 介面的 `ui/` 套件」，每個模組只負責一件事：

| 檔案 | 職責 |
| --- | --- |
| `main.py` | 命令列入口（`--config`、`--check`），建立並啟動 App |
| `finder/config.py` | 讀取與驗證 `config.json`；`preferences.json`（類型欄與搜尋歷史）的讀寫 |
| `finder/history.py` | 搜尋歷史規則：最多 10 筆、最新在前、去重、過濾無效查詢 |
| `finder/scanner.py` | 遞迴掃描根目錄，套用類型與排除規則，略過連結／reparse point |
| `finder/index_store.py` | 索引的 SQLite 保存與載入（JSON 分塊、版本與內容驗證、原子取代） |
| `finder/index.py` | 記憶體中的平面索引：載入快取、背景重建、完成後一次替換 |
| `finder/query.py` | 搜尋語法解析、比對與排序規則 |
| `finder/search.py` | 在索引上執行搜尋、範圍篩選與延遲建立結果項目 |
| `finder/browse.py` | 直接讀取單一資料夾的子項目（資料夾瀏覽） |
| `finder/favorites.py`／`finder/home.py` | 收藏保存與篩選；兩個分頁首頁的項目 |
| `finder/actions.py` | 開啟檔案、開啟所在資料夾、複製路徑 |
| `finder/paths.py`／`finder/text.py`／`finder/models.py` | 路徑安全檢查、顯示轉義與 JSON 讀取、共用資料結構 |
| `ui/app.py`／`ui/app.tcss` | 主畫面組成、鍵盤綁定、搜尋與瀏覽流程；版面配色 |
| `ui/index_control.py` | 索引背景工作、F5／Ctrl+F5、定期重掃、類型欄套用 |
| `ui/item_actions.py` | 開啟、所在資料夾、複製路徑、收藏等項目操作 |
| `ui/search_history.py` | 何時記錄查詢、Ctrl+R 最近搜尋清單、背景保存歷史 |
| `ui/navigation.py`／`ui/widgets.py`／`ui/status.py`／`ui/theme.py` | 瀏覽歷史與請求序號、清單與對話框元件、狀態列文字、主題 |
| `launch.py`／`start_file_finder.bat` | 使用專用虛擬環境、受信任的系統程式路徑，開啟 80 欄 × 30 列的彩色終端視窗 |

沒有新增檔案預覽、刪除、移動或重新命名功能。

介面維持原本的低調霧藍主題：深黑背景、柔和藍色選取列與清楚的鍵盤焦點邊框。清單每個項目兩行（名稱與更新時間、父目錄路徑），項目之間保留一行留白。字型與字級由 Windows Terminal 控制；顏色需終端支援真彩色才能完整呈現。

- **索引內容**：所有根目錄下的資料夾，以及副檔名符合「類型」欄的檔案。只記錄名稱、父目錄與修改時間，不讀檔案內容。類型欄位於搜尋欄下方，以空白、逗號或分號分隔（例如 `java sql txt md`），停止輸入 0.8 秒後套用、保存並重建索引；清空表示所有檔案。
- **首次建立**：沒有快取時，背景掃描一邊進行一邊可以搜尋，狀態列顯示「索引建立中」與已讀取的資料夾數，部分結果每秒最多更新一次。完成後保存快取。
- **重開程式**：先從 SQLite 載入上次的索引（不重新讀取檔案系統），立即可搜尋，接著在背景重新掃描；掃描完成才一次替換，搜尋中不會看到半份資料。
- **自動更新**：每 `refresh_minutes` 分鐘（預設 10）背景重新掃描一次；`F5` 立即重新掃描，`Ctrl+F5` 清除快取後完整重建。重新掃描期間舊索引照常使用。
- **搜尋時機**：文字停止變更 250ms 後於背景執行緒比對；新的輸入、清除、返回或退出會使舊結果失效，只有最新請求可以更新畫面。
- **搜尋語法**（不分大小寫，Unicode NFKC 正規化）：

  | 寫法 | 意義 |
  | --- | --- |
  | `契變 2026` | 所有關鍵字都要出現在名稱中，不限順序 |
  | `"monthly report"` | 整段文字（含空白）出現在名稱中 |
  | `!backup` | 名稱不可包含 backup |
  | `*.sql`、`rpt_??.txt` | 萬用字元，比對整個名稱 |
  | `ext:sql;java` | 只要這些副檔名的檔案 |
  | `regex:^v\d+` | 正規表示式比對名稱；語法錯誤，或寫法會停不下來（見下方限制）時，狀態列顯示「搜尋語法錯誤」 |
  | `src\main`、`docs/` | 含 `\` 或 `/` 的關鍵字比對完整路徑 |

- **排序**：相關性（預設）依序為資料夾、整段連續命中、名稱長度、名稱，與舊版規則相同；也可選名稱或更新時間由新到舊。資料夾必定在檔案前，未知修改時間排在同類最後。
- **沒有筆數上限**：舊版的 200 筆結果上限與 250,000 筆掃描上限已移除。結果清單只為可見的列建立顯示內容，十萬筆以上仍可用方向鍵、PageUp／PageDown、Home／End 走訪。狀態列顯示實際命中總數。
- **範圍**：預設搜尋全部根目錄；進入資料夾後可選「目前資料夾」（只查直接子項目）或「包含子資料夾」，從索引篩選，不重新掃描。收藏中位於根目錄以外的資料夾，則只即時掃描該資料夾，不加入索引。
- **資料夾瀏覽**：進入資料夾時直接讀取該資料夾，顯示所有子資料夾與符合類型的檔案，因此看到的是當下內容。資料夾內的完整路徑只顯示在上方。
- 「資料夾」與「我的最愛」使用獨立分頁，各自保留查詢文字、選取位置及瀏覽歷史。最愛分頁只篩選已收藏的名稱，不遞迴搜尋收藏資料夾內未收藏的項目。
- 清單或分頁取得焦點時，直接打字或貼上便會聚焦搜尋欄並輸入；收藏使用 `Ctrl+F`，因此 `f` 可以正常輸入。
- **搜尋歷史**：保留最近 10 筆查詢，最新的在最上面；相同查詢（不分大小寫與全形半形）只留一筆並移到最前面。停止輸入 2 秒後，或從搜尋結果移到清單、開啟、複製路徑、開啟所在資料夾時才記錄，打字中途的半個關鍵字與按 Esc 放棄的查詢不會記錄。`Ctrl+R` 叫出清單，`Enter` 套用並立即搜尋、`Delete` 刪除該筆、`Esc` 關閉。歷史存在 `preferences.json`，重開程式仍保留；兩個分頁共用同一份歷史。
- 更新、重新掃描或條件重查後，以完整路徑重新定位原選取項目；原項目消失時改選第一筆並顯示提示。
- 索引的讀取錯誤（例如 `C:\` 下沒有權限的系統資料夾）另外計數，狀態列附註「索引時有 N 個位置無法讀取」，不會讓每次搜尋都標示不完整。`Ctrl+E` 查看目前畫面的讀取錯誤。
- 滑鼠單擊只選取；雙擊或 Enter 才開啟／進入，開啟檔案前一律確認，預設焦點在「取消」。`Ctrl+O` 用 Windows 開啟所在資料夾，`Ctrl+K` 複製選取項目的完整路徑。
- 收藏、類型偏好與搜尋歷史以同目錄暫存檔、`flush`、`fsync`、`os.replace` 原子保存；索引快取在單一 SQLite 交易內整份替換。寫入失敗時都保留原檔。
- 名稱、路徑與錯誤中的終端控制碼及 Unicode 方向控制字元以 `\xNN`／`\uNNNN` 顯示，不改動實際檔案路徑。設定、收藏與偏好 JSON 的讀取上限為 2 MiB。

## 已知限制與風險

- 第一次建立整個 `C:\` 的索引需要掃描所有資料夾，時間取決於磁碟與資料夾數量；之後由快取啟動。索引會在背景定期重掃，兩次掃描之間新增、刪除或改名的檔案，要等下一次重掃或按 F5 才會出現在搜尋結果。資料夾瀏覽則永遠讀取當下內容。
- 沒有持續的檔案系統監看（不使用 NTFS USN journal），因此不需要管理員權限，但更新不是即時的。
- `regex:` 的比對一旦開始就無法中斷，因此重複的括號裡又有重複的寫法（例如 `(a+)+`、`(\w+\s?)+`、`(a|aa)*`）會在搜尋前拒絕，請少一層重複；`(\.\d+)*`、`(ERROR|WARN)\s+` 這類寫法不受影響。檢查方式是拿重複的字試跑，不保證找出所有極端寫法。
- 索引常駐記憶體。一百萬筆項目約需 250 MB 以上（依名稱長度而定）；類型欄越精簡、`excludes` 越完整，索引越小。快取最多保存 5,000,000 筆，每個分塊最多 64 MiB，超過即整份拒絕並重新掃描。
- 索引快取只包含路徑、檔名、類型與修改時間，仍屬個人資料，已排除 Git 追蹤。快取損壞、版本不符或屬於其他程式時保留該檔、不覆寫，介面提示並改為重新掃描；任何一個分塊驗證失敗都不使用整份快取。
- 為避免跨出範圍與循環，掃描與瀏覽排除符號連結及 Windows reparse point（含 junction、部分雲端佔位檔），狀態會顯示排除數量。
- 直接指定的根目錄、收藏、資料夾瀏覽及檔案開啟均檢查目標與父路徑的連結屬性。Windows 開啟交付期間持有 handle，禁止目標與父路徑被刪除或重新命名。外部關聯程式接手後仍無法完全排除競態；請避免以較高權限處理不可信的可寫資料夾。
- Windows 路徑比較不分大小寫，並正規化 `.`、`..`、尾端斜線與分隔符；不同磁碟映射／UNC 別名不會自動合併。
- Python 無法強制中斷正在等待 Windows 回應的檔案系統呼叫。網路磁碟卡住時，UI 仍可操作並使用舊索引，但背景掃描與結束程式可能需要等待 Windows 逾時。
- 複製路徑優先使用 Windows 系統目錄中的 `clip.exe`，同時送出終端 OSC 52；遠端或不支援 OSC 52 的終端可能無法複製，狀態列會提示。
- `favorites.json` 損壞／無法讀取時會停用收藏寫入，避免覆蓋舊資料。不支援同時執行多個實例修改收藏或索引。
- 映射磁碟必須在目前使用者的工作階段已連線。實際 ACL 拒絕與網路斷線以例外注入測試驗證，尚未在使用者的網路磁碟上實測。

## 安裝與設定

前置條件：Windows 10／11、PowerShell、已修補的 Python 3.12 以上；建議使用 Windows Terminal。無需 Docker、管理員權限或啟用 PowerShell 執行腳本權限。此機已以 Python 3.12.14 建立工具專用 `.venv`，不使用影片產線環境。

從 GitHub 下載專案後，在專案目錄建立虛擬環境並安裝 Textual：

```powershell
Set-Location 'C:\path\to\file-finder-tui'
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .\config.json)) {
    Copy-Item .\config.example.json .\config.json
}
notepad .\config.json
```

如果 `py -3.12` 無法執行，請換成已安裝且已修補的 Python 3.12+ 完整路徑。直接呼叫虛擬環境中的 Python 即可，無需啟用 `Activate.ps1`。安裝完雙擊 `start_file_finder.bat`；Ctrl+Q 後保留專案命令列。可先驗證：

```powershell
.\start_file_finder.bat --dry-run
.\.venv\Scripts\python.exe .\main.py --check
```

套件探測使用 `-I` 隔離模式與套件 metadata，不執行工作目錄中的同名模組；Windows 系統程式位置由系統 API 取得，不搜尋 PATH。PowerShell 使用 `-NoProfile`，啟動 TUI 前移除 `PYTHONPATH`／`PYTHONHOME`。Python 執行檔、專案檔與已安裝套件仍必須來自可信來源。

Git 僅追蹤設定範本 `config.example.json`。實際使用的 `config.json`、個人收藏 `favorites.json`、類型偏好 `preferences.json` 與索引快取已加入 `.gitignore`，本次遷移保留本機原有內容並取消 Git 追蹤。首次執行請以上述指令建立設定；缺少設定時程式會顯示建立提示。首次收藏時會建立 `favorites.json`。

輸入設定預設為程式旁的 `config.json`，首頁隱藏設定路徑。`roots` 必須至少一筆，且 `path` 必須為絕對路徑。JSON 中反斜線需寫成 `\\`：

```json
{
  "roots": [
    {"name": "C 槽", "path": "C:\\"},
    {"name": "SQL", "path": "U:\\SQL"}
  ],
  "extensions": ["java", "sql", "txt", "md"],
  "excludes": ["$Recycle.Bin", "System Volume Information", "node_modules", ".git", "__pycache__", "C:\\Windows"],
  "refresh_minutes": 10
}
```

| 欄位 | 說明 |
| --- | --- |
| `roots` | 必填，至少一筆絕對路徑。可以是整個磁碟（`C:\\`）、資料夾或 UNC 路徑；彼此包含的根目錄只索引一次 |
| `extensions` | 「類型」欄第一次啟動時的預設值，省略時為 `java sql txt md`，空陣列表示所有檔案。之後以畫面上的類型欄為準（保存在 `preferences.json`） |
| `excludes` | 略過的名稱萬用字元（如 `node_modules`、`*.tmp`）或完整路徑（如 `C:\\Windows`），不分大小寫；被略過的資料夾不會進入。省略時使用上例前五項 |
| `refresh_minutes` | 背景重新掃描的間隔，預設 10 分鐘，`0` 表示只在按 F5 時掃描；範圍 0–1440 |

範例中的路徑是示範值，請改為實際要搜尋的位置。舊版設定中的 `max_scan_entries` 已不使用，保留也不會出錯。無效路徑在首頁顯示「失效／無法讀取」，其餘根目錄仍可搜尋；設定格式錯誤會顯示提示並停用搜尋，修正後重啟。

最愛保存為絕對路徑的 JSON 陣列：

```json
[
  "U:\\SQL",
  "D:\\Shared",
  "D:\\Shared\\report.xlsx"
]
```

最愛可以收藏單一檔案或資料夾，也可以指向根目錄以外的路徑供直接開啟／瀏覽，但不會擴充資料夾分頁的搜尋範圍。JSON 仍使用絕對路徑陣列，既有收藏可以直接沿用。失效收藏保留紀錄，可在我的最愛分頁選取後按 `Ctrl+F` 明確移除。

## 執行與快捷鍵

```powershell
Set-Location 'C:\path\to\file-finder-tui'
.\.venv\Scripts\python.exe .\main.py
```

啟動時位於資料夾分頁，搜尋欄位為空時只顯示設定的根目錄，根目錄項目會顯示完整設定路徑。我的最愛分頁獨立顯示收藏的資料夾與單一檔案；空清單會提示如何收藏。所有清單都顯示更新時間，已收藏的項目顯示 `★`。資料夾內的路徑只顯示在上方；跨目錄搜尋結果保留父目錄路徑，以區分同名項目。

例如類型欄為 `java sql txt md` 時輸入 `契變 2026`，立即列出所有根目錄中名稱同時包含兩個關鍵字的資料夾與這四類檔案；輸入 `ext:sql 契變` 只看 SQL；進入 `U:\SQL` 後選「包含子資料夾」與「更新時間」，則只在該資料夾內依更新時間排列。選「範圍：全部」可回到設定的根目錄搜尋；在我的最愛分頁則回到收藏名稱搜尋。

| 操作 | 行為 |
| --- | --- |
| `↑`／`↓` | 移動清單選取；搜尋欄位或分頁取得焦點時，切換到清單首／末項。點選我的最愛後可直接按 `↓` 進入清單 |
| `Tab`／`Shift+Tab` | 切換分頁、搜尋欄位、範圍選單、類型欄、排序選單與清單焦點；選單內用方向鍵及 Enter 選擇 |
| 直接打字／貼上 | 清單或分頁有焦點時，自動聚焦搜尋欄並輸入；`f` 為正常搜尋文字 |
| `Enter` | 清單中開啟檔案或進入資料夾 |
| `Ctrl+F` | 清單取得焦點時加入／取消檔案或資料夾最愛 |
| `Alt+1`／`Alt+2` | 切換資料夾／我的最愛分頁 |
| `Ctrl+Tab` | 切換至另一個分頁；也可用滑鼠點擊分頁 |
| `Ctrl+L` | 聚焦搜尋欄位 |
| `F5` | 立即在背景重新掃描全部根目錄，完成後替換索引並更新目前畫面；瀏覽畫面同時重讀目前資料夾 |
| `Ctrl+F5` | 刪除本程式的索引快取並完整重建；只清除快取，不刪除任何搜尋檔案。對話框內不操作主畫面 |
| `Ctrl+O` | 清單有焦點時用 Windows 開啟選取項目的父資料夾 |
| `Ctrl+K` | 清單有焦點時複製選取項目的完整路徑；在搜尋欄中維持「刪除到行尾」 |
| `Ctrl+R` | 開啟「最近搜尋」（最多 10 筆）：`↑↓` 選取、`Enter` 套用、`Delete` 刪除、`Esc` 關閉 |
| `Home`／`End`／`PageUp`／`PageDown` | 清單首尾／換頁移動，全部資料夾子項目皆可走訪 |
| `Backspace` | 清單中返回前一個瀏覽畫面；輸入欄位中正常刪字 |
| `Alt+←`／`Alt+→` | 搜尋欄位或清單取得焦點時返回／前進；對話框內不切換瀏覽歷史 |
| `Ctrl+E` | 查看目前畫面的全部讀取錯誤；清單可用方向鍵或 PageUp／PageDown 捲動 |
| `Esc` | 返回前一個瀏覽層級，保留原搜尋與選取；搜尋清單沒有上一層時返回目前分頁首頁。確認／錯誤對話框只關閉目前對話框 |
| 連按兩次 `Esc` | 0.5 秒內連按兩次，直接返回目前分頁首頁，清除查詢與瀏覽歷史；中間有其他按鍵、滑鼠點擊或貼上則不算連按 |
| `Ctrl+Q` | 結束程式 |
| 滑鼠單擊 | 只選取項目，不開啟 |
| 滑鼠雙擊 | 開啟檔案或進入資料夾；執行類型仍需確認 |

從搜尋結果或最愛直接進入深層資料夾，第一次返回會回到原搜尋結果或首頁，並保留選取位置。只有實際進入過的資料夾才形成返回歷史，不會直接跳到未瀏覽過的父目錄。`Esc` 單次返回一個歷史層級，例如首頁 → A → B → C，在 C 按一次會回到 B；間隔超過 0.5 秒再按一次會回到 A；快速連按兩次才直接回目前分頁首頁。`Alt+←`／`Alt+→` 可在已走過的瀏覽、搜尋與首頁畫面之間前後切換；新的搜尋、回首頁或進入其他資料夾會清除可前進歷史，單次 Esc 返回則保留前進歷史。返回或前進至資料夾時重新讀取該資料夾；原搜尋結果則還原到進入前的畫面。

## 驗證

只檢查設定與各根目錄是否可讀，不遞迴搜尋或修改收藏：

```powershell
Set-Location 'C:\path\to\file-finder-tui'
.\.venv\Scripts\python.exe .\main.py --check
$LASTEXITCODE
```

全部根目錄可讀時退出碼為 `0`；設定或任一根目錄有問題時為 `1`。檢查網路路徑仍需等待 Windows 的檔案系統回應。

指定其他設定檔時，最愛預設保存於該設定檔旁：

```powershell
.\.venv\Scripts\python.exe .\main.py --config 'C:\Example\config.json'
```

pytest 僅供測試，不是程式執行依賴：

```powershell
Set-Location 'C:\path\to\file-finder-tui'
.\.venv\Scripts\python.exe -m pip install pytest
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m compileall -q main.py finder ui tests
```

推送到 main 和每個 PR，GitHub Actions 會在 Ubuntu 與 Windows 各跑一次全部測試（`.github/workflows/ci.yml`）。

測試只以 pytest 的 `tmp_path` 建立假資料，不接觸真實搜尋根目錄：

| 測試檔 | 涵蓋內容 |
| --- | --- |
| `test_index.py` | 掃描器的類型與排除規則、無法讀取的資料夾、進度回報；設定與類型偏好；平面索引首次建立時邊建邊搜、完成後一次替換、換設定作廢舊工作 |
| `test_index_store.py` | 重開時不重新讀取檔案系統、設定不同時不使用快取、外來資料庫保留原檔、竄改或超大分塊整份拒絕、取消不保存半份、清除只刪快取、鎖定與寫入失敗不致命、不使用 pickle |
| `test_query.py` | 搜尋語法：多關鍵字、整段、排除、萬用字元、`ext:`、`regex:` 與錯誤（含會停不下來的寫法）、路徑關鍵字、Unicode 正規化、三種排序 |
| `test_search.py`／`test_search_options.py` | 索引搜尋與範圍（全部、目前資料夾、含子資料夾、根目錄外的收藏資料夾）、類型欄篩選、排序、延遲建立的大量結果 |
| `test_navigation.py` | 原有的全部鍵盤與滑鼠操作：分頁、Esc／連按 Esc、Alt+←／→、Backspace、直接打字、雙擊確認、Ctrl+E、搜尋防抖與過期結果 |
| `test_optimized_ui.py` | F5 立即重掃、Ctrl+F5 清除重建、重開程式由快取啟動、定期重掃、類型欄保存與套用、Ctrl+K 複製路徑（UTF-16 中文路徑）、20,001 筆清單只繪製可見列且可走到最後一筆 |
| `test_favorites.py`／`test_security.py` | 收藏原子保存與失敗保留、終端控制字元轉義、直接連結與父路徑 reparse、異常 JSON 與超限保存 |
| `test_history.py` | 搜尋歷史：10 筆上限、最新在前、去重（含全形半形）、過濾空白／過長／控制字元、保存與還原、格式錯誤只略過歷史；介面上停止輸入後記錄、移到清單立即記錄、Esc 不記錄、Ctrl+R 套用與 Delete 刪除、重開後還原 |
| `test_launcher.py` | 啟動器的隔離探測與環境清理（Windows 專用旗標，需在 Windows 執行） |

2026-12-10 在 Linux／Python 3.12.14／Textual 8.2.8 驗證：207 通過、2 略過（Windows junction），`test_launcher.py` 的 3 項因 Linux 沒有 `subprocess.CREATE_NO_WINDOW` 而失敗，main 分支在 Linux 上也相同，需於 Windows 執行。pyflakes、編譯檢查、pip-audit（無已知漏洞）與 Bandit（只有 subprocess 的低風險提示，見 [security-review.md](security-review.md)）通過。

效能（Linux 測試機，模擬資料；Windows 實際磁碟會較慢）：

| 項目數 | 首次建立索引 | 重開由快取載入 | 單次搜尋 |
| --- | --- | --- | --- |
| 3,000 | 0.07 秒 | 0.02 秒 | 1–6 ms |
| 5,000 | 0.08 秒 | 0.03 秒 | 1–6 ms |
| 10,000 | 0.15 秒 | 0.04 秒 | 1–6 ms |
| 1,000,000 | — | 1.7 秒（保存 3.1 秒） | 0.1–0.95 秒 |

### 壓力測試（2026-12-05）

全部使用假資料，測完即刪除。

| 環境 | 規模 | 結果 |
| --- | --- | --- |
| Linux，實際磁碟 | 30 萬個檔案（約 7,500 個資料夾），收進 158,127 筆 | 掃描 1.36 秒、保存 0.31 秒（9.1 MB）、載入 0.40 秒、程式記憶體峰值 138 MB；10 種語法搜尋 14–173 ms |
| Windows，實際磁碟 | 20 萬個檔案（2,000 個資料夾），收進 135,705 筆 | 掃描 1.2 秒、記憶體多用約 53 MB、快取 6.6 MB、載入 0.2 秒；搜尋 17–94 ms |
| Windows，模擬索引 | 1,000,000 筆 | 記憶體約 410 MB；搜尋 0.08–0.65 秒；保存 1.5 秒（53 MB）、載入 1.6 秒 |
| Windows，模擬索引 | 3,000,000 筆 | 記憶體約 880 MB；搜尋 0.2–1.9 秒（可用但會感覺到慢）；保存 4.7 秒、載入 4.4 秒 |
| Windows，實際 C 槽索引副本 | 808,625 筆 | 載入 1.9 秒；搜尋 0.04–0.4 秒 |
| Windows，介面 | 1,000,000 筆 | 連續打字、刪字、重打後約 2 秒出現正確結果；連按 Esc 清除再搜尋 5 輪正常 |

- 快速連續輸入：舊搜尋會被取消，只顯示最後一次的結果，數量正確。
- 背景重掃同時搜尋：沒有錯誤，搜尋一直使用舊索引直到重掃完成。實際操作（每次停止打字後才搜尋一次）時，30 萬檔的重掃由 1.17 秒變為 1.54 秒。
- 極端情況：若有程式不間斷地連續搜尋，Python 的 GIL 會讓背景重掃大幅變慢（Linux 上可達數十倍），但不會出錯或卡死。程式本身有 250ms 防抖，正常操作不會出現這種情況；Windows 讀取資料夾時不必逐檔呼叫系統，影響也比 Linux 小。
- 建議規模：100 萬筆以內都很順；超過 300 萬筆時，請用類型欄與 `excludes` 縮小索引。快取上限為 5,000,000 筆。

Windows 中文輸入法、網路磁碟與 RDP 仍需人工驗收。

## 檔案與後續使用

```text
file-finder-tui/
├── main.py                 # 命令列入口
├── launch.py               # 啟動器（開新終端視窗）
├── start_file_finder.bat
├── finder/                 # 不依賴介面的核心：設定、掃描、索引、快取、搜尋、收藏、開檔
├── ui/                     # Textual 介面：主畫面、索引控制、項目操作、元件、主題
├── config.example.json
├── config.json             # 本機設定，Git 忽略
├── favorites.json          # 本機收藏，Git 忽略
├── preferences.json        # 類型欄偏好與搜尋歷史，Git 忽略
├── .file-finder-flat-index.sqlite3   # 索引快取，Git 忽略
├── requirements.txt
├── README.md
├── security-review.md
├── docs/screenshots/     # README 截圖（假資料）
├── LICENSE                 # MIT 授權條款
└── tests/
    ├── conftest.py
    ├── test_index.py
    ├── test_index_store.py
    ├── test_query.py
    ├── test_history.py
    ├── test_search.py
    ├── test_search_options.py
    ├── test_navigation.py
    ├── test_optimized_ui.py
    ├── test_favorites.py
    ├── test_security.py
    └── test_launcher.py
```

舊版的 `backend.py` 已拆入 `finder/`，舊的目錄快取 `.file-finder-index.sqlite3` 不再使用，可以手動刪除。先調整根目錄與類型並執行 `--check`，再啟動 TUI；第一次啟動會在背景建立索引。自動測試不會修改你的原始搜尋檔案。

## 授權

本專案採用 MIT License，完整授權條款見 [LICENSE](LICENSE)。

Copyright (c) 2026 ericlight0025
