---
name: verification-setup
description: 替專案設定 superagent 的驗證流程：寫一份 VERIFY.yaml、需要時寫專案條款、把檢查接上 CI 和合併後的安全網，並在第一次漏掉問題時建立登記簿，讓同樣的錯誤不再發生。
disable-model-invocation: true
---

# 設定專案的驗證流程

檢查引擎在 superagent，專案只放設定。superagent 和 CI 都讀專案預設分支上的設定，用同一個引擎判斷。

```text
驗收條件 → 實作 ⇄ verify_engine.py prove → 低風險：合併
                                          → 高風險：跨模型檢查 → 合併
合併後：實跑 → 失敗兩次 → 退回 PR
漏掉的問題 → 登記 → 補測試 → 同類第二次就加規則 → 擋在下一次的驗收條件和 prove
```

最後一行是整套流程的目的：同樣的錯誤不再發生。

| 專案裡的檔案 | 什麼時候需要 |
|---|---|
| `VERIFY.yaml` | 語言 Preset 不夠用時。語法見 [`verify-yaml.md`](../superagent/references/verify-yaml.md) |
| `contract_extra`、`probe_extra` 指向的條款檔 | 專案有共用範本沒寫的強制規則時 |
| `verification/replay.json`、`verification/cases/` | 第一次漏掉問題時 |
| `.github/workflows/post-merge.yml`、`.github/CODEOWNERS`、`.gitignore` 的兩行 | 要讓 CI 執行檢查時 |

`<SKILL>` 是本檔所在目錄，`<ENGINE>` 是 `<SKILL>/../superagent/scripts/verify_engine.py`。

這次要做什麼，看專案的情況：

- 專案還沒有 `VERIFY.yaml`：從第 1 步開始。
- 已經有，這次是重構後、加了新模組，或 `classify` 說設定對不到檔案：照 [`references/drift.md`](references/drift.md) 做。
- 還有 `verification/verify.py` 和 `verification/config.json`，是舊版：從第 1 步開始，照 [`references/drift.md`](references/drift.md)「從舊版換過來」搬設定。
- 只是要登記一個漏掉的問題：照 [`references/feedback-loop.md`](references/feedback-loop.md) 做。

## 1. 盤點

讀專案的 `AGENTS.md`、審查規則、CI workflow、建置設定、測試目錄，以及最近 30 個合併的 PR。再在專案根目錄執行 `python <ENGINE> classify`，看 Preset 選對了沒有。

完成條件：

- 每個 CI job 都寫得出它實際跑什麼指令。
- 每一條既有的審查規則都標了「保留」「改寫」或「刪除」，並寫出原因。
- 列出 Preset 不夠用的地方。一個都沒有時，跳過第 2 步，不建立 `VERIFY.yaml`。

## 2. 寫設定

只寫和 Preset 不同的欄位：

- `fast_loop`：改完程式一定要過的檢查，總時間壓在 2 分鐘內。
- `contract_e2e`：契約和整合測試。它們和 `fast_loop` 同時執行，所以最慢的一條決定總時間。超過 10 秒、又只和某幾個目錄有關的，加上 `paths`。
- `protected_tests`：端到端測試、契約測試、錄下來的輸出，以及檢查工具本身，例如驗證腳本。TLA+ 模型不用列。
- `high_risk_paths` 和 `removed_lines`：照 [`references/risk-mapping.md`](references/risk-mapping.md) 寫。清單越短越好。
- `tamper_*`：專案有自己的斷言函式時，照 [`references/tamper-patterns.md`](references/tamper-patterns.md) 補。
- `contract_extra`、`probe_extra`：只放第 1 步標成「保留」、而且共用範本沒有的規則。

完成條件：`python <ENGINE> classify` 沒有 `fix:` 和 `warn:`。結束碼 2 代表設定寫錯，訊息會指出行號。

## 3. 用舊 PR 試算

```bash
python <SKILL>/scripts/trial.py --config VERIFY.yaml --count 30 --flags
```

有登記簿草稿時，加上 `--register verification/replay.json`。逐一看兩種列：你認為危險卻沒有觸發的，和無關緊要卻觸發的。調整設定再跑，直到剩下的每一列都說得出理由。

完成條件：有一張表，以及高風險、測試被改弱、需要跨模型檢查各幾個。

## 4. 一次問完使用者

附上第 3 步的表，每題都給建議答案：

1. 哪些檔案改到就是高風險？
2. 哪些測試不能隨便改？程式看得出有哪些測試，看不出哪些對使用者重要。
3. 跨模型檢查最多做幾次？預設 1 次，用 `max_probe_rounds` 調高。
4. 合併後什麼算異常？退回 PR 由誰核准？
5. 分支保護要不要打開「Require review from Code Owners」？

完成條件：每題都有答案。已經寫在專案文件或這次任務裡的，直接引用，不再問。

## 5. 接上 CI，改寫既有規則

- 照 [`references/ci.md`](references/ci.md) 讓 CI 取得固定版本的引擎，併進既有的必過 job。
- 照 [`references/post-merge.md`](references/post-merge.md) 填 `post-merge.yml`。
- 第 1 步標成「刪除」「改寫」的規則就地處理。同一件事只留一處。
- `AGENTS.md` 加一行：開工前填驗收條件，改完跑哪個指令。

完成條件：在整個 repo 搜尋舊的等級名稱和審查輪數，每一處都已更新或有理由保留。

## 6. 故意弄壞，確認擋得住

在暫存的 clone 裡做，不提交到專案的分支。

| 做什麼 | 要看到 |
|---|---|
| 刪掉既有測試的一條斷言 | 不通過，風險是 `high` |
| 同一個改動，commit 寫上 `Test-Change-Reason:` | 通過，風險仍是 `high` |
| 把既有測試搬到另一個檔案，並加上跳過標記 | 不通過，風險是 `high` |
| 改一個受保護的檔案 | 不通過 |
| 只改內部邏輯並補測試 | 通過，`probe: not required` |
| 改一個 `high_risk_paths` 的檔案 | 通過，`probe: required` |
| 移除一個公開函式或旗標 | 通過，`probe: required` |
| 只改旗標的說明文字 | 通過，`probe: not required` |
| 把 `high_risk_paths` 的資料夾改名，設定不改 | 不通過，指出對不到的路徑 |
| 驗收條件少一段 | `contract` 不通過 |
| 讓測試失敗；讓指令篩不到任何測試 | `prove` 不通過 |
| 用 `fix:` commit 修問題，不登記 | 不通過 |

專案已有登記簿時，另外做 [`references/feedback-loop.md`](references/feedback-loop.md)「確認規則擋得住」的四項。

完成條件：每一列都有實際輸出，而且和預期相同。把輸出附在回報裡。

加入 `VERIFY.yaml` 的這個 PR，預設分支上還沒有設定，所以用 Preset 判斷。輸出的 `rules:` 一行會寫明。
