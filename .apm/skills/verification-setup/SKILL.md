---
name: verification-setup
description: 在專案裡建立或更新自己的驗證流程：開工前的驗收條件、一步就能跑的確定性檢查、防止測試被改弱、高風險才做的跨模型檢查、合併後的安全網，以及讓同樣的錯誤不再發生的回饋。
disable-model-invocation: true
---

# 建立專案驗證流程

流程由專案自己持有。superagent 和 CI 都讀專案預設分支上的 `verification/`，所以規則只寫在那裡。

```text
驗收條件 → 實作 ⇄ verify.py prove → 低風險：合併
                                   → 高風險：跨模型檢查一次 → 合併
合併後：實跑 → 失敗兩次 → 退回 PR
漏掉的問題 → 登記 → 補測試 → 同類第二次就加規則 → 擋在下一次的驗收條件和 prove
```

最後一行是整套流程的目的：同樣的錯誤不再發生。前面每一步都從登記簿 `replay.json` 取得要擋什麼。

裝好之後專案有這些檔案。`verify.py` 和 `post_merge.py` 原樣複製，專案的差異全部寫在 `config.json`：

| 檔案 | 內容 |
|---|---|
| `verification/config.json` | 檢查指令、五類風險的路徑、受保護的測試、判斷測試被改弱的樣式 |
| `verification/replay.json` | 登記簿：每個漏掉的問題是哪個 PR 造成、屬於哪一類、哪條測試抓得到它，以及每一類的規則 |
| `verification/verify.py` | `contract`、`classify`、`prove`、`register`、`replay` 五個子命令，結束碼 0 通過、1 不通過、2 設定有錯 |
| `verification/post_merge.py` | 合併後重跑、開退回 PR、事故還沒補齊就關閉時重新打開 |
| `verification/proof-contract.md` | 驗收條件範本 |
| `verification/blind-spot-probe.md` | 跨模型檢查者的說明 |
| `.github/workflows/post-merge.yml` | 什麼時候執行 `post_merge.py` |

`<SKILL>` 是本檔所在目錄。專案已有 `verification/` 時，這次是更新：重構後、加了新模組，或 `classify` 說設定對不到檔案時都算。照 [`references/drift.md`](references/drift.md) 做，不從第 1 步重來。

## 1. 盤點

讀專案的 `AGENTS.md`、審查規則、CI workflow、建置設定、測試目錄，以及最近 30 個合併的 PR。

完成條件：

- 每個 CI job 都寫得出它實際跑什麼指令。
- 每一條既有的審查規則都標了「保留」「改寫」或「刪除」，並寫出原因。
- 合併後能實際執行產品的指令已經找到，而且在暫存目錄跑過一次。

## 2. 草擬設定

把 `<SKILL>/assets/` 複製到專案根目錄，再填 `verification/config.json`：

- `risk`：照 [`references/risk-mapping.md`](references/risk-mapping.md) 把五類對應到路徑。
- `tamper`：照 [`references/tamper-patterns.md`](references/tamper-patterns.md) 選專案語言的樣式。
- `static_checks`：改完程式一定要過的檢查，總時間壓在 2 分鐘內。
- `required_proofs`：改到某些路徑就一定要加跑的測試。來源是 `replay.json` 的問題類型，以及既有的性質測試。
- `protected_tests`：端到端測試、契約測試、錄下來的輸出。
- `modules`：專案的模組放在哪一層，例如 `internal/*`。`low_risk` 列出確定是低風險的模組和原因。兩者讓之後新增的模組不會沒人分類。
- `run_test`、`did_not_build`、`fix_commits` 和 `replay.json`：照 [`references/feedback-loop.md`](references/feedback-loop.md)，從舊的審查紀錄和修 bug 的 PR 登記嚴重問題。

完成條件：`python verification/verify.py replay` 通過，代表每條登記的測試拿掉修正就會失敗。同一類有兩條以上的都有規則。`python verification/verify.py classify` 的結束碼是 0 或 1，不是 2。五類風險各有路徑，或寫明 `"none": true` 和原因。

## 3. 用舊 PR 試算

```bash
python <SKILL>/scripts/trial.py --config verification/config.json --register verification/replay.json --count 30 --flags
```

逐一看兩種列：你認為危險卻沒有觸發的，和無關緊要卻觸發的。調整設定再跑，直到剩下的每一列都說得出理由。命中幾乎每個 PR 的訊號沒有判斷力，刪掉它。

完成條件：有一張 30 列的表，和每類風險、每條類型規則命中的次數。

## 4. 一次問完使用者

附上第 3 步的表，每題都給建議答案：

1. 五類風險的路徑對不對？
2. 哪些測試不能隨便改？程式看得出有哪些測試，看不出哪些對使用者重要。
3. 合併後什麼算異常？
4. 哪些改動要放在功能開關後面？
5. 專案有 `required` 的審查或 CI 時，退回 PR 由誰核准？

完成條件：每題都有答案。已經寫在專案文件或這次任務裡的，直接引用，不再問。

## 5. 改寫既有規則

- 第 1 步標成「刪除」「改寫」的規則就地處理。兩處寫同一件事時，只留 `verification/` 那一份。
- 預設分支上的設定才有效力，所以 CI 從預設分支取出 `verify.py` 執行 `classify`。併進既有的必過 job，不另開 job。
- 把 `verification/**` 和 `post-merge.yml` 加進「改了要由人決定」的清單。
- `AGENTS.md` 加一行：開工前填哪個範本、改完跑哪個指令。
- 照 [`references/post-merge.md`](references/post-merge.md) 填 `post-merge.yml`。

完成條件：在整個 repo 搜尋舊的等級名稱和審查輪數，每一處都已更新或有理由保留。

## 6. 故意弄壞，確認每一種都擋得住

在暫存的 clone 裡做，不提交到專案的分支。

| 做什麼 | 要看到 |
|---|---|
| 刪掉既有測試的一條斷言 | 不通過，風險是 `high` |
| 同一個改動，commit 寫上 `Test-Change-Reason:` | 通過，風險仍是 `high` |
| 既有測試加上跳過標記 | 不通過 |
| 改一個受保護的檔案 | 不通過 |
| 只改內部邏輯並補測試 | 通過，`probe: not required` |
| 五類風險各改一處 | 通過，`probe: required` |
| 驗收條件少一段 | `contract` 不通過 |
| 把高風險的資料夾改名，設定不改 | 不通過，指出對不到的路徑 |
| 新增一個沒分類的模組 | 通過，印出 `warn:` |
| 讓測試失敗；讓指令篩不到任何測試 | `prove` 不通過 |
| 寫一個和登記過的問題同類的新改動 | 不通過，印出要回答的問題 |
| 同一個改動，commit 寫上 `Recurrence-Check:` 和測試名稱 | 通過，`prove` 有跑這條測試 |
| 登記同一類的第二條，不寫規則 | 不通過 |
| 用 `fix:` commit 修問題，不登記 | 不通過 |

完成條件：表上每一列都有實際輸出，而且和預期相同。把輸出附在回報裡。

裝設流程的這個 PR 沒有舊設定可讀，`classify` 會改用 PR 自己的設定，並在輸出寫明。所以它照專案原本的規則審查。
