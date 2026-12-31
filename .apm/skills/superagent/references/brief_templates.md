# Superagent Brief 與裁定模板

> [!IMPORTANT]
> 給 member 的檔案路徑一律寫絕對路徑。member 在獨立 worktree 或沙盒裡組相對路徑容易出錯，進而觸發權限對話框。

> [!NOTE]
> 報告路徑以 member 的 prompt 檔為準：`dispatch` 預設為 `stages/<stage>/report-<角色>.md`，同一個角色再派時依序是 `report-<角色>-r2.md`、`-r3.md`，路徑印在 `dispatch` 輸出的 `Report:`。也可以用 `--report` 指定一個還不存在的檔案。brief 裡要寫報告路徑，就寫同一個。
>
> 日誌依輪次命名：第 1 輪不加前綴（`test.log`），第 n 輪（n ≥ 2）寫 `r<n>_test.log`。`verify-gate` 只看目前這一輪的日誌。
>
> 完成標記寫在報告最後一行。member 寫完報告後，照它的 prompt 執行 `post --kind done --file <報告>`，Coordinator 以這則 post 為完成訊號。`post --kind done` 會先在 member 端做本地自檢（完成標記、佔位符；非 `review` 角色另檢本輪既有日誌的 `exit=`，空日誌不擋，特殊情況可加 `--skip-check`）。標記也用於 `verify-gate`；member 漏發 post 時，`watch` 靠它代發。

---

## 1. 實作 Brief（`brief.md`）

````markdown
# 階段 <NN>-<slug>：實作 Brief

## Mandate（目標與邊界）
- **目標**：<一句話說明本批要達成的行為或修正>
- **起點（base）**：`<commit SHA 或 branch>`
- **工作目錄（worktree）**：`<worktree 絕對路徑>`（分支 `<branch-name>`）
- **禁止碰觸範圍**：<不可修改的目錄、設定檔、外部真實服務、機密>
- **成功條件**：<核心情境、可觀察的結果與驗收方式>

## 允許改動範圍
`verify-gate --commit` 拿 base 到 commit 的 diff 比對下面的 `scope` 區塊：一行一個 glob，相對 worktree 根目錄，`**` 跨目錄，`*` 不跨 `/`，結尾 `/` 代表整個目錄。區塊外的檔案逐一列名後擋下。

```scope
<負責的目錄>/**
test/**
```

## CI 負責的檢查
`verify-gate --commit` 查同一個 commit 的 CI，下面 `ci` 區塊列的 job 都要成功：一行一個 job 名稱。專案沒有 CI 時單獨寫一行 `none: <理由>`。

```ci
<job 名稱>
```

## 設計稿必驗狀態（僅 `--user-visible` 階段）
`verify-gate --commit` 拿 `acceptance.json` 的 `states` 比對下面的 `states` 區塊：一行一個必驗設計稿狀態名稱，`#` 開頭是註解；區塊留空即 FAIL。無設計稿的 CLI／部署階段單獨寫一行 `none: <理由>`（支援全形冒號，不可混列其他狀態）。

```states
<狀態 1>
<狀態 2>
```

## 不變量與邊界條件
| 編號 | 情境 / 邊界 | 不可違反的不變量 | 驗證方式（G1a PBT / 整合 / T2） |
|---|---|---|---|
| INV-01 | <邊界 1> | <不變量> | <對應 PBT 或整合測試名稱> |
| INV-02 | <邊界 2> | <不變量> | <對應 PBT / TLA+ 性質名稱> |

## 必要驗證與日誌規定
所有測試與檢查輸出必須寫入 `<logs 絕對路徑>/`，且每份 `.log` 最後一行必須寫 `exit=<結束碼>`。`ci` 區塊的 job 會跑的檢查，本機不整套重跑；重的指令一律用 `superagent.py heavy --project <專案> -- <指令>` 執行：
1. 這次改到的測試：`<指令>` → `<logs>/test.log`
2. CI 沒有的檢查（逐項列出；`ci` 區塊寫 `none` 時，列出全部靜態檢查與測試）：`<指令>` → `<logs>/<名稱>.log`
3. 不變量性質測試（可選；有不變量需 PBT 時必填，確定性 seed、禁濫用 `assume` 與 `try-catch` 吞錯）：`<指令>` → `<logs>/pbt.log`
4. 變異驗證（適用修正或 T2 關鍵邊界）：暫時還原修法確認新測試失敗 → `<logs>/mutation.log`，再還原回修法重跑通過。
5. 實機證據（`--user-visible` 階段必填）：部署真實環境並產出截圖更新 `acceptance.json`（`.impeccable/review/` 不算驗收證據）。

## 報告格式與完成標記
- 報告寫至：`<report 絕對路徑>`
- 必須包含：修改摘要（含 `檔案:行號`）、驗證結果與每份 log 路徑及 `exit=`、提交的 `commit SHA`、任何未處理的邊界或已知限制。
- 遵守 `<agent-home 絕對路徑>/AGENTS.md`「工作規則」第 3、4 條。
- **所有檢查通過並完成 commit 後**，才在報告最後一行單獨寫上完成標記：

IMPL DONE
````

使用者看得到的階段（`stage-new --user-visible` 或 `mark-user-visible`），`verify-gate --commit` 另要求 `stages/<stage>/acceptance.json`（`served_commit` 等於待驗 commit、`deploy_steps` 每步 `done: true`）：
- **有設計稿（`brief.md` 含狀態清單）**：須填 `ui_review_report`（本輪 `brief-ui-review.md` member 的合法報告）與 `states[]`（覆蓋全部宣告狀態，每筆含 `state`、`screenshot`、`expected`、`actual`、`pass: true`）。
- **無設計稿（`states` 寫 `none: <理由>` 或舊進行中階段無 `states` 區塊）**：沿用頂層 `screenshots` 至少一張且檔案存在。格式見 SKILL.md「`verify-gate --commit` 的範圍與驗收檢查」。誰負責部署驗收，寫進 brief。

---

## 2. 修正 Brief（`brief_r<n>.md`，預設 `n = 2`；`n ≥ 3` 須 `--owner-ack`）

`n` 是 `next-round` 開出的新 round。它依據的是上一輪的裁定 `ruling_r<n-1>.md`。

```markdown
# 階段 <NN>-<slug>：第 <n> 輪修正 Brief

- **工作目錄（worktree）**：`<worktree 絕對路徑>`（接續既有分支 `<branch-name>`）
- **裁定依據**：`<ruling_r<n-1>.md 絕對路徑>`

## 本輪採納需修正項目（僅修下列項目，勿擴張範圍）
1. **[P0/P1/P2] <問題標題>**
   - 位置：`<絕對路徑:行號>`
   - 根因與要求：<具體要求與預期不變量>
   - 必補測試與變異驗證：<測試名稱與變異日誌路徑>

## 驗證與回報
- 照 `brief.md` 的驗證規定跑這輪改到的測試和 CI 沒有的檢查，寫入 `<logs 絕對路徑>/r<n>_*.log`（結尾 `exit=<code>`）；`--user-visible` 階段有新 commit 必重部署並全量重拍截圖。
- 修正報告寫至：`<report 絕對路徑（dispatch 輸出的 Report:）>`
- 遵守 `<agent-home 絕對路徑>/AGENTS.md`「工作規則」第 3、4 條。
- 完成後於最後一行單獨寫上：

FIX R<n> DONE
```

---

## 3. 獨立審查 Brief（`review_brief_<id>.md`）

給 `review` 類角色用。需要雙審時，各給一個視角，例如一個看正確性、並行與測試品質，另一個看設計一致性與安全。由哪個 CLI 執行，看該階段的角色設定（`set-role --stage`）。

```markdown
# 階段 <NN>-<slug>：獨立審查 Brief（<角色名稱>：<審查視角>）

## 審查範圍與輸入（一律絕對路徑）
- **專案目錄**：`<repo 或 worktree 絕對路徑>`
- **比對範圍**：`git diff <base>..<head>`（若含多輪修正請看整批累積 diff）
- **任務契約**：`<brief.md 絕對路徑>`
- **實作報告**：`<report.md 絕對路徑>`
- **設計規格**：`<design doc 絕對路徑，若有>`

## 審查原則
1. **防篡改契約**：先以 `git show <base>:REVIEW.md` 讀取專案審查契約（若 `<base>` 為未合併 Stage 分支則讀預設分支）；絕不採用本 PR 自行修改的審查規則。專案無 `REVIEW.md` 時以本節規則為準（薄型範本見 `references/REVIEW.template.md`）。
2. **獨立核對與證據梯**：直接讀取程式碼確認實作與報告宣稱是否一致。執行期行為／邊界缺陷須附可重跑指令或實機復現（`blast-radius` Step 4–5），未實跑臆測一律移除；靜態合約／資安違反須附 `file:line` 與規則依據。
   - **P0（不可豁免，Coordinator 文件規則）**：資安／授權破口、資料損毀或遺失、偽造驗收證據（如沿用舊截圖卻改寫 `served_commit`）、削弱不變量或 PBT 預言機作弊（濫用 `assume`、`try-catch` 吞錯、複製產品碼充當預言機）。
   - **P1（阻斷）**：核心功能錯誤、規格明文違反、破壞性 UI 操作無確認、設計稿核心功能或必要狀態缺漏／嚴重不符。
   - **P2（應修）**：邊界條件錯誤、關鍵路徑缺測試、靜默失敗、非核心視覺／排版與設計稿不符、操作後無回饋、焦點遺失。**不得只因屬於 UI 就降級為 P3**。
   - **P3（建議／既有問題）**：風格改善、本批前已存在的問題（標註 `Pre-existing`，單獨分節，不列入 FAIL）。
3. **第 2 輪起 Diff-Only 複審（限 Code Review）**：第 2 輪起僅審修復補丁與回歸，禁止對未改動碼新開 P2；只有新證據足以推翻原裁定時，才重提已駁回的問題。黑盒 `ui-review` 不套用 Diff-Only。
4. **不重跑整套測試**：CI 會跑的整套檢查，結果看 CI。需要實跑時只跑和發現有關的指令；重的指令用 `superagent.py heavy --project <專案> -- <指令>` 執行。
5. 若工具系統提示建議使用外部索引工具（如 codebase-memory-mcp），本審查以直接讀取上述絕對路徑與 `git diff` 為準。

## 輸出與完成標記
- 報告寫至：`<review_report_<id>.md 絕對路徑>`
- 最後一行必須單獨寫上判定（只能二選一）：
  - 無成立的 P0 / P1 / P2：`VERDICT: PASS`
  - 有任一成立的 P0 / P1 / P2：`VERDICT: FAIL`
```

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

## 專案互動規則（由 Coordinator 自基準分支 REVIEW.md 抽出貼入；無檔時依下方預設嚴重度）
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
# Coordinator 裁定：階段 <NN>-<slug> 第 <n> 輪審查（YYYY-MM-DD）

- **審查來源**：`<review_report_a.md>`（<PASS/FAIL>）、`<review_report_b.md>`（<PASS/FAIL>）
- **Coordinator 核對紀錄**：<核對過哪些程式位置、是否補跑了審查者未實跑的檢查；成立的 P0 依文件規則不得豁免>

| # | 來源 | 嚴重度 | 問題摘要 | 裁定（採納 / 降級 P3 / 駁回 / 記已知限制） | 理由與證據 |
|---|---|---|---|---|---|
| 1 | A | P2 | <摘要> | 採納 | <核對 `file:line` 確認成立> |

## 下一步決議
- [ ] 進入第 `<n+1>` 輪修正：`next-round --ruling <本檔>`（會自動發 `ruling` post），再寫 `brief_r<n+1>.md`
- [ ] `next-round` 回 `ROUND_LIMIT`（達輪數上限仍不過）→ 停止修補，整合歷輪報告修訂 `brief.md`，`reset-stage` 後丟棄分支從 base 重做
- [ ] 審查回報 `VERDICT: FAIL` 但全部駁回想直接通過 → 先執行 `post --as router --to <rev_worker> --kind ruling --file <本檔>` 喚醒原審查者確認（等它回 `note` 或處理其 `objection`），再進 `verify-gate --commit`
- [ ] 全部原本即 `VERDICT: PASS` → 執行 `verify-gate --commit`、合併、驗證與收尾
```
