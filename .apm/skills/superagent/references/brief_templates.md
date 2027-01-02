# Superagent Brief 與裁定模板

> [!IMPORTANT]
> 給 member 的檔案路徑一律寫絕對路徑。member 在獨立 worktree 或沙盒裡組相對路徑容易出錯，進而觸發權限對話框。

> [!NOTE]
> 報告路徑以 member 的 prompt 檔為準：`dispatch` 預設為 `stages/<stage>/report-<角色>.md`，同一個角色再派時依序是 `report-<角色>-r2.md`、`-r3.md`，路徑印在 `dispatch` 輸出的 `Report:`。也可以用 `--report` 指定一個還不存在的檔案。brief 裡要寫報告路徑，就寫同一個。
>
> 日誌依輪次命名：第 1 輪不加前綴（`test.log`），第 n 輪（n ≥ 2）寫 `r<n>_test.log`。`proof-gate` 只看目前這一輪的日誌。
>
> 完成標記寫在報告最後一行。member 寫完報告後，照它的 prompt 執行 `post --kind done --file <報告>`，Coordinator 以這則 post 為完成訊號。`post --kind done` 會先在 member 端做本地自檢（完成標記、佔位符；寫作角色另檢本輪既有日誌的 `exit=`，空日誌不擋，特殊情況可加 `--skip-check`）。標記也用於 `proof-gate`；member 漏發 post 時，`watch` 靠它代發。

---

## 1. 實作 Brief（`brief.md`）

````markdown
# 階段 <NN>-<slug>：實作 Brief

## Mandate（目標與邊界）
- **目標**：<一句話說明本批要達成的行為或修正>
- **起點（base）**：`<commit SHA 或 branch>`
- **工作目錄（worktree）**：`<worktree 絕對路徑>`（分支 `<branch-name>`）
- **禁止碰觸範圍**：<不可修改的目錄、設定檔、外部真實服務、機密>

## Proof Contract
<`stage-new` 已從專案帶入這一節，保留原樣逐格填完：輸入、輸出、邊界、具體例子、`proof-commands`、`risk`、`protected-tests`。沒填完就派不出實作者；開工後要改須 Owner 同意>

## 允許改動範圍
`proof-gate --commit` 拿這個分支自己的改動比對下面的 `scope` 區塊，併入預設分支帶進來的檔案不算：一行一個 glob，相對 worktree 根目錄，`**` 跨目錄，`*` 不跨 `/`，結尾 `/` 代表整個目錄。區塊外的檔案逐一列名後擋下。

```scope
<負責的目錄>/**
test/**
```

## CI 負責的檢查
`proof-gate --commit` 查同一個 commit 的 CI，下面 `ci` 區塊列的 job 都要成功：一行一個 job 名稱。專案沒有 CI 時單獨寫一行 `none: <理由>`。

```ci
<job 名稱>
```

## 設計稿必驗狀態（僅 `--user-visible` 階段）
`proof-gate --commit` 拿 `acceptance.json` 的 `states` 比對下面的 `states` 區塊：一行一個必驗設計稿狀態名稱，`#` 開頭是註解；區塊留空即 FAIL。無設計稿的 CLI／部署階段單獨寫一行 `none: <理由>`（支援全形冒號，不可混列其他狀態）。

```states
<狀態 1>
<狀態 2>
```

## 自己證明
1. 驗收指令都寫在上面的 `proof-commands`：這次改到的測試（寫出名稱），和 CI 沒有的檢查，2 分鐘內跑完。指令同時執行，不能共用暫存檔或連接埠。`ci` 區塊的 job 會跑的整套檢查不列。有不可違反的性質時，列出它的隨機測試（確定性 seed，不用 `assume` 或 `try-catch` 吞掉失敗）。
2. 提交後執行你的 prompt 裡的 `verify-proof` 指令。沒通過就修正、再提交、再跑，直到通過。
3. 不刪既有測試的斷言，不加跳過或停用檢查的標記，不動 `protected-tests`。真的要改，在 commit 訊息寫 `Test-Change-Reason: <路徑> -- <理由>`；這會升為高風險。只有驗收條件的 `expected-test-changes` 列出的期望值不會升，但 commit 一樣要寫理由。
4. 另外跑的檢查，輸出寫到 `<logs 絕對路徑>/<名稱>.log`，最後一行寫 `exit=<結束碼>`。重的指令用 `superagent.py heavy --project <專案> -- <指令>` 執行。
5. 實機證據（`--user-visible` 階段必填）：部署真實環境並產出截圖更新 `acceptance.json`（`.impeccable/review/` 不算驗收證據）。

## 報告格式與完成標記
- 報告寫至：`<report 絕對路徑>`
- 必須包含：修改摘要（含 `檔案:行號`）、證明檔路徑、提交的 `commit SHA`、任何未處理的邊界或已知限制。
- 遵守 `<agent-home 絕對路徑>/AGENTS.md`「工作規則」第 3、4 條。
- **所有檢查通過並完成 commit 後**，才在報告最後一行單獨寫上完成標記：

IMPL DONE
````

使用者看得到的階段（`stage-new --user-visible` 或 `mark-user-visible`），`proof-gate --commit` 另要求 `stages/<stage>/acceptance.json`（`served_commit` 等於待驗 commit、`deploy_steps` 每步 `done: true`）：
- **有設計稿（`brief.md` 含狀態清單）**：須填 `ui_review_report`（本輪 `brief-ui-review.md` member 的合法報告）與 `states[]`（覆蓋全部宣告狀態，每筆含 `state`、`screenshot`、`expected`、`actual`、`pass: true`）。
- **無設計稿（`states` 寫 `none: <理由>` 或舊進行中階段無 `states` 區塊）**：沿用頂層 `screenshots` 至少一張且檔案存在。格式見 SKILL.md「`proof-gate --commit` 的檢查」。誰負責部署驗收，寫進 brief。

---

## 2. 修正 Brief（`brief_r<n>.md`，預設 `n = 2`；`n ≥ 3` 須 `--owner-ack`）

`n` 是 `next-round` 開出的新 round。它依據的是上一輪的裁定 `ruling_r<n-1>.md`。

```markdown
# 階段 <NN>-<slug>：第 <n> 輪修正 Brief

- **工作目錄（worktree）**：`<worktree 絕對路徑>`（接續既有分支 `<branch-name>`）
- **裁定依據**：`<ruling_r<n-1>.md 絕對路徑>`

## 本輪採納需修正項目（僅修下列項目，勿擴張範圍）
1. **<問題標題>**（來自跨模型檢查、看畫面的審查或 PR review）
   - 位置：`<絕對路徑:行號>`
   - 根因與要求：<具體要求與預期不變量>
   - 必補測試：<能重現問題的測試；先確認修正前會失敗，再加進專案>。同時新增 `verification/cases/<id>.json`：類型 `<classes 的名稱>`、測試名稱。同一類第二次出現時，也要在 `verification/replay.json` 寫這一類的規則。缺測試或登記，就派不出下一次跨模型檢查。

## 驗證與回報
- 驗收條件仍以 `brief.md` 為準。提交後再跑一次 `verify-proof` 到通過；另外留的日誌寫成 `<logs 絕對路徑>/r<n>_*.log`（結尾 `exit=<code>`）；`--user-visible` 階段有新 commit 必重部署並全量重拍截圖。
- 修正報告寫至：`<report 絕對路徑（dispatch 輸出的 Report:）>`
- 遵守 `<agent-home 絕對路徑>/AGENTS.md`「工作規則」第 3、4 條。
- 完成後於最後一行單獨寫上：

FIX R<n> DONE
```

---

## 3. 跨模型檢查（不用寫 brief）

`dispatch --role review` 不帶 `--brief` 時，自動產生 `brief-probe-<n>.md`：內容是共用範本 `BLIND_SPOT_PROBE.template.md` 的說明，加上驗收條件、diff 範圍和證明檔的路徑。專案要檢查者多看的事，寫在 `VERIFY.yaml` 的 `probe_extra` 指向的檔案，不在這裡補充。

---

## 3B. 黑盒 UI 審查 Brief（`brief-ui-review.md`）

供 `--user-visible` 有設計稿階段沿用 `review` 角色派工使用（`--name ui-r<n>-<s> --brief stages/<s>/brief-ui-review.md --report stages/<s>/report-ui-review-r<n>.md`；同輪重派序號接在輪次後面，如 `ui-r2b-<s>`）。`dispatch` 會自動略過 `prior_rulings`。

```markdown
# 階段 <NN>-<slug>：黑盒 UI 驗收 Brief（第 <n> 輪）

## 驗收輸入（一律絕對路徑）
- **設計稿規格**：`<design doc / HTML 原型絕對路徑；canvas 定案的 v<N>.html 必須另附必驗畫面清單，不可附 feedback.md 原檔>`
- **比對清單**：`<ui-design/references/ui-review.md 絕對路徑>`
- **受測網址與啟動方式**：`<URL 與受測環境說明>`
- **受測 Commit SHA**：`<served_commit>`（由 Coordinator 核對部署版本後填入，審查者照抄回報）
- **必驗狀態清單**：<逐項列出 brief.md ```states 宣告的所有狀態>

## 專案互動規則（由 Coordinator 自基準分支 REVIEW.md 抽出貼入；沒有時依下方預設嚴重度）
- <貼入基準分支互動規則，或註明套用預設規則>

## 黑盒隔離與操作規範
1. **嚴格禁讀**：禁止讀取專案原始碼、`git diff`、實作 `brief.md`、`report-impl.md`、設計稿的 `feedback.md` 與任何既有 `ruling`。
2. **依清單實機比對與截圖**：先讀完「比對清單」，依清單逐項比對並透過瀏覽器實際操作受測頁面，對每個必驗狀態保留截圖與具體量測（例如破壞性操作按「取消」與「確認」各送出幾次、焦點是否歸還；「送出」以網路請求為準，純靜態頁不發請求時才用畫面計數；若對話框等前置元件不存在，子項填「無法量測」且該狀態填 `false`）。修正輪一律全量重驗所有狀態，不套用 Diff-Only。
3. **嚴重度與 `pass` 判定**：該狀態有任何成立的 P0／P1／P2 即填 `false`。
   - **P0（不可豁免，Coordinator 文件規則）**：偽造驗收證據（如沿用舊截圖卻改寫 `served_commit`）。
   - **P1（阻斷，`VERDICT: FAIL`）**：破壞性 UI 操作無二次確認、設計稿核心功能或必要狀態缺漏／嚴重不符。
   - **P2（應修，`VERDICT: FAIL`）**：非核心視覺／排版與設計稿不符、操作後無回饋、焦點遺失（**不得只因屬於 UI 降級為 P3**）。
   - **P3（非阻斷）**：風格建議。

## 輸出與完成標記
- 報告寫至：`<report-ui-review-r<n>.md 絕對路徑>`（須寫明受測 Commit SHA、依比對清單填寫各狀態逐項比對表、截圖路徑、`pass` 及發現的 P0–P2）。
- 最後一行必須單獨寫上判定：`VERDICT: PASS` 或 `VERDICT: FAIL`。
- **無法審查**（工具打不開，或受測網址完全沒有回應）：報告寫明試過的方法和錯誤訊息，不寫 `VERDICT`，用 `post --kind ask` 回報 Coordinator，不發 `done`。Coordinator 排除原因後回 `answer`，由同一位從頭審查；這位審查者已結束時，關閉後在同一輪另派一位。
```

---

## 4. Coordinator 裁定紀錄（`ruling_r<n>.md`）

```markdown
# Coordinator 裁定：階段 <NN>-<slug> 第 <n> 輪（YYYY-MM-DD）

- **來源**：`<跨模型檢查、看畫面的審查或 PR review 的報告或連結>`（<PASS/FAIL>）
- **核對紀錄**：<跑了報告附的哪些測試、結果是什麼；核對過哪些程式位置>

| # | 問題摘要 | 裁定（成立／不成立／記已知限制） | 理由與證據 |
|---|---|---|---|
| 1 | <摘要> | 成立 | <測試名稱和失敗輸出，或 `file:line`> |

## 下一步
- [ ] 有成立的問題：`next-round --ruling <本檔>`（會自動發 `ruling` post），再寫 `brief_r<n+1>.md`
- [ ] 全部不成立：把測試通過的輸出寫成日誌，`proof-gate --commit <SHA> --probe-unreproduced <日誌>`
- [ ] 跨模型檢查的次數用完仍有成立的問題，或 `next-round` 回 `ROUND_LIMIT`：附報告和建議問 Owner
```
