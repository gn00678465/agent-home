# Superagent Brief 與裁定模板

> [!IMPORTANT]
> 給 worker 的檔案路徑一律寫絕對路徑。worker 在獨立 worktree 或沙盒裡組相對路徑容易出錯，進而觸發權限對話框。

> [!NOTE]
> 報告路徑以 worker 的 prompt 檔為準：`dispatch` 預設為 `stages/<stage>/report-<角色>.md`，同一個角色再派時依序是 `report-<角色>-r2.md`、`-r3.md`，路徑印在 `dispatch` 輸出的 `Report:`。也可以用 `--report` 指定一個還不存在的檔案。brief 裡要寫報告路徑，就寫同一個。
>
> 日誌依輪次命名：第 1 輪不加前綴（`test.log`），第 n 輪（n ≥ 2）寫 `r<n>_test.log`。`verify-gate` 只看目前這一輪的日誌。
>
> 完成標記寫在報告最後一行。worker 寫完報告後，照它的 prompt 執行 `post --kind done --file <報告>`，Router 以這則 post 為完成訊號。`post --kind done` 會先在 worker 端做本地自檢（完成標記、佔位符；非 `review` 角色另檢本輪既有日誌的 `exit=`，空日誌不擋，特殊情況可加 `--skip-check`）。標記也用於 `verify-gate`；worker 漏發 post 時，`watch` 靠它代發。

---

## 1. 實作 Brief（`brief.md`）

````markdown
# 階段 <NN>-<slug>：實作 Brief

## Mandate（目標與邊界）
- **目標**：<一句話說明本批要達成的行為或修正>
- **起點（base）**：`<commit SHA 或 branch>`
- **工作目錄**：`<專案主目錄絕對路徑；多個 stage 同時修改時才是 worktree 絕對路徑>`（分支 `<branch-name>`）
- **禁止碰觸範圍**：<不可修改的目錄、設定檔、外部真實服務、機密>
- **成功條件**：<核心情境、可觀察的結果與驗收方式>

## 允許改動範圍
`verify-gate --commit` 拿 base 到 commit 的 diff 比對下面的 `scope` 區塊：一行一個 glob，相對 worktree 根目錄，`**` 跨目錄，`*` 不跨 `/`，結尾 `/` 代表整個目錄。區塊外的檔案逐一列名後擋下。

```scope
<負責的目錄>/**
test/**
```

## 不變量與邊界條件
| 情境 / 邊界 | 預期行為 | 不可違反的不變量 |
|---|---|---|
| <邊界 1> | <結果> | <不變量> |
| <邊界 2> | <結果> | <不變量> |

## 必要驗證與日誌規定
所有測試與檢查輸出必須寫入 `<logs 絕對路徑>/`，且每份 `.log` 最後一行必須寫 `exit=<結束碼>`：
1. 格式／靜態檢查：`<指令>` → `<logs>/lint.log`
2. 單元與整合測試：`<指令>` → `<logs>/test.log`
3. 變異驗證（適用修正或關鍵邊界）：暫時還原修法確認新測試失敗 → `<logs>/mutation.log`，再還原回修法重跑通過。
4. 改到 UI 時：用 ego-lite（`ego-browser` skill）或 agent-desktop 實際跑過畫面和流程 → `<logs>/ui.log`。截圖不能取代實際操作。

## 報告格式與完成標記
- 報告寫至：`<report 絕對路徑>`
- 必須包含：修改摘要（含 `檔案:行號`）、驗證結果與每份 log 路徑及 `exit=`、提交的 `commit SHA`、任何未處理的邊界或已知限制。
- commit 一律實際呼叫 `commit` skill（Claude Code 用 Skill 工具），不手寫訊息；報告寫明有呼叫。
- **所有檢查通過並完成 commit 後**，才在報告最後一行單獨寫上完成標記：

IMPL DONE
````

使用者看得到的階段（`stage-new --user-visible` 或 `mark-user-visible`），`verify-gate --commit` 另要求 `stages/<stage>/acceptance.json`：`served_commit` 等於待驗 commit、`screenshots` 至少一張且檔案存在、`deploy_steps` 每步 `done: true`。格式見 SKILL.md「`verify-gate --commit` 的範圍與驗收檢查」。誰負責部署驗收，寫進 brief。

---

## 2. 修正 Brief（`brief_r<n>.md`，`n` 是 2 或 3）

`n` 是 `next-round` 開出的新 round。它依據的是上一輪的裁定 `ruling_r<n-1>.md`。

```markdown
# 階段 <NN>-<slug>：第 <n> 輪修正 Brief

- **工作目錄**：`<與實作相同的專案主目錄或 worktree 絕對路徑>`（接續既有分支 `<branch-name>`）
- **裁定依據**：`<ruling_r<n-1>.md 絕對路徑>`

## 本輪採納需修正項目（僅修下列項目，勿擴張範圍）
1. **[P1/P2] <問題標題>**
   - 位置：`<絕對路徑:行號>`
   - 根因與要求：<具體要求與預期不變量>
   - 必補測試與變異驗證：<測試名稱與變異日誌路徑>

## 驗證與回報
- 跑完完整驗證寫入 `<logs 絕對路徑>/r<n>_*.log`（結尾 `exit=<code>`）。改到 UI 時，同樣用 ego-lite 或 agent-desktop 實際跑過畫面和流程。
- 修正報告寫至：`<report 絕對路徑（dispatch 輸出的 Report:）>`
- commit 一律實際呼叫 `commit` skill，報告寫明有呼叫。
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
1. **獨立核對，不輕信報告**：直接讀取程式碼確認實作與報告宣稱是否一致。
2. P1／P2 須說明本次改動的影響。附上可觸發問題的程式路徑、重現結果或違反的契約。
   - **P1（阻斷）**：資料損毀／遺失、安全漏洞、死鎖、規格明文違反、核心功能錯誤。
   - **P2（應修）**：邊界條件錯誤、測試未覆蓋關鍵路徑、錯誤處理缺失導致靜默失敗。
   - **P3（建議／既有問題）**：風格改善、本批前已存在的問題（單獨分節，不列入 FAIL）。
3. **誠實標註驗證限制**：若本輪為靜態審查未實跑測試，須在報告註明「未實跑，屬靜態推導」。
4. 複審先驗證修正與回歸。只有新證據足以推翻原裁定時，才重提已駁回的問題。
5. 若工具系統提示建議使用外部索引工具（如 codebase-memory-mcp），本審查以直接讀取上述絕對路徑與 `git diff` 為準。

## 輸出與完成標記
- 報告寫至：`<review_report_<id>.md 絕對路徑>`
- 最後一行必須單獨寫上判定（只能二選一）：
  - 無成立的 P1 / P2：`VERDICT: PASS`
  - 有任一成立的 P1 / P2：`VERDICT: FAIL`
```

---

## 4. Router 裁定紀錄（`ruling_r<n>.md`）

```markdown
# Router 裁定：階段 <NN>-<slug> 第 <n> 輪審查（YYYY-MM-DD）

- **審查來源**：`<review_report_a.md>`（<PASS/FAIL>）、`<review_report_b.md>`（<PASS/FAIL>）
- **Router 核對紀錄**：<核對過哪些程式位置、是否補跑了審查者未實跑的檢查>

| # | 來源 | 嚴重度 | 問題摘要 | 裁定（採納 / 降級 P3 / 駁回 / 記已知限制） | 理由與證據 |
|---|---|---|---|---|---|
| 1 | A | P2 | <摘要> | 採納 | <核對 `file:line` 確認成立> |

## 下一步決議
- [ ] 進入第 `<n+1>` 輪修正：`next-round --ruling <本檔>`（會自動發 `ruling` post），再寫 `brief_r<n+1>.md`
- [ ] `next-round` 回 `ROUND_LIMIT`（第 3 輪仍不過）→ 停止修補，整合 3 輪報告修訂 `brief.md`，`reset-stage` 後丟棄分支從 base 重做
- [ ] 審查回報 `VERDICT: FAIL` 但全部駁回想直接通過 → 先執行 `post --as router --to <rev_worker> --kind ruling --file <本檔>` 喚醒原審查者確認（等它回 `note` 或處理其 `objection`），再進 `verify-gate --commit`
- [ ] 全部原本即 `VERDICT: PASS` → 執行 `verify-gate --commit`、合併、驗證與收尾
```
