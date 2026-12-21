---
name: superagent-pstack
description: 整合 agent-home 的 superagent 編排與 worker 端 pstack 方法論（poteto-mode、playbooks、interrogate、blast-radius、correct、formal verification），執行多工 Swarm、動態時間盒自治開發與休眠／關機斷點續跑。當使用者要以 superagent 調度多 worker 搭配 pstack 推進多階段任務時明確呼叫。
disable-model-invocation: true
---

# Superagent × Pstack 自治編排

你是主控 **Router**，透過 `superagent` skill 調度 worker 推進任務（不直接寫程式或跑長測試）。所有底層指令與狀態格式以 `.apm/skills/superagent/SKILL.md` 及其 `references/` 為準。

**核心分工前提**：
- **Router 零 `pstack` 依賴**：`pstack` 僅安裝於 worker 使用的 harness，Router 本身不假設已安裝 `pstack`，也不直接調用任何 `pstack` skill；所有要讓 worker 執行的 `pstack` 規則，一律透過 `stages/<stage>/brief.md` 指派。
- **薄合約、不寫計畫**：貼合 `pstack`「不寫實作計畫、直接開工」的理念，`brief.md` 只寫目標、邊界與驗收條件（What & Constraints），**不寫實作步驟（How）**。

## 觸發與參數擷取

直接從使用者當次對話擷取（缺目標專案或核心需求時，在 Intake 一次用純文字問完）：

- **任務目標（Objective）**：跨 Stage 的整體需求、Issue 或待清理的開發任務（拆進單一 Stage `brief.md` 的合約為 **Mandate**）。
- **時間盒／結束條件（動態）**：
  - 指定時長或截止點（如「跑 2 小時」、「17:30 前收尾」）：截止前預留 10–15 分鐘停止開新 stage，專心收斂與產出簡報。
  - 指定階段目標（如「先完成 Stage 1–2」）：達成即停。
  - 未指定：於當前工作階段持續推進，隨時回應「先停／收尾／要關機了」進行安全中斷。
- **可選覆寫**：併發上限、沿用既有角色授權、額外紅線。

## 啟動前檢查（全新啟動／重開機續跑）

1. 讀 `agent-home` 根目錄 `AGENTS.md` 與 `@repos.local.md`，列出目標專案完整路徑並以 `git -C <path> remote get-url origin` 比對 remote；讀取前先 `fetch`，修改前先 `status`；跨 2 個以上 repo 先停下詢問。
2. 載入 `superagent` skill（`SKILL.md` 與 `references/backends.md`、`brief_templates.md`、`watchdog_protocol.md`）。
3. 執行 `init` 登記（或更新）Router 端點；所有執行期狀態集中在 `.superagent/<owner>-<repo>/`（不寫入目標專案）。
4. **斷點續跑檢查**：若 `.superagent/<owner>-<repo>/state.json` 或 `handoff-brief.md` 已存在，執行 `board`、`read --as router` 與 `overview`，略過已過 `verify-gate` 的 stage，直接從上次保留的 Stage 分支與工作目錄（主目錄或 `.worktree/<stage>`）和未完成 stage 續跑；續派前依第 2 節核對該 stage 的角色。
5. 非核心阻斷的缺失標為 `'unknown'`，按最保守安全假設推進並記錄；僅在影響核心產品語意、跨 repo 或無法安全自動恢復時停下詢問。

## 1. Intake 與 Swarm 拓樸路由

- 用不超過 3 行複述：**Objective**、交付物、不在範圍內事項、時間盒／結束條件。
- **可選前置掛鉤（`be-delusional`）**：若需在拆 Stage 前拉高目標上限，可先跑 `be-delusional`（維持 `disable-model-invocation: true` 與 Stop Gate）。由 Router 直接讀取 `.apm/skills/be-delusional/SKILL.md` 執行，並於 Stop Gate 停下待 Owner 核准。核准後的 **Proof Bar** 與 **Hard Invariant** 歸屬整體 **Objective**；拆解 Stage 時，只將與該 Stage 相關的部分拆入對應 `brief.md` 的 **Mandate** 區塊，並保留該 Stage 的 `scope`（File Scope）區塊。
- 依任務性質挑選 **Swarm 拓樸**與指派給 worker 讀取的 **`pstack` 檔案清單**：

| 任務性質 | `superagent` Swarm 拓樸 | 指派給 worker 讀取的 `pstack` 檔案（相對 `pstack/skills/`） |
| :--- | :--- | :--- |
| 不熟的系統／先摸邊界 | **Exploration**：先派唯讀偵察 stage，再寫實作 brief | `how/SKILL.md`、`why/SKILL.md` |
| 明確功能開發 | **Parallel Coverage**：每個獨立切片各開一個 stage；兩個以上同時修改才各開 worktree | `poteto-mode/SKILL.md`、`poteto-mode/worker.md`、`poteto-mode/playbooks/feature.md`（複雜加 `architect/SKILL.md`、`statechart/SKILL.md`） |
| 修 Bug／回歸問題 | 單一 stage 在專案主目錄開分支；多個 stage 同時修改才各開 worktree | `poteto-mode/SKILL.md`、`poteto-mode/worker.md`、`poteto-mode/playbooks/bug-fix.md`、`tdd/SKILL.md`（深層追查加 `poteto-mode/playbooks/runtime-forensics.md` 或 `poteto-mode/playbooks/trace-forensics.md`） |
| 重構／大型遷移 | **Parallel Coverage** + 分階段驗證 | `poteto-mode/SKILL.md`、`poteto-mode/worker.md`、`poteto-mode/playbooks/refactoring.md`（跨階段加 `poteto-mode/playbooks/multi-phase-plan.md` 或 `figure-it-out/SKILL.md`） |
| 效能調校 | 單一 stage，在專案主目錄開分支 | `poteto-mode/SKILL.md`、`poteto-mode/worker.md`、`poteto-mode/playbooks/perf-issue.md`、`benchmark-checklist/SKILL.md` |
| 高不確定性／架構選型 | **Arena**：每個候選各開一個獨立 stage（避免失敗日誌互擋 `verify-gate`），Router 評比後擇優融合 | 各候選讀 `poteto-mode/playbooks/prototype.md`（或 `feature.md`） |
| 跨模型獨立審查 | **Gauntlet**：實作完成後，同 stage 平行派 1–2 個 `review` role | `interrogate/SKILL.md`、`blast-radius/SKILL.md`（效能加 `benchmark-checklist/SKILL.md`；純文件／規則加 `no-prose/SKILL.md`） |

## 2. 薄 Brief 合約、角色設定與隔離派工

- **預設跳過「專派 worker 寫 brief → 審 brief」**：一般 stage 由 Router 執行 `stage-new --stage <s> --goal <g>`（Owner 會在真實環境看到結果時加 `--user-visible`，事後才發現就跑 `mark-user-visible --stage <s>`）後，直接寫完 10–15 行薄合約 `stages/<stage>/brief.md` 即 `dispatch` 開工（僅高風險大重構才前置審 brief）。**不可手改 `<worker>.prompt.md`**，`dispatch` 會自動生成並覆寫它。
- **薄 `brief.md` 範本（只寫合約，不寫實作步驟）**：

````markdown
# <stage> 合約
- Mandate（目標）：<1–3 句預期結果；若 Objective 含 Proof Bar／Hard Invariant，僅拆入本 Stage 相關條目>
- 允許改動範圍（File Scope）：`verify-gate --commit` 只認下面的 `scope` 區塊。一行一個 glob，相對 Workspace 根目錄；`**` 跨目錄，`*` 不跨 `/`。範圍外的檔案會被逐一列名擋下，例外要 Owner 逐檔 `--owner-ack '<路徑>=<理由>'`。

```scope
<負責的目錄>/**
test/**
```

- User-Visible Acceptance（僅 `--user-visible` 階段）：Worker 可協助部署與真實環境截圖並回報 Router；由 Router 核對 `served_commit` 後依 `superagent/SKILL.md` §5 寫入 `stages/<stage>/acceptance.json`。
- 禁止與紅線：不合併 main、不 force push、不跨範圍改檔、不碰資料庫遷移或對外發佈
- 驗收指令（必過 exit=0）：`<指令>`。輸出寫到 <logs 絕對路徑> 下的 `.log`，每份最後一行單獨寫 `exit=<結束碼>`；第 n 輪修正的檔名加 `r<n>_` 前綴。
- pstack 讀取：全部 pstack skill 設為 disable-model-invocation: true，勿等自動觸發。開工前先定位本機最新版 pstack 根目錄（優先選含 `skills/poteto-mode/worker.md` 的版本，如 `~/.codex/plugins/cache/...` 或 `~/.claude/plugins/cache/...`），直接 Read 以下檔案：<依第 1 節填入清單>（TS 檔補讀 `typescript-best-practices/SKILL.md`）。找不到則依本合約執行並在報告註明 `pstack: unavailable`。
- Worker 邊界：
  1. 禁用 `pstack` 內的 `swarm`、`autonomous-run`（`/loop`）、`opening-a-pr`、`shipping` 與 `pull-request`；禁止透過 `hc`／Orca 派工或另建 worktree。
  2. 僅在指定 skill 明確要求時（如 `no-comments`、`interrogate`）可使用 harness 內建 subagent，但不得修改 worktree 以外檔案，且 `post --kind done` 前須全部結束。
  3. 實作收尾前套用 `no-comments/SKILL.md`、`unslop/SKILL.md` 與 `show-me-your-work/SKILL.md` 實測紀錄，結尾寫出報告（末行 `DONE_<STAGE_ID>`）並 `post --kind done`。`show-me-your-work` 要求的跨廠商交叉審查跳過，由 Router 派的 `review` 角色負責。
  4. commit 一律實際呼叫 `commit` skill，報告寫明有呼叫。改到 UI 時，用 ego-lite（`ego-browser` skill）或 agent-desktop 實際跑過畫面和流程，報告附結果。
````

- **角色設定與派工**：
  - **固定角色（Owner 定案，不要再改）**：`write` 用 `hc + claude opus high`，`review` 用 `hc + codex gpt-6.3-astra medium`。superagent 內建的 review 預設是 `gpt-6.1-terra high`，與定案不同：`init` 回 `CONFIG_MISSING` 時跑 `init --use-defaults`，再把 `.superagent/<owner>-<repo>/config.json` 的 `kinds.review` 改成 `{"ade": "hc", "cli": "codex", "model": "gpt-6.3-astra", "effort": "medium"}`；已有設定檔時先核對 `kinds`，不一致就改回定案值。這兩組值不用再問 Owner。
  - 一般階段直接以 `stage-new --stage <s> --goal <g> --with-default-roles` 一次註冊 `impl`（`write`）與 `review`（`review`）。首次或 `kinds` 變更時回 exit 3（`ROLE_CONFIRM_REQUIRED`）：提案值與固定角色一致就直接補 `--confirm`，不一致代表 `kinds` 被改過，先改回再跑。後續階段設定未變動即直接沿用。自訂角色（如 `perf-review`）用 `set-role --confirm`，ade、cli、model、effort 照所屬 kind 的固定角色。
  - **既有 stage 的角色不跟著 `kinds` 改**：角色建立時就寫進 `state.json` 的該 stage，改 `kinds` 只影響之後新建的角色。續跑前用 `board --stage <s>` 核對；還沒派工的舊角色用 `set-role --stage <s> --role <r> --ade hc --cli <cli> --model <model> --effort <effort>` 明列四欄改成定案值，已在跑的 worker 照 `effort` 鎖定不動。
  - **不用 `native`**：本 skill 的角色一律用上面的固定角色，偵察等輕量 `write` 角色也一樣（`kind=review` 用 `ade=native` 本來就會被 `NATIVE_REVIEW_FORBIDDEN` 擋下）。
  - **`effort` 鎖定**：所有角色的 `effort` 依所屬 kind 鎖定（`write` high、`review` medium），Router 不提案調整。工作途中不調整 `effort`，避免快取失效。
  - 只有一個 stage 在修改時，Router 先在目標專案主目錄 `git -C <目標專案> switch -c feat/<stage>`，再以 `dispatch --stage <s> --role <r> --marker DONE_<STAGE_ID>` 啟動，worker 在主目錄工作。多個 stage 同時修改時（同時併發預設 2–4 個、上限 6 個），才改加 `--create-worktree-branch feat/<stage>`，預設自動建立在 `<目標專案>/.worktree/<stage>` 並寫入目標專案 `.git/info/exclude`。worker 指令優先使用 `python3`（`>= 3.10`），不符才退回 `uv run --no-cache`。
  - 所有交接一律透過 `board.jsonl`，由 Router 透過 `read --as router` 彙整拍板。

## 3. 執行監控、時間盒與修正迴圈

- **監控與推送（對齊實測行為）**：
  - 本機有裝 `hc` 時，`dispatch` 會自動啟動 `watch`；Router 在 Orca 時，`watch` 跑在 Orca terminal 補推（快速輪詢每 `fast_poll_sec` 2 秒檢查、同批未讀冷卻 `retry_cooldown_sec` 10 秒，完整巡檢維持 `poll_interval_sec` 180 秒）。
  - `hc + codex` 沒有 Stop hook，需依賴 `watch` 巡檢；疑似卡死先以 `diagnose --worker <id>` 檢查終端畫面與子行程樹。
  - **禁止阻塞推送**：仍有 active worker 時，Router 不可開著互動式提問框（如 `AskUserQuestion`），一律用純文字詢問。
- **最多 3 輪（`max_review_rounds=3`）**：實作 → 審查 → Router 撰寫 `ruling_r<n>.md` → `next-round` 續派修正。修正輪的 `brief_r<n>.md` 不能放寬或改變 `scope`，gate 只認 `brief.md` 的區塊；範圍外的檔案只能由 Owner 逐檔 `--owner-ack`。偶發失敗最多重跑一次；再失敗或達 `ROUND_LIMIT`（exit 2）時原則停止該 stage（不硬推、不無限 `reset-stage`），記錄失敗指令、日誌路徑與一句擱置原因並以 `close-worker` 清理。僅在 Owner 明確核准時（如 PR review 修正），才以 `next-round --owner-ack "<理由>"` 開啟單輪 **Rule Exception**（綁定 Stage／Attempt／Round、記入 `round_history`、不影響 Attempt）。
- **時間盒感知**：距截止時間剩 10–15 分鐘或收到收尾指令時，停開新 stage，進入第 7 節。

## 4. 跨模型審查與閘門驗收

- `write` worker 發出 `post --kind done` 後，Router 派跨模型 `review` worker（單一或 **Gauntlet** 平行 role）讀取 `interrogate/SKILL.md` 與 `blast-radius/SKILL.md`（無 `pstack` 時走「對抗找漏洞＋實跑受波及測試」準則）：
  - 只保留實測可復現並附日誌的問題，未驗證的臆測直接移除；
  - 輸出含 `VERDICT: PASS` 或 `VERDICT: FAIL` 的 `report-<角色>.md`。
- `review` 角色不共用實作的 `brief.md`（它的末行標記是 `DONE_<STAGE_ID>`）。`dispatch --stage <s> --role <r> --worktree <目標專案>/.worktree/<stage>` 未傳 `--brief` 時會自動產生唯讀 `stages/<stage>/brief-review.md` 並套用預設標記 `VERDICT: PASS|VERDICT: FAIL`（有特殊審查重點時再先寫 `brief-review.md` 或另傳 `--brief`）；派工進實作的同一個工作目錄（實作在主目錄時不帶 `--worktree`），不加 `--create-worktree-branch`。
- 宣告完成前必過 `verify-gate --stage <s> --report <f> --marker <m> --commit <SHA>`，確認完成標記、無佔位符、本輪日誌皆 `exit=0`、已正確 commit、無未解 `objection` 或 `VERDICT: FAIL`、改動都在 brief 的 `scope` 區塊內，且使用者看得到的階段有對上這個 commit 的 `acceptance.json`。

## 5. 錯誤沉澱與高風險形式化驗證

- **錯誤沉澱（`pstack:correct`）**：同一錯誤出現 2 次時，派短小 `write` 修正輪次或獨立 stage，於 `brief.md` 指示 worker 讀取 `pstack/skills/correct/SKILL.md`，依「架構 → 型別 → lint → 測試 → 文件」轉成目標專案內的自動化檢查並拿真實錯例驗證。無法自動化防堵時，才由 Router 在 `.superagent/<owner>-<repo>/rules.md`（不進目標專案版控）加一行規則，並在後續 `brief.md` 與 `ruling_r<n>.md` 引用。
- **形式化驗證（僅限高風險核心：併發、重試、狀態機、parser；一般 CRUD／UI 不開）**：
  1. **建立**：首次觸及高風險核心模組時，派獨立 `write` stage 讓 worker 讀 `create-formal-verification-skill/SKILL.md`，在**目標專案本地**建立形式化驗證 skill。
  2. **把關**：後續動到受保護模組的 stage，直接將該形式化驗證指令納入薄 `brief.md` 與 `verify-gate`（必過 `exit=0`）。
  3. **防飄移**：大重構後或驗證失敗時，派維護輪次讓 worker 讀 `maintain-formal-verification-skill/SKILL.md`，明確判定是模型飄移（更新 model）或程式碼真 bug（退回 `next-round`）。

## 6. 紅線審批與 PR 流程

- 以下操作未經 Owner **Red-Line Approval** 絕對不做：合併到 `main`（或受保護主分支）、`git push --force`（含 `--force-with-lease`）、在 `agent-home` 本身執行 `git commit`、資料庫遷移、刪除正式資料、任何花錢或對外公開（發 PR／Issue／外部推播）的操作。
- 碰到紅線只暫停該 stage，把最後一步前的工作（分支 commit、過 `verify-gate` 的報告與待執行指令）全部備妥，其他 stage 照常推進。
- **Post-Verify Gate PR 順序與更新邊界**（詳見 `superagent/SKILL.md` §5）：
  1. `Verify Gate` 通過 → 先出示證據 → 取得 Owner **Red-Line Approval** → Router 核對目標 repo、Stage 分支與已驗證 commit SHA → 於該 Stage Workspace 內呼叫 `pull-request`（含 `git push -u origin HEAD`；Worker 禁止呼叫）→ 產出附 PR 連結的 **Delivery Verdict**（不需 PR 則直接產出）。skill 呼叫的回報方式見 `superagent/SKILL.md` §5。
  2. 開 PR 後**保留 Workspace**（不觸發 `stage-close`）。PR 經授權建立後，同一 Stage 分支因 PR review 修正並重過 Verify Gate 的後續一般 push **免再次授權**；`git push --force`（含 `--force-with-lease`）仍屬紅線。
  3. PR review 修正消耗正常 Round（達上限用 `next-round --owner-ack "<理由>"`），產生新 commit 並重過 Verify Gate 後重新產出 Delivery Verdict。

## 7. Handoff、Delivery Verdict 與 Stage Closure

### A. Handoff（同機暫停／等待 Owner 拍板）

時間盒到期、達成階段目標或準備休眠／關機前執行。`handoff-brief.md` **僅供同機中斷續跑（Handoff），不是 Delivery Verdict**；完工報告一律依 `superagent/SKILL.md` §5 由 Router 讀 `done-or-not` 寫入目標專案**主目錄** `.reports/`（非 linked worktree）。

1. **停進程並保留現場**：對所有背景 worker 執行 `close-worker --worker <id>`（**不加** `--remove-worktree`，也**不跑** `stage-close`，保留待合併分支與未完成 stage 的工作目錄（主目錄或 `.worktree/<stage>`）供下次續跑或審閱，`handoff-brief.md` 記下實際目錄與分支）。
2. **輸出 Handoff 簡報**：依 `superagent/SKILL.md` §5 的 Handoff 格式寫入 `.superagent/<owner>-<repo>/handoff-brief.md` 並在對話中回報（另於白話總結補註本輪新增的自動檢查或 `rules.md` 規則）。

### B. Stage Closure（`stage-close` 觸發條件與磁碟清理）

`stage-close` 會歸檔 stage 並**預設自動移除 `.worktree/<stage>`**（主目錄不動，也不刪 git 分支；linked worktree 有未提交髒檔時會以 `WORKTREE_DIRTY` 擋下）。**開 PR 時絕不觸發 `stage-close`**，僅於以下條件與所有前置條件全過後執行：

- **正常結案（免 `--owner-ack`）**：PR 已合併（`gh pr view <PR> --json state` 為 `MERGED`，不用再問 Owner），或沒開 PR 而 Owner 確認不再於該 Workspace 修改，且該 stage 已過 `verify-gate --commit`（不帶 `--commit` 的 gate 不算）、無活著的 worker、無未解 Objection／待確認 Ruling → 執行 `stage-close --stage <s>`。PR 已合併時，再依 `superagent/SKILL.md` §5「合併後清理」先切回 main 快轉，再刪本機分支、清暫存、關終端機；沒開 PR 的結案不做這一步。
- **棄置結案（必帶 `--owner-ack "<原因>"`）**：Arena 落選候選、達 `ROUND_LIMIT` 決定放棄、或 Owner 裁定取消 → 先 `close-worker` 再執行 `stage-close --stage <s> --owner-ack "<原因>"`（若有未提交髒檔加 `--force-remove-worktree`）。
