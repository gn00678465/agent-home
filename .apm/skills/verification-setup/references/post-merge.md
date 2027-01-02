# 合併後的安全網

引擎的 `post-merge` 子命令處理合併之後的事。它不會合併任何東西，只做三件事：

1. 預設分支的 CI 失敗時，重跑失敗的 job 一次。第二次通過就只留下紀錄，因為單次失敗常常和這次合併無關。
2. 第二次的結果也是失敗、而且前一個 commit 的 CI 是好的，就推一個退回分支，開退回 PR，並開一個 `[Incident]` issue。
3. `[Incident]` issue 關閉時，登記簿（`verification/replay.json` 和 `verification/cases/`）要有寫著這個 issue 編號、而且已修好的條目。沒有就重新打開它，並寫出缺什麼。

重跑被取消、逾時或沒有結果時，不算第二次失敗。程式只留下說明，由人決定要不要再跑。

## 填 workflow

複製 `<SKILL>/assets/.github/workflows/post-merge.yml` 到專案，再改這幾處：

- 三個 job 各有一步取得引擎。`ref` 都填同一個 agent-home 的完整 commit SHA，和 CI 用的相同，見 [`ci.md`](ci.md)。
- `workflow_run.workflows` 寫 CI workflow 的 `name`。它的檔名由程式自己查。
- `branches`、判斷式，以及取得專案那一步的 `ref: main`，改成專案的預設分支。不是 `main` 時，在兩個退回 job 加上環境變數 `BASE_BRANCH`。
- `smoke` 填建置並實際執行產品的指令，用 `&&` 接成一行。整段失敗時會再跑一次，第二次也失敗才留下 `smoke-failed-twice`。下一個 job 找到這個檔案才通報，所以取得程式碼或安裝工具失敗時不會通報。
- 加一張事故表單，標題預設 `[Incident] `。程式靠這個開頭認出事故，所以不能翻譯。欄位是造成問題的 PR、怎麼發現、第一個有問題的版本、發生什麼事、錯誤的類型。使用者回報和後續工作發現的問題也用這張表單。

| 專案類型 | 實跑什麼 | 另外要做的 |
|---|---|---|
| 網站和服務 | 對測試環境跑主要流程，用測試帳號，存錄影或截圖 | 錯誤率和延遲的警示接到 `verify_engine.py post-merge anomaly` |
| 命令列工具、桌面程式 | 在每個支援的系統編譯並執行主要指令，存輸出 | 退回不會改變使用者已裝的版本。退回 PR 會提醒要不要發新版 |
| 函式庫 | 用範例專案安裝並編譯 | 同上 |

## GitHub 設定

repo 要允許 Actions 開 PR：Settings → Actions → General → Allow GitHub Actions to create and approve pull requests。沒有打開時，程式改在 issue 附上開 PR 的連結，不會失敗。

用內建的 `GITHUB_TOKEN` 開的 PR，CI 會停在等待核准，要有寫入權限的人按下核准才開始跑。換來的是不用多保管一組金鑰。

退回會刪掉原 PR 加的測試，所以 `classify` 會標成偷改並要求跨模型檢查。這是預期的結果，照一般流程處理，不設例外。程式已經在退回的 commit 寫好 `Test-Change-Reason:`，所以 CI 不會擋。
