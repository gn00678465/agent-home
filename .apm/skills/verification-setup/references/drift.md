# 專案變了，把設定拉回來

重構和新功能會讓設定過時。過時的設定不會報錯，只是什麼都沒保護到。所以每次 `classify` 都會檢查，`prove` 和 CI 也會。

## 自動檢查

| 情況 | 結果 |
|---|---|
| `VERIFY.yaml` 寫的路徑或條款檔找不到任何檔案 | 不通過 |
| 類型規則的路徑找不到任何檔案 | 不通過 |
| 登記簿裡的測試不見了或改名 | 不通過 |
| 整個專案沒有任何檔案像測試 | 警告，不擋 |
| 檢查指令壞掉，或篩不到任何測試 | `prove` 不通過 |

Preset 自己的路徑對不到檔案是正常的，不檢查。

檢查的是**這次改動之後**的設定和檔案。所以搬家的 PR 要自己改好設定，不能留給下一個 PR。判斷這個 PR 的風險時，仍然用預設分支上的舊設定。

查不出來的有四種，更新時要人看：

- 路徑還在，但裡面的程式已經換了用途。
- 樣式仍對到一部分檔案，漏掉搬走的那幾個。
- 指令的 `-run` 列了好幾個名稱，其中幾個已經不存在。
- 新模組該列進 `high_risk_paths` 卻沒有列。

## 步驟

1. 執行 `python <ENGINE> classify`，逐行處理 `fix:` 和 `warn:`。
2. 用舊 PR 試算（`SKILL.md` 第 3 步）。和上次的表比較，命中次數突然變成 0 的就是漏了。
3. 有登記簿時，執行 `python <ENGINE> replay --jobs 4`，確認登記過的問題仍然抓得到。
4. `VERIFY.yaml` 有改動時，照 `SKILL.md` 第 4 步，只問有變的題目。

完成條件：`classify` 沒有 `fix:` 和 `warn:`，`replay` 通過。

## 大幅重構

先搬家，再改行為，分成兩個 PR。搬家的 PR 只改路徑和設定，不改測試的斷言，所以檢查仍有意義。

搬動受保護的測試會標成改動，要在 commit 寫 `Test-Change-Reason:`，並做一次跨模型檢查。這是預期的結果。

## 新功能

| 要補什麼 | 寫在哪裡 |
|---|---|
| 新模組處理登入、秘密或資料遷移 | `high_risk_paths` |
| 對外行為的契約測試 | 專案的測試，路徑加進 `protected_tests` |
| 改到它就一定要跑的測試 | `contract_e2e`，加上 `paths` |

## 從舊版換過來

舊版把 `verify.py` 複製到專案。搬完設定後刪掉這五個檔案：`verification/` 的 `verify.py`、`post_merge.py`、`config.json`、`proof-contract.md`、`blind-spot-probe.md`。`replay.json` 原樣保留。

| `config.json` | `VERIFY.yaml` |
|---|---|
| `static_checks` | `fast_loop` |
| `required_proofs` | `contract_e2e`，每條寫成 `run` 加 `paths` |
| `protected_tests` | `protected_tests`，只寫路徑 |
| `risk.security.paths` | `high_risk_paths` |
| 其他類別的 `paths` | 不搬。見 [`risk-mapping.md`](risk-mapping.md) |
| `removed_lines` | `removed_lines`，樣式要用括號抓出名稱 |
| `tamper` | `tamper_*`，只寫 Preset 沒有的 |
| `ci_jobs`、`timeout_sec`、`run_test`、`did_not_build`、`fix_commits` | 同名。和 Preset 相同就不寫 |
| `modules`、`low_risk` | 沒有對應的欄位，不搬 |

`proof-contract.md` 和 `blind-spot-probe.md` 裡專案自己加的段落，搬到 `contract_extra` 和 `probe_extra` 指向的檔案。
