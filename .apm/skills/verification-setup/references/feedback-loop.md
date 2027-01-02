# 讓同樣的錯誤不再發生

合併後才發現的問題，和跨模型檢查擋下的問題，都要登記。類型和規則寫在 `verification/replay.json`，每個問題各有一個檔案 `verification/cases/<id>.json`。每一條要留下三樣東西：

1. 一條永久的測試。
2. 一題重播：拿掉修正，這條測試會失敗。
3. 一個類型。同一類出現第二條時，這一類要有規則。

引擎強制這三樣。登記不完整、第二條沒有規則、`fix:` commit 沒有登記時，`classify` 都不通過。

## 登記簿

專案第一次漏掉問題時，把 `<SKILL>/assets/verification/replay.json` 複製到專案的 `verification/`，寫上類型，再新增這一條的檔案。還沒有漏掉過問題時，不用建立。從舊的審查紀錄補登過去的嚴重問題也可以，但不是必要的。

```json
{
  "version": 1,
  "classes": {
    "deletes-what-it-did-not-write": {
      "mistake": "一句話：做錯了什麼",
      "rule": {
        "paths": ["src/**"],
        "added_lines": "\\brmSync\\(|\\bunlink\\(",
        "always": ["src/uninstall.ts"],
        "ask": "怎麼確定要刪的東西是這個程式寫的？"
      }
    }
  },
  "cases": []
}
```

`verification/cases/42-1.json`，檔名就是 `id`：

```json
{
  "id": "42-1",
  "pull_request": 42,
  "class": "deletes-what-it-did-not-write",
  "found": "user",
  "status": "fixed",
  "problem": "一句話：使用者看到什麼",
  "incident": 57,
  "tests": [{"path": "src/uninstall.test.ts", "name": "keeps the files of the user"}]
}
```

`replay.json` 的 `cases` 裡原有的條目繼續有效，不用搬。新的不要再加進去：每個 PR 都寫在同一個清單的結尾，一定會互相衝突。

| 欄位 | 內容 |
|---|---|
| `pull_request` | 造成問題的 PR，不是修好它的 PR。查不到寫 `"unknown"` |
| `found` | `review` 審查時、`main_ci` 預設分支的 CI、`smoke` 實跑、`later_work` 後續工作、`user` 使用者回報 |
| `status` | `fixed` 已修，要有測試。`open` 還沒修，只登記。`accepted` 決定不修，要有 `note` 寫明誰決定、為什麼 |
| `incident` | 對應的 issue 編號，沒有就省略 |
| `broken_commit`、`fixed_commit` | 補登舊問題時才寫。這次的改動用起點和 HEAD；合併之後，程式自己找出帶進修正的那個合併 commit |

## 分類

類型寫「做錯了什麼」，不寫「哪個功能壞掉」。判斷方法：換一個功能，同樣的錯會不會再犯？會，就是同一類。「移除套件時刪掉使用者的檔案」和「還原時刪掉使用者的資料夾」是同一類。

同一個 PR 的不同輪也各算一條。修好一處又在另一處找到，代表規則早就該寫了。

## 寫規則

- `added_lines` 比對新增的程式碼。搬動的行和測試檔不算。
- `always` 列出改了任何一行都算的檔案，通常是決定「這是不是我寫的」的那幾個。
- `ask` 是實作者開工前和改完後要回答的問題。問具體的事，答案才有用。
- 改動碰到規則時，`prove` 只重跑這一類登記過的測試，不用另外寫指令。
- 規則合併後，`ask` 會自動帶進之後每一份驗收條件的 `recurring-mistakes`。

能寫成既有檢查工具的規則時，優先寫在那裡，例如 lint。它不用人回答，也不會漏。

寫完用舊 PR 試算。**登記過的問題要命中，命中的 PR 要少於三分之二**。每個 PR 都命中的規則，實作者很快就會隨手填。太吵時先縮小 `paths`，再縮小 `added_lines`。

## 確認規則擋得住

在暫存的 clone 裡做：

| 做什麼 | 要看到 |
|---|---|
| 寫一個和登記過的問題同類的新改動 | 不通過，印出要回答的問題 |
| 同一個改動，commit 寫上 `Recurrence-Check:` 和測試名稱 | 通過，`prove` 有跑這條測試 |
| 登記同一類的第二條，不寫規則 | 不通過 |
| 執行 `python <ENGINE> replay --new` | 新登記的測試拿掉修正就會失敗 |

## 重播用到的欄位

Preset 已經有下面三個欄位。專案的測試要用別的方式跑時，才在 `VERIFY.yaml` 改寫：

| 欄位 | 內容 |
|---|---|
| `run_test` | 只跑一條測試的指令。`{name}`、`{path}`、`{dir}` 會換成實際的值 |
| `run_tests` | 一次跑同一個資料夾的幾條測試。`{names}` 換成用 `\|` 連接的名稱。沒有時逐條執行 |
| `did_not_build` | 測試沒有真的跑起來時的輸出。拿掉修正後出現它，不算證明 |
| `fix_commits` | 修 bug 的 commit 標題 |

重播會另外建立暫時的 worktree。專案要先安裝相依套件才能測試時，把安裝指令寫在 `run_test` 前面。

## commit 裡的標記

| 標記 | 什麼時候寫 |
|---|---|
| `Recurrence-Check: <類型> -- <測試名稱>` | 改動碰到某一類的規則。`prove` 會跑這條測試。改寫原因時，這個 PR 一定要做跨模型檢查 |
| `Escaped: <條目的 id>` | 這個修正屬於已經登記的條目 |
| `Escaped: none -- <原因>` | 修的問題沒有進過預設分支 |

刪掉條目或改動規則，和改弱測試一樣，要在 commit 寫 `Test-Change-Reason: <路徑> -- <原因>`，路徑是那個案例的檔案或 `verification/replay.json`。
