# 合併後的安全網

`post_merge.py` 不會合併任何東西。它做三件事：

1. 預設分支的 CI 失敗時，重跑失敗的 job 一次。第二次通過就只留下紀錄，因為單次失敗常常和這次合併無關。
2. 兩次都失敗、而且前一個 commit 的 CI 是好的，就推一個退回分支，開退回 PR，並開一個 `[Incident]` issue。
3. `[Incident]` issue 沒填回歸測試就關閉時，重新打開它。

## 填 workflow

- `workflow_run.workflows` 寫 CI workflow 的 `name`。它的檔名由程式自己查。
- `branches`、`ref` 和判斷式裡的 `main` 改成專案的預設分支。不是 `main` 時，在兩個退回 job 加上環境變數 `BASE_BRANCH`。
- `smoke` 換成實際執行產品的指令，在暫存目錄跑。指令自己失敗時先再跑一次。
- 加一張事故表單，標題預設 `[Incident] `，欄位名稱是 `Caused by`、`First bad version`、`What went wrong`、`Regression test`。程式用最後一個名稱找回歸測試，所以不能翻譯。

| 專案類型 | 實跑什麼 | 另外要做的 |
|---|---|---|
| 網站和服務 | 對測試環境跑主要流程，用測試帳號，存錄影或截圖 | 錯誤率和延遲的警示接到 `post_merge.py anomaly` |
| 命令列工具、桌面程式 | 在每個支援的系統編譯並執行主要指令，存輸出 | 退回不會改變使用者已裝的版本。退回 PR 會提醒要不要發新版 |
| 函式庫 | 用範例專案安裝並編譯 | 同上 |

## GitHub 設定

repo 要允許 Actions 開 PR：Settings → Actions → General → Allow GitHub Actions to create and approve pull requests。沒有打開時，程式改在 issue 附上開 PR 的連結，不會失敗。

用內建的 `GITHUB_TOKEN` 開的 PR，CI 會停在等待核准，要有寫入權限的人按下核准才開始跑。換來的是不用多保管一組金鑰。

退回會刪掉原 PR 加的測試，所以 `classify` 會標成偷改並要求跨模型檢查。這是預期的結果，照一般流程處理，不設例外。程式已經在退回的 commit 寫好 `Test-Change-Reason:`，所以 CI 不會擋。
