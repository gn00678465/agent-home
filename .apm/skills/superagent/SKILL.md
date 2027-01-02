---
name: superagent
description: >-
  Run a multi-stage coding delivery as a Coordinator that never does the heavy work:
  it dispatches brief, implement and fix members (Claude Code, Codex,
  Antigravity) onto herdr-core (hc), Orca or the harness's own subagents, and
  coordinates them through a per-project board that pushes each post to its
  recipient, with a watchdog for members that stop without reporting, hit a
  prompt, or hang silently. Each change proves itself with the project's own
  commands; a second model checks only risky ones, once, as the last step. Use
  when delegating isolated worktree implementation, running a fix loop with a
  stop-loss, or supervising long-running agent workers.
---

# superagent：Coordinator–Member 交付流程

本文件的 member 指 Coordinator 派出的成員，不含 Coordinator 自己。指令、檔名和紀錄欄位沿用舊名：`router` 是 Coordinator，`worker` 是 member。

Coordinator 是執行這個 skill 的 agent，也是唯一和使用者（Owner）對話的窗口。重活交給 member；member 之間、member 和 Coordinator 之間的交接都走 board。

```text
Owner ⇄ Coordinator ──set-role, dispatch──▶ member（角色依任務命名：impl、migration、fix…）
          ▲                     │
          └──── board 推送 ◀────┘  post --kind done|ask
          ▲
          └──── watch：停了沒回報、卡在提示、靜默卡死
```

Coordinator 守則：

1. 不自己寫程式、跑長測試。Coordinator 對齊 Objective／Mandate、核對 brief、派工、讀證據、裁定。
2. 省 Owner 的注意力。工程細節自己裁定並寫進 Ruling；僅在明確確認點（`set-role --confirm`、Pre-Work Review 裁切）、**Rule Exception**、產品語意空白、無法安全自動恢復的阻塞、**Red-Line Approval** 與最終驗收時詢問 Owner，而且濃縮成一個有選項的問題。
   - **Red-Line Approval 清單**：合併主分支、`git push --force`（含 `--force-with-lease`）、在 `agent-home` 執行 `git commit`、資料庫遷移、刪除正式資料、花錢或對外發佈（PR、Issue、外部推播）；已授權開立的 PR，後續以一般推送更新同一分支免重授權（強制推送除外）。推送 Stage 的功能分支讓 CI 跑（不開 PR）不需授權。
3. Member 不直接對 Owner 說話，只透過 `post` 交接。
4. 以證據為準。交付或合併前一定要跑 `proof-gate`。什麼算高風險、哪些測試不能動，由專案預設分支上的 `VERIFY.yaml` 和語言 Preset 決定，語法見 [verify-yaml.md](references/verify-yaml.md)。

> **可選延伸（多模組／Swarm 編排）**：需要多 Stage 併發拓樸、時間盒自治或搭配 member 端 `pstack` 方法論時，可由 Owner 明確呼叫 `superagent-pstack`（`disable-model-invocation: true`）。此指標僅為可選參考，不自動觸發，避免與 `superagent-pstack` 形成循環呼叫。

## 檔案位置

所有紀錄放在 skill 所屬 repo（agent-home）根目錄下的 `.superagent/<owner>-<repo>/`，不放進目標專案。`<owner>-<repo>` 取自目標專案的 `origin`；沒有 origin 就用資料夾名稱。`.superagent/` 已列入 `.gitignore`，每台機器各自一份。要放在別處就設 `SUPERAGENT_HOME`。

**一個專案一位 Coordinator**：

- 只有 `init` 登記的那位能執行 Coordinator 的指令（開 Stage、派工、`proof-gate`、收尾，以及 `--as router` 的 `read`／`post`），其他人一律回 `ROUTER_CONFLICT`。要加快同一個專案，由這位 Coordinator 多開 File Scope 不重疊的 Stage。
- 工作牽涉幾個專案時，每個專案各自 `init`、各開 Stage，由同一位 Coordinator 用各自的 `--project` 協調先後。把 member 派到別的專案會回 `FOREIGN_WORKTREE`。
- 沒有 origin 的兩個專案資料夾同名時，後來的那個回 `STORE_CONFLICT`。加上 origin 或改資料夾名稱。

```text
.superagent/<owner>-<repo>/
  config.json     kinds（write / review 的預設）、監控門檻、重做上限
  members.json    Coordinator 端點、每個 member 的位置、讀取游標、告警計數
  state.json      目前階段；各階段的輪次、狀態、角色、最後一次 proof-gate --commit、重做紀錄
  board.jsonl     所有 post，一行一則，seq 遞增；階段歸檔後也整份保留
  pushes.jsonl    每次推送一行：時間、對象、seq、ade、是否送達、hc 回報的對方狀態與 started、stderr
  stages/<stage>/ brief.md、<worker>.prompt.md、report-<角色>[-r<n>].md、acceptance.json、proof/（證明檔）、logs/、logs-attempt<n>/、watchdog/
  archive/<stage>/ stage-close 歸檔的階段：stage.json（含收尾決定與 member 紀錄）、files/（原 stages/<stage>/）
  archive/_legacy-roles.json  init 從舊 config.roles 搬來的角色
```

## 指令

共 21 個子命令。除了 `overview`，一律以 `python3 <skill>/scripts/superagent.py <子命令> --project <目標專案>`（需 Python >= 3.10；不符時改用 `uv run --no-cache`）執行。加 `--output <檔案>` 會另外寫出完整 JSON；stdout 只印摘要。這個路徑不能在 superagent store（`<home>/.superagent/`）之內，否則子命令不會執行，什麼都不寫，結束碼為 1。給 member 與 watcher 的指令優先產生 `python3`（>= 3.10），否則退回 `uv run --no-cache`；腳本只用標準函式庫。

| 子命令 | 用途 |
|---|---|
| `init [--use-defaults] [--takeover]` | 載入或建立 config，並登記 Coordinator 端點。已有另一位活著的 Coordinator 時會擋下（`ROUTER_CONFLICT`），問過 Owner 才加 `--takeover` 接管；同一個 terminal，或原端點已離線則直接續跑。原本那位沒有 terminal 時查不到死活，有未結 stage 就擋下 |
| `set-role --stage <s> --role <名稱> [--kind write\|review] [--purpose] [--ade hc\|orca\|native] [--cli claude\|codex\|agy] [--model] [--effort] [--confirm]` | 建立或修改角色。新角色要給 `--kind`；沒加 `--confirm` 時只回傳建議值（exit 3），問過 Owner 才加 `--confirm` 寫入該階段；`kind=review` 禁止 `ade=native`（`NATIVE_REVIEW_FORBIDDEN`） |
| `stage-new --stage <s> --goal <g> [--base] [--user-visible] [--with-default-roles [--confirm]]` | 建立階段與 brief 骨架。從專案預設分支的 `VERIFY.yaml` 帶入驗收指令、受保護的測試、CI job 和專案條款。沒有這個檔案時，依根目錄的檔案選語言 Preset，不用另外設定。選不出 Preset 或設定寫錯時回 `PROJECT_FLOW_MISSING`，照訊息補 `VERIFY.yaml`。同名的未結階段目標不同時回 `STAGE_EXISTS`；開工後 `--force` 回 `CONTRACT_LOCKED`。`--with-default-roles` 依 `config.json` `kinds` 註冊 `impl`，並讓 Owner 一次同意 `impl` 和 `review` 的設定（首次或 `kinds` 變更須 `--confirm`） |
| `mark-user-visible --stage <s>` | 把既有階段補標成使用者看得到，並作廢上一次 gate 結果。沒有取消標記的指令 |
| `dispatch --stage <s> --role <r> [--brief <f>] [--marker] [--worktree <目錄>] [--create-worktree-branch <分支>] [--owner-ack <裁定>] [--contract-ack <裁定>] [--dry-run]` | 依角色設定啟動 member 並登記；工作目錄屬於別的專案時回 `FOREIGN_WORKTREE`。派 `write` 角色前檢查驗收條件（`brief` 角色除外），沒填完回 `CONTRACT_INCOMPLETE`；第一次派工就鎖定內容，之後改動要 Owner 同意並帶 `--contract-ack`。`review` 角色不帶 `--brief` 就是**跨模型檢查**：自動產生 `stages/<s>/brief-probe-<n>.md`，限制見「4. 跨模型檢查」；`review` 禁止 `ade=native`。指定 `stages/<s>/brief-ui-review.md` 時略過 `prior_rulings` 維持黑盒隔離，當輪用過的 `ui-review` 名稱不可重用（`UI_REVIEW_NAME_REUSE`）。帶 `--create-worktree-branch` 且未傳 `--worktree` 時預設建於 `<專案>/.worktree/<stage>` 並寫入 `.git/info/exclude` |
| `verify-proof --stage <s> --worktree <目錄>` | member 提交後執行：用專案預設分支的設定跑檢查指令、驗收條件裡的指令和防偷改檢查，證明檔存到 `stages/<s>/proof/`。用 `heavy` 包起來跑；沒通過 exit 1；有未提交的改動時照樣會跑，但 `proof-gate` 不採用那份證明檔 |
| `post --as <me> --to router\|<worker>\|all --kind brief\|done\|ask\|answer\|note\|alert\|ruling [--stage <s>] [--reply-to <seq>] [--owner-ack <裁定>] [--skip-check] --text\|--file` | 發 post 並推送通知；member 發 `done` 前先跑本地自檢（標記、佔位符、本輪既有日誌 `exit=`） |
| `read --as <me> [--peek] [--since N]` | 讀未讀的 post，並把游標推到最新 |
| `watch [--auto-nudge] [--loop]` / `watch-start` | 巡檢與背景啟動；詳見 [watchdog_protocol.md](references/watchdog_protocol.md) |
| `hook-stop --as <worker>` | member CLI 的 Stop hook 呼叫，Coordinator 不必手動執行 |
| `diagnose --worker <id>` | 單一 member 的畫面、日誌、子行程樹 |
| `proof-gate`（舊名 `verify-gate` 仍可用）`--stage <s> --report <f> --marker <m> [--commit] [--round N] [--owner-ack <路徑>=<理由>]… [--probe-unreproduced <日誌>] [--probe-ack <裁定>]` | 檢查完成標記、佔位符、本輪日誌 `exit=`、commit；帶 `--commit` 時另擋：這個 commit 沒有通過的證明檔、測試被改弱卻沒寫理由、該做的跨模型檢查還沒通過、看畫面的審查 `VERDICT: FAIL`、brief `scope` 區塊外的改動、`ci` 區塊列的 CI job 沒有在這個 commit 上成功，以及 `--user-visible` 階段缺真實環境驗收紀錄。見「5. 收尾」 |
| `preflight [--worktree <目錄>] [--timeout <秒>] [--confirm]` | 派工前檢查：預設角色是否已獲 Owner 同意，並照派工的方式真的啟動每一種角色，讓它在自己的沙箱執行 `config.json` `preflight` 列的指令。信任、登入、權限提示與指令失敗都算 FAIL。`--confirm` 登記 Owner 已同意 `kinds`。設定檔有 `preflight` 時，沒通過的角色 `dispatch` 會回 `PREFLIGHT_REQUIRED` |
| `heavy [--wait-timeout <秒>] -- <指令>` | 執行一個重的指令（編譯、測試套件、靜態檢查）。同一個 store（`<home>/.superagent/`）派工的所有專案共用一把鎖，一次只跑一個；可用記憶體低於 6 GB 時先等；等超過上限（預設 2400 秒）回 exit 75，指令沒有執行。鎖由作業系統持有，持有者結束就解開，不用手動清。每次的等待和執行秒數記在 `.superagent/heavy/runs.jsonl` |
| `next-round --stage <s> --ruling <ruling_r<n>.md> [--owner-ack <理由>]` | 跨模型檢查或 PR review 要求修正時開下一輪，並自動把 `ruling` 寫上 board；已到 `max_review_rounds`（預設 2，既有專案依 `config.json`）時回 exit 2 和 `ROUND_LIMIT`，帶 `--owner-ack` 才開啟單輪 Rule Exception（綁定 Stage／Attempt／Round、記入 `round_history`、不影響 Attempt） |
| `board [--stage <s>] [--all]` | 單一專案 **Stage Status**。每個未歸檔階段一行：狀態、輪次、gate、member 數、跨模型檢查次數；`--stage` 加列 member 與角色，`--all` 加列已歸檔階段 |
| `reset-stage --stage <s> --reason <r>` / `--owner-ack <裁定>` | 記一次從 base 重做（遞增 `attempt`，隔離舊裁定，驗收條件可以重寫；跨模型檢查次數不歸零）；達上限就停下交給 Owner |
| `close-worker --worker <id> [--remove-worktree]` | 結束 member 並清理。其他執行中的 member 或未結案的階段還在用同一個 worktree 時，`--remove-worktree` 回 `WORKTREE_IN_USE`（exit 1），member 也不關閉 |
| `overview [--detail] [--watch [秒]] [--json]` | 跨專案 **Portfolio Overview**，不帶 `--project`。加 `--detail` 展開所有未結 stage 的 `goal`、未解 `ask` 與近期 `ruling`；預設單行亦顯示 `unread`、閒置時間與推導的下一步。每個 store 一行：專案、分支與 worktree 數、最需要注意的 stage／round、active member 數、燈號（待 Owner 拍板／卡住或 `ROUND_LIMIT`／已過 `proof-gate` 待合併／待驗收／執行中／閒置）、最後一次工作事件時間。專案路徑取自 `repos.local.md`，沒列的用 `config.json` 的 `project_root`；格式不符的行會略過並列出警告；標籤不認得、`docs` 或 `[reference]` 條目的路徑不存在，或 `reference` 找不到同名條目也不是存在的路徑時也列出警告，但該行照常使用。`--watch` 預設每 3 秒刷新 |
| `amend-contract --stage <s> --owner-ack <裁定>` | 驗收條件鎖定後有新的決定時，重新鎖定改過的 `brief.md`，並通知進行中的 member。之前的證明作廢 |
| `stage-close --stage <s> [--owner-ack <裁定>] [--keep-worktree] [--force-remove-worktree]` | **Stage Closure**：把結束的階段移到 `archive/<s>/`，並預設自動移除該階段的乾淨 linked worktree（不刪分支；有未提交改動時會擋下）；`<home>/.superagent/machine.json` 有 `metrics_file` 時順便寫一行量測紀錄；觸發條件見「5. 收尾」 |

### 進度查詢路由

| 查詢類型 | 對應視角與指令 | 規則 |
|---|---|---|
| 單一專案進度 | **Stage Status**（`board [--stage <s>] [--all]`） | 若 Owner 點名的專案不在 `repos.local.md` 或缺本機路徑，先向 Owner 確認路徑再查 |
| 跨專案總覽 | **Portfolio Overview**（`overview [--detail]`） | 不帶 `--project`，一次列出所有 store |
| 有未結 Stage 時詢問進度 | 統一由 `superagent` 回答 | `done-or-not` 在存在未結 Stage 時讓位回 `superagent`，不由 `done-or-not` 搶答進度 |

各 ADE 的差異見 [backends.md](references/backends.md)，brief 範本見 [brief_templates.md](references/brief_templates.md)。

## 0. 設定（第一次用）

`init` 找不到設定檔時，會以 exit 3 和 `CONFIG_MISSING` 停下，並在輸出中附上 `defaults_preview`。裡面是兩種 kind 的預設：`write`（寫 brief、實作、修正，預設 hc + claude opus high）和 `review`（跨模型檢查、看畫面的審查，預設 hc + codex gpt-6.1-terra high）。兩種預設分屬不同廠商，檢查才是跨模型的。把它濃縮成一個問題問 Owner：照預設，或指定 ade、cli、model、effort。Owner 選預設才加 `--use-defaults` 重跑；有指定的就改 `config.json` 的 `kinds`。

設定檔不存角色。角色由 Coordinator 在派工前依任務或 Owner 的提示，建立在該階段上，見下一節。

已經有設定檔時，`init` 不會覆寫。Owner 要求換模型或 ADE 時才改設定檔；已經在跑的 member 不受影響。

### 角色

角色名稱由 Coordinator 依任務決定，例如一般實作叫 `impl`，資料庫遷移叫 `migration`。Owner 在提示裡指定的分工或模型（例如「請 Gemini 審安全」）優先。

建立新角色一律先問 Owner，分兩步：

```bash
# 1. 提案：不加 --confirm，exit 3 和 ROLE_CONFIRM_REQUIRED，輸出 proposal（建議值）和 from_kind_defaults（哪些欄位是沿用預設）
superagent.py set-role --project $P --stage 01-x --role migration --kind write --purpose "訂單表拆欄位"
# 2. Owner 同意或改了值之後，帶上最後的值和 --confirm 才寫入 state.json 的該階段
superagent.py set-role --project $P --stage 01-x --role migration --kind write --purpose "訂單表拆欄位" --model opus --confirm
```

- 問 Owner 時，一次列出這次階段要建立的所有角色，每個角色寫清楚用途和建議的 ade、cli、model、effort，並說明建議的理由。例如：`review` 類用和寫作類不同廠商的模型，檢查才是跨模型的。Owner 可以整批同意，也可以逐項改。
- **預設角色（`stage-new --with-default-roles`）**：只註冊 `impl`（`write`）。同一次也讓 Owner 同意 `kinds.review` 的設定；高風險改動要跨模型檢查時，`dispatch --role review` 直接用這份設定，不再問一次。首次或 `config.json` `kinds` 任一欄位（`ade`/`cli`/`model`/`effort`）異動時回 exit 3（`ROLE_CONFIRM_REQUIRED`），經 Owner 確認後加 `--confirm`；之後設定沒變就不重問。自訂角色仍走 `set-role --confirm`。
- 新角色一定要給 `--kind`。`kind` 決定建議值要取 `kinds.write` 還是 `kinds.review`，也讓 Coordinator 知道該用哪一份 brief 範本。`kind=review` 禁止使用 `ade=native`（`NATIVE_REVIEW_FORBIDDEN`，`native` 和 Coordinator 同廠商，不算跨模型）；`kind=write`（例如唯讀偵察）仍可使用 `native`。
- **`effort` 鎖定**：`effort` 由 Owner 於派工前指定（Coordinator 僅可提案）；工作途中不調整 `effort`，避免快取失效。
- 同一階段內調整已有的角色，就再跑一次 `set-role`。不需要 `--confirm`，`kind` 也不用重給。
- `dispatch --role` 只接受該階段有的角色，不向別的階段借。沒有就回 `ROLE_UNDEFINED`。啟動參數一律從 `state.json` 來，不靠 Coordinator 記。
- 舊版的角色存在 `config.json` 的 `roles`。`init` 會先把它寫進 `archive/_legacy-roles.json`，再從設定檔移除，並在輸出列出搬了哪些角色。歸檔檔已有的角色不會被覆寫。

### 派工前檢查（Owner 離開前）

會停下來等人的事，要在 Owner 還在時全部找出來，一次問完：

1. `config.json` 加上 `preflight`，列出 brief 會叫該類角色執行的指令，寫法要和 brief 一致：`{"write": ["…"], "review": ["…"]}`。指令要短，每個上限 60 秒。
2. 執行 `preflight --worktree <member 的工作目錄>`。有 FAIL 就先修，修好再跑。
3. 列出後續所有階段需要 Owner 決定的事：規格沒寫的、稿件矛盾、既有測試要放寬、驗收條件要改、跨模型檢查次數用完仍有問題、範圍外的檔案。每項附預設作法，一次問完，答案寫進每個階段都會引用的共用規則。
4. 換模型、換 CLI 或 brief 用了新的指令後重跑。

## 1. Intake

只釐清會影響交付結果的問題。

- 問題不明時，請 Owner 描述最近一次遇到困難的經過。
- 方向不明時，Coordinator 提出不同解法，說明取捨並推薦一個方向。
- 關鍵決策未定時，按需載入 `grill-me`。需同步更新文件時選 `grill-me-with-doc`。若對應 skill 未安裝或無法載入，由 Coordinator 直接訪談。

目標與成功條件明確後，先拆 Stage，再逐一執行 `stage-new`，將目標、交付範圍與驗收方式寫入 `brief.md`。拆解的目的是讓 Stage 同時進行：

- **拆不拆**：一位 member 讀得完、做得完就是一個 Stage。要讀的內容加上過程預計超過 20 萬 token 時，依功能目錄切開。只要幾分鐘就做完的，併回去。
- **共用的先做**：兩個以上 Stage 都會改的元件，抽成前面的 Stage；其他 Stage 從它通過 `proof-gate` 的 commit 開始，同時進行。
- **共用文件最後改**：各 Stage 把要補的內容寫進報告，由最後的 Stage 統一更新。
- **File Scope 寫到功能目錄**，例如 `src/features/login/**`。範圍重疊的 Stage 依序做，不重疊的同時派工。
- **brief 要自足**：直接附上需要的規格段落，讓 member 不必讀整份文件。

## 2. Brief 與 Pre-Work Review（開工前審查）

複雜的階段先派一個 `write` 類角色（例如 `brief`）補齊 `brief.md`。brief 要有 Mandate、Proof Contract（驗收條件）、`scope`（File Scope）區塊、驗證指令和完成標記，路徑一律寫絕對路徑（`scope` 區塊例外，見下）。

允許改動範圍（**File Scope**）寫在 brief 的 `scope` 區塊，`proof-gate --commit` 只認這個區塊，不讀散文。一行一個 glob，相對 Workspace 根目錄；`**` 跨目錄，`*` 不跨 `/`，結尾 `/` 代表整個目錄，`#` 開頭是註解。`stage-new` 產生的骨架帶一個空區塊，空區塊代表不允許改任何檔案。範圍只認 `brief.md` 的區塊：修正輪的 `brief_r<n>.md` 不能放寬或改變範圍，裡面的 `scope` 區塊不生效。修正輪需要改範圍外的檔案時，只能由 Owner 逐檔 `--owner-ack`。

區塊寫法：

````markdown
```scope
src/features/agent/**
test/**
```
````

**Proof Contract（驗收條件）**開工前就要寫完，member 才能自己證明做對了。`stage-new` 帶入共用範本、專案的指令和專案條款，逐格填：

- 輸入、輸出、邊界：寫從外部看得到的結果，附至少一個具體例子。
- `proof-commands`：一行一個指令，全部通過才算做完。只列這次改到的測試，寫出名稱，合起來 2 分鐘內跑完；CI 負責的整套檢查不列。所有指令同時執行，不能共用暫存檔或連接埠。
- `conditional-commands`：改到某些路徑才跑的指令，由程式帶入，不用填。
- `risk`：`low` 或 `high`。改到登入、秘密或資料遷移，以及移除公開函式或旗標，程式會自動升為高風險，只升不降。程式看不出來的寫 `high`：改了公開函式的參數、檔案或資料格式，或會刪除、覆寫使用者的內容。
- `protected-tests`：已從專案設定帶入，不能刪；可以加這次特別要保護的測試。
- `expected-test-changes`：新行為會讓哪些既有測試的期望值跟著改，一行一條 `<路徑>: <測試名稱> -- <改成什麼，為什麼>`。先搜尋斷言舊行為的測試再填。列出的改動不升高風險；沒列出的會升，而且開工後不能補列。規則見 [`verify-yaml.md`](references/verify-yaml.md)「事先說明的測試改動」。

沒填完，`dispatch` 不派實作者。派出後內容就鎖定。實作期間有新的決定時，先問 Owner，改好 `brief.md`，再執行：

```bash
superagent.py amend-contract --project $P --stage 01-x --owner-ack "<裁定>"
```

它重新鎖定內容、記下裁定，並通知進行中的 member 重讀。member 不用關掉重派。之前的證明作廢，要再跑一次 `verify-proof`。檢查者正在檢查時會拒絕（`PROBE_RUNNING`），等報告出來再改。要換 member 時，才用 `dispatch --contract-ack "<裁定>"`。

CI 負責的檢查寫在 brief 的 `ci` 區塊：一行一個 GitHub CI 的 job 名稱。原則是**同一個 commit 的同一項檢查只跑一次**：

- 寫 brief 前，先讀專案的 CI 設定，確認每個 job 實際跑什麼。CI 會跑的整套測試和靜態檢查，本機不再重跑。
- `ci` 區塊已帶入專案設定的 job 名稱，核對後再開工。
- 本機跑兩種：這次改到的測試，以及 CI 沒有的檢查。CI 少了某個平台、少了某個平台的資料競爭檢查，或沒有實機比對、改壞測試，那一項就留在本機，逐項寫進 `proof-commands`。
- 專案沒有 CI，或 origin 不在 GitHub 時，單獨寫一行 `none: <理由>`，全部檢查照舊在本機跑。
- 本機每個重的指令都用 `heavy` 執行，一次只包一個指令，跑完就讓出。

Owner 會在真實環境看到結果的階段（介面、部署、CLI 行為），`stage-new` 時加 `--user-visible`；開了才發現的，用 `mark-user-visible` 補標。**User-Visible Acceptance** 格式見「5. 收尾」。

- **Pre-Work Review（可選，減法審查）**：派工前可對 Objective、Mandate 或架構提案跑 `subtractive-engineering`（其內部呼叫唯讀 `subtractive-brake`）攔截疊床架屋與過寬範圍。因 `subtractive-engineering` 設為 `disable-model-invocation: true`，由 Coordinator 直接讀取其 `SKILL.md` 執行（或由 Owner 手動執行），產出裁切建議後**停下待 Owner 確認再派工**。範圍小且已收斂的 Stage 可直接跳過。此步驟僅屬開工前審查，勿與 `review-forge`（Standalone Review）或跨模型檢查混淆。
- **Brief 紅隊審查（可選）**：關鍵階段可再派一個 `review` 類角色，帶自己寫的 `--brief` 去審 `brief.md`（不算跨模型檢查的次數）：工程空白由 Coordinator 補進設計並以 `post --as router --to all --stage <s> --kind ruling` 留紀錄，產品空白問 Owner。

## 3. 實作

實作中若發現局部修補仍會保留錯誤的核心流程，立即停止修補，不必等到達輪數上限。把證據和修訂後的驗收條件寫回 `brief.md`。依「修正、重做與上限」執行 `reset-stage`。成功後回到步驟 2，從 base 重新派工。

```bash
superagent.py set-role --project $P --stage 01-x --role impl --kind write             # 提案，問 Owner；本階段已建立過就跳過
superagent.py set-role --project $P --stage 01-x --role impl --kind write --confirm   # Owner 同意後
superagent.py dispatch --project $P --stage 01-x --role impl --marker "IMPL DONE" \
  --create-worktree-branch feat/01-x  # 是否帶依 agent-home `AGENTS.md`「工作規則」第 1 條；預設建於 $P/.worktree/01-x，並自動加入 .git/info/exclude
```

`dispatch` 依角色設定做這些事：

- 啟動 member，並在 board 記一則帶 `stage`、`round`、`attempt` 的 `brief` post；若本階段（同 `attempt`）已有 `ruling`，會自動注入 member 的 prompt 檔。
- hc 上的 claude member 會掛上 stop hook：沒 post 就結束回合會被擋回去。其他組合靠 watch。
- 自動啟動 `watch` 迴圈。Coordinator 在 Orca 時開一個 Orca terminal 來跑，其他情況用 hc 背景 terminal。
- 角色是 `native` 時，輸出 `native_spawn.prompt`。Coordinator 用自己的 subagent 工具把它原樣交給 subagent。

`dispatch` 輸出的 `Report:` 就是這次的報告路徑，`proof-gate --report` 用它。同一個角色再派一次（例如關掉卡死的 member 後重派）時，報告依序改成 `report-<角色>-r2.md`、`-r3.md`，舊報告保留，它的完成標記也不會讓 `watch` 把新 member 當成已完成。同一 `(stage, attempt, round, role)` 預設最多派工 `max_dispatches_per_round` 次（預設 3），超過回 `DISPATCH_LIMIT`（exit 2），需 Owner 附 `--owner-ack "<理由>"` 解鎖。`--report` 指定的檔案已經存在時，`dispatch` 回 `REPORT_EXISTS`。

member 執行 `post --kind done` 時，會先在本地檢查完成標記與佔位符；非 `review` 角色還會檢查本輪既有日誌的 `exit=`（空日誌不擋，避免誤擋 `brief`；特殊情況可加 `--skip-check`）。沒過會直接在 member 端 exit 1 退件，不會送進 board。

派完工就結束這一回合。member 發 post 時，通知會推到 Coordinator：

- hc：通知直接出現在對話中。
- Orca：member 的 post 當下推不到 Coordinator。hc member 沒有 Orca 身分；Orca member 寄的信被 Orca 記成任務備註，不會送出。兩種都由 Orca terminal 裡的 `watch` 補推：快速輪詢每 `fast_poll_sec`（預設 2 秒）檢查一次，同一批未讀至少間隔 `retry_cooldown_sec`（預設 10 秒）才重推；完整巡檢每 `poll_interval_sec`（預設 180 秒）。Coordinator 在 Orca chat 時，通知直接出現在對話中；在 Orca terminal 時，先出現一行 `You have 1 orchestration message…`，跑 `orca orchestration check` 後才看得到通知。
- native：subagent 結束時由 harness 通知。

不管哪一種，都照通知裡的指令跑 `read --as router` 讀全文。通知寫著「另有 N 則未讀」時，代表還有其他沒讀的 post，可能包含推送被拒的那幾則。`read` 會一起列出。

Coordinator 停在對話框時，hc 會拒收推送。提問框（hc 回報 `blocked`、`kind: question`）開超過 `state_stall_sec` 又有沒送到的 post 時，watch 補推前會先按 Esc 取消提問，Coordinator 會看到提問被拒，可以改用文字再問；權限框不碰。Coordinator 正在 working 時，post 當下不推，免得通知排到回合結束才出現。Claude Code 閒置但背景有 Monitor 等工作時也回報 working，所以最舊的未通知 post 等滿 `state_stall_sec` 後，watch 就不管狀態直接推。`hc send` 結束碼 0 但回報 `started: false`（例如貼進 ctrl+o 對話紀錄檢視）也算沒送到。這幾種都不前進 `last_notified_seq`。watch 每輪比對 board 與 `last_notified_seq`，找出還沒通知到的未讀 post，在下一輪補推一則附未讀數的提醒；watch 只在沒有 `active`、`ready` member，且（Coordinator 有推送通道時）沒有尚未通知到的未讀 post 時休眠，三者在同一次加鎖讀取中確認。watch 的警報依階段分則發送，每則帶 `stage`。細節見 [watchdog_protocol.md](references/watchdog_protocol.md)。

- member 提交後自己跑 `verify-proof`，沒過就修到過，再發 `done`。它的 prompt 已寫好這行指令。
- 收到 `done`：跑不帶 `--commit` 的 `proof-gate`，沒過就退回補齊。過了就推送功能分支讓 CI 開始跑，不開 PR。member 不等 CI，名額直接給下一件工作。
- CI 失敗：再派一次寫作角色，附上失敗的 job 和日誌連結，同一輪修完，不跑 `next-round`。
- 收到 `ask`：決定後用 `post --as router --to <worker> --kind answer --reply-to <seq>` 回覆，member 會收到推送。member 不同意裁定也用 `ask` 提出；涉及驗收條件或產品取捨時問 Owner。
- 收到 `alert`：照 watchdog_protocol.md 的表格處理。

## 4. 跨模型檢查（最後一步，只在需要時做）

CI 全部成功後跑 `proof-gate --commit <SHA>`。它用專案預設分支的規則重算這個 commit 的風險和防偷改標記，`cross_model_check` 一行說明要不要檢查：

- **不需要**：低風險，而且沒有意外的測試改動。gate 直接通過，進入步驟 5。
- **需要**：高風險、測試被改弱（commit 寫了理由也算）、改了期望值但驗收條件沒有事先說明、或驗收條件的 `risk` 寫 `high`（手動指定就用這個）。只剩這一項沒過時，派一位和實作者不同模型的檢查者：

```bash
superagent.py dispatch --project $P --stage 01-x --role review --worktree <實作的工作目錄>
```

`proof-gate` 在 `project_verification` 下印出 `warning:` 時不會擋，但要處理：

| 提醒 | 做法 |
|---|---|
| `no file looks like a test` | 測試被改弱時查不出來。請寫作角色在 `VERIFY.yaml` 補 `tamper_test_files` |
| CI 用的引擎版本和這台機器不同，或無法比較 | 結果可能和 CI 不同。更新本機的 superagent，或請 Owner 決定要不要更新專案釘住的版本 |

設定指到不存在的路徑則會直接擋下。

檢查者拿到兩個檔案：`brief-probe-<n>.md` 有驗收條件、證明摘要和引用的文件段落，`brief-probe-<n>.diff` 有這次的改動。專案的長文件不整份給，也不讓 Claude Code 在啟動時載入，所以預設模型就裝得下。Orca 帶不進這個啟動設定，做法見 [`backends.md`](references/backends.md)。說明用共用範本，專案有 `probe_extra` 時加在後面。報告收到後 `close-worker`，再跑一次 `proof-gate --commit`：

- `VERDICT: PASS`：gate 通過。之後只有合併 `main` 進來時，結果繼續有效；程式再改過就由 Owner 決定（`--probe-ack`）。不擋合併的觀察記進報告或 PR，不為它再開一輪。
- `VERDICT: FAIL`：只有會弄丟資料、有安全漏洞、嚴重破壞契約的問題才會出現這個判定，報告附能重現的測試。先在這個 commit 跑那些測試：
  - **測試失敗，問題成立**：寫 `ruling_r<n>.md`，跑 `next-round`，派寫作角色修正，把重現的測試加進專案，並登記成 `verification/cases/<id>.json`（問題屬於哪一類；類型和規則寫在 `verification/replay.json`，同類第二次要寫規則；還沒有這個檔案時建立它）。修好之後，次數還沒用完就再派一次，它只看修正的部分；用完了就問 Owner。
  - **測試通過，問題不成立**：把輸出寫成日誌（最後一行 `exit=0`），用 `proof-gate --commit <SHA> --probe-unreproduced <日誌>` 放行。

每個階段**預設只檢查一次**，重做也不歸零。專案可以用 `VERIFY.yaml` 的 `max_probe_rounds` 調高。次數用完後，把報告、修正和建議交給 Owner；Owner 接受時帶 `--probe-ack "<裁定>"`。

| `dispatch --role review` 被拒 | 原因和做法 |
|---|---|
| `PROBE_TOO_EARLY` | 其他檢查還沒過。先讓 `proof-gate --commit` 只剩 `cross_model_check` |
| `PROBE_RUNNING` | 上一位還沒結束 |
| `PROBE_SAME_MODEL` | 和實作者同一個模型。用 `set-role` 換成另一家 |
| `PROBE_NEEDS_TEST` | 修正沒有動到任何測試。補上重現問題的測試 |
| `PROBE_NEEDS_CASE` | 修正沒有登記問題。新增 `verification/cases/<id>.json`，寫明類型和測試 |
| `PROBE_LIMIT` | 次數用完，或上一次已通過。問 Owner |

檢查者沒寫報告就結束（逾時、額度用完）不算次數，關掉後再派一位。

### 修正、重做與上限

一輪（**Round**）是一次寫作，加上它之後的檢查。`round` 記在 `state.json`，從 1 開始，只有 `next-round` 會加一。CI 失敗在同一輪修；跨模型檢查或 PR review 要求修正才開下一輪。

- `next-round --stage <s> --ruling ruling_r<n>.md` 會發出一則 `ruling` post，之後 `dispatch` 把本階段的 `ruling` 帶給新的寫作 member（不帶給檢查者）。接著寫 `brief_r<n+1>.md`；`scope`、`states` 和驗收條件仍以 `brief.md` 為準，日誌寫成 `logs/r<n+1>_*.log`。
- 已到 `max_review_rounds`（預設 2）時，`next-round` 回 exit 2 和 `ROUND_LIMIT`，`dispatch` 也會拒絕。brief 漏掉必要條件時，用 `reset-stage --reason "<brief 的結構性空白>"`，修訂 `brief.md` 並從 base 重做：`round` 歸 1、遞增 `attempt`、舊日誌移到 `logs-attempt<n>/`。Owner 明確同意多修一輪時（例如 PR review），用 `next-round --stage <s> --ruling ruling_r<n>.md --owner-ack "<理由>"` 開啟單輪 **Rule Exception**（記入 `round_history`，不影響 `Attempt`）。
- `proof-gate` 只檢查目前這一輪的日誌：第 1 輪是沒有 `r<n>_` 前綴的 `.log`，第 n 輪是 `r<n>_*.log`。已有證明檔時可以沒有日誌；有日誌就要 `exit=0`。要檢查別輪就加 `--round`（帶 `--commit` 時只能用當輪）。
- 同一階段最多重做 `max_stage_resets` 次（預設 2）。超過時，`reset-stage` 回 exit 2 和 `STAGE_HALTED`，`dispatch` 和 `stage-new` 都會拒絕。把 `reset_history` 交給 Owner 裁定，裁定後用 `reset-stage --owner-ack "<裁定>"` 解除。

### 與 Standalone Review（`review-forge`）的分界

`review-forge`（**Standalone Review**）由 Owner 另外要求，不算跨模型檢查的次數，也絕不直接寫入仍保留的 Stage Workspace。當 `review-forge` 產出且經 Owner 勾選的修正項目標落在保留中的 Stage Workspace 時，交回 Coordinator 走正規修正迴圈：

1. Coordinator 撰寫 `ruling_r<n>.md`（明列並引用對應的 `RF` ID）。
2. 執行 `next-round --stage <s> --ruling ruling_r<n>.md`（消耗一輪 Round；已達 `max_review_rounds` 時須附 Owner Rule Exception `--owner-ack "<理由>"`）。
3. 派 `write` Member 修正並重跑 **Proof Gate**。

## 5. 收尾、PR、Delivery Verdict 與 Stage Closure

`proof-gate --commit <SHA>` 通過後，依序執行：

1. **停進程、留 Workspace**：對該 Stage 的 Member 執行 `close-worker --worker <id>`（不加 `--remove-worktree`，保留 Workspace 供 PR、合併與驗收；Member 回報後仍停在輸入提示，不會自己結束）。
2. **先出示 Proof Gate 證據**：向 Owner 呈現已過 `proof-gate --commit` 的驗證摘要。
3. **開 PR（若需要）**：
   - 先取得 Owner **Red-Line Approval**。
   - Coordinator 核對目標 repo、Stage 分支與已驗證 commit SHA，於該 Stage Workspace 內呼叫 `pull-request`（包含 `git push -u origin HEAD`；**Member 禁止呼叫 `pull-request`**）。
   - 開 PR 後**保留 Workspace**，絕不於開 PR 時觸發 `stage-close`。
   - **PR 更新邊界**：PR 經授權建立後，同一 Stage 分支因 PR review 修正並重過 Proof Gate 的後續一般 push **免再次授權**；`git push --force` 仍屬紅線。
   - **PR review 修正**：消耗正常 Round；達 `max_review_rounds` 時以 `next-round --owner-ack "<理由>"` 開啟單輪 Rule Exception（綁定 Stage／Attempt／Round、記入 `round_history`、不影響 Attempt）。
4. **Delivery Verdict（完工判定）**：
   - Coordinator 直接讀取 `.apm/skills/done-or-not/SKILL.md`（`done-or-not` 維持 `disable-model-invocation: true`）產出 Delivery Verdict：已開 PR 時附 PR 連結，不需 PR 則直接輸出。若 PR review 產生新 commit 並重過 Proof Gate，須重新產出 Delivery Verdict。
   - 實證工件一律寫入目標專案**主目錄**的 `.reports/`（**絕不**寫進 linked worktree `<專案>/.worktree/<stage>`）。當 Coordinator 在 Stage Workspace 內作業時，不可依賴 `cwd`，須依 `repos.local.md`（或 `config.json` 的 `project_root`、`git -C <workspace> worktree list` 第一筆主工作樹路徑）定位目標專案主目錄。
5. **Handoff（同機暫停／交接）**：同機中斷、休眠或等待 Owner 拍板時，彙整 `board`、`overview`、`state.json`、`board.jsonl` 與各 stage `proof-gate` 結果寫入 `.superagent/<owner>-<repo>/handoff-brief.md` 並在對話中回報；僅供同機續跑，**不是** Delivery Verdict。格式包含：
   - **100 字以內白話總結**：已過 `proof-gate` 待合併、進行中、擱置與一句原因。
   - **待 Owner 拍板清單**：每項附推薦選項、證據路徑（`report`／`logs`）、風險與批准後可直接執行的指令。
   - **下次續跑切入點**：接續的 stage 與對應分支；不確定的一律寫 `unknown`。
6. **Stage Closure（`stage-close`）**：僅在 PR 已 `MERGED`（見 agent-home `AGENTS.md`「工作規則」第 2 條）或沒開 PR 而 Owner 確認不再於該 Workspace 修改，且下方前置條件全過後，才執行 `stage-close --stage <s>`。它把階段紀錄、該階段的 member 紀錄和 `stages/<s>/` 移到 `archive/<s>/`，並**預設自動移除該階段的乾淨 linked worktree**（不刪分支；需保留現場加 `--keep-worktree`，有未提交改動要強制刪除加 `--force-remove-worktree`）。

### `proof-gate --commit` 的檢查

只有帶 `--commit` 的 gate 會寫進 `state.json` 的 `last_gate`，`stage-close` 只認這筆。不帶 `--commit` 的 gate 照樣可跑，結果只印出來，不會蓋掉帶 commit 的結果。gate 執行期間若 stage 的 `user_visible`、`attempt`、`base`、`brief.md` 內容或派工狀態（`dispatch_seq`／進行中的 `dispatch`）變了，這次結果不記錄，回 `stage_unchanged` 失敗，重跑即可。

帶 `--commit` 時多這些檢查，沒過就把原因逐行印在該項 `FAIL` 底下：

- `project_verification`：驗收條件和開工時相同；這個 commit 有乾淨、通過的證明檔；用專案規則重算後，改弱的測試都在 commit 訊息寫了 `Test-Change-Reason: <路徑> -- <理由>`。結果的風險和標記數寫進 `last_gate`。
- `cross_model_check`：見「4. 跨模型檢查」。
- `failed_ui_reviews`：本輪看畫面的審查有 `VERDICT: FAIL` 就擋。修正後重派，或由 Owner 裁定：`post --as router --to <審查者> --kind ruling --owner-ack "<裁定>"`。

- `scope`：比對這個分支自己改的每個檔案和 brief 的 `scope` 區塊。起點是 stage 的 base；之後併入過預設分支時，改用最後一次併入的位置，別人的改動不算。範圍外的檔案逐一列名後失敗；brief 沒有 `scope` 區塊也失敗，訊息附區塊寫法。改名的檔案新舊路徑都要在範圍內。例外只能由 Owner 逐檔核准，每個檔案帶一次 `--owner-ack '<路徑>=<理由>'`；核准內容記進 gate 輸出的 `owner_acks` 和 `state.json` 的 `last_gate.scope_owner_acks`。stage 目錄下的 `brief_r<n>.md` 若帶 `scope` 區塊，gate 不採用，只在 `scope` 項底下提示「不生效」，判定不變。
- `ci`：用 `gh` 查這個 commit 的 CI。`ci` 區塊列的 job 都要成功；沒跑、還在跑、失敗、取消、略過、查不到，都算沒過。沒列的 job 失敗也算沒過，但可以略過。區塊留空就失敗。沒有這個區塊的舊階段照舊放行，輸出會註明 CI 結果未確認。
- `user_visible_acceptance`：只對標了使用者看得到的階段。`stages/<s>/acceptance.json` 必須存在，格式如下：

```json
{
  "served_commit": "a1b2c3d",
  "screenshots": ["shots/dashboard.png"],
  "deploy_steps": [
    {"step": "build", "done": true},
    {"step": "安裝到使用者環境", "done": true},
    {"step": "重啟 serve", "done": true}
  ]
}
```

`served_commit` 是驗收時真實環境 serve 跑的 commit，必須和 `--commit` 指向同一個 commit（短 SHA 可）。Coordinator 須核對實際部署版本與 `served_commit` 一致，將真實環境截圖複製進 `stages/<s>/`，再更新 `acceptance.json`。**設計審查截圖（`.impeccable/review/`）不是 User-Visible Acceptance 證據。**
  - **設計稿狀態模式（預設，新 `--user-visible` 階段）**：`stage-new --user-visible` 會在 `brief.md` 產生空的 ```` ```states ```` 區塊（留空或刪除即 FAIL；`brief_r<n>.md` 內的 `states` 不生效）。有設計稿的階段於 `brief.md` 逐行列出必驗狀態，並在每輪先部署後沿用既有 `review` 角色派黑盒 `ui-review`（`--name ui-r<n>-<s>`、`--brief stages/<s>/brief-ui-review.md`、`--report stages/<s>/report-ui-review-r<n>.md`，同輪重派序號接在輪次後面如 `ui-r2b-<s>`，名稱上限 32 字，輪次放前面才不會被截斷；Router 先驗 `base` 並由基準分支 `REVIEW.md` 抽出互動規則貼進 brief，不給實作 `brief.md`／`git diff`，`dispatch` 自動略過 `prior_rulings`）。`acceptance.json` 改填 `ui_review_report`（必為本輪 `brief-ui-review.md` member 的合法報告）與 `states` 陣列（每筆含 `state`、`screenshot`、`expected`、`actual`、`pass: true`），缺任一宣告狀態或 `pass != true` 即 FAIL。當輪所有 `brief-ui-review.md` 派工（含多審）皆不可留 `active` 且無 `done_seq`、且皆須具存在並含有效 `VERDICT` 的報告；缺檔／空檔／無標記者須已關閉並由關閉後派出的專屬當輪 `ui-review` 接替（一抵一，可串接；已有 `VERDICT: FAIL` 不可靠接替略過）。當輪 `ui-review` 名稱（含已關閉）不可重用。
  - **無設計稿模式（CLI／部署階段與舊進行中階段）**：在 `brief.md` 的 ```` ```states ```` 區塊單獨寫 `none: <理由>`（不可混列狀態），或舊進行中階段不含該區塊時，沿用頂層 `screenshots`（至少一張、相對 `stages/<s>/` 且非空、禁 `..` 與越界 symlink）。
  - `deploy_steps` 至少一步且每步 `done` 皆為 `true`。修正輪有新 commit 時，必須重新部署、全量重拍所有截圖並重派 `ui-review`（不套用 Diff-Only），絕不可沿用舊截圖僅修改 `served_commit`（屬 P0 偽造）。部署與截圖可派 Member；Coordinator 核對 `served_commit` 後寫入 `acceptance.json`。

### `stage-close` 觸發時機（與 `close-worker` 分界）

| 情境 | 動作 | 說明 |
|---|---|---|
| member 回報完成、逾時，或同機暫停（Handoff） | 只跑 `close-worker`（不跑 `stage-close`） | 只停進程、保留 Workspace 供審閱、合併或續跑 |
| `proof-gate` 剛過，或已開 PR 但尚未 `MERGED` | 只跑 `close-worker`（不跑 `stage-close`） | 保留 Workspace 承接 PR review 修正，並維持 `overview` 提醒 |
| **正常結案**：PR 已 `MERGED`（見 agent-home `AGENTS.md`「工作規則」第 2 條），或沒開 PR 而 Owner 確認不再於該 Workspace 修改 | `stage-close --stage <s>`（免 `--owner-ack`） | 須先關閉所有 member 且 `proof-gate --commit` 已過；歸檔並自動清 linked worktree |
| **棄置／取消結案**：Arena 落選、達 `ROUND_LIMIT` 放棄、或 Owner 裁定取消 | `stage-close --stage <s> --owner-ack "<原因>"` | 須先關閉所有 member；歸檔並自動清掉廢棄的 linked worktree（若有未提交髒檔加 `--force-remove-worktree`） |

`stage-close` 分兩步：先決定收尾，再整理檔案與 worktree。

決定收尾前，它檢查這些前置條件，不符就 exit 1，什麼都不寫：

- 該階段沒有 `active`、`ready` 的 member，也沒有進行中的 `dispatch` 保留槽。有活著的 member 時先 `close-worker`，並從它的 cleanup 輸出確認後端已停止。用了 `--skip-backend` 或停止失敗時，該 member 的行程可能還在跑；closed 代表 Coordinator 不再接收它的產出，所以它之後的 `post` 會被拒絕。
- 階段若已處於 `halted` 或 `round_limit`，即使已有舊的 `proof-gate --commit` 通過紀錄，也必須附非空 `--owner-ack "<裁定>"` 才能結案。其餘開放階段須最後一次 `proof-gate --commit` 在目前的 round 和 attempt 通過（不帶 `--commit` 的 gate 不算）；不符時須由 Owner 裁定後加 `--owner-ack "<裁定>"`，裁定會記進收尾決定。

條件都符合時，`stage-close` 在 `state.json` 的階段紀錄寫入 `closed`，內含時間、`owner_ack` 和該階段的 member 紀錄。同一次寫入也清掉指向這個階段的 `active_stage`。收尾決定只存在這裡，`archive/<s>/` 的檔案都不算。

決定收尾前若未帶 `--keep-worktree` 且未帶 `--force-remove-worktree`，也會檢查該階段獨立 worktree 是否有未提交改動；有髒檔時以 `WORKTREE_DIRTY`（exit 1）拒絕，不寫 state。

接著整理，依序做五步：

1. 移除該階段獨占的乾淨 linked git worktree（除非指定 `--keep-worktree`），並執行 `git worktree prune`。先把整個目錄改名，有程式正在用就整個保留、不會只剩一半；檔案等歸檔後才刪，不佔用 store 的鎖，沒刪完就重跑同一行；若 `<專案>/.worktree/` 已空則順手移除空目錄。其他未結案的階段也用過同一個 worktree 時保留它，由最後結案的階段移除。若任一 worktree 移除失敗，階段維持 `closed`（`tidied: false`，回 `WORKTREE_REMOVE_FAILED`、exit 1）不歸檔，重跑 `stage-close` 時會核對歸屬並僅重試尚未移除的 worktree。
2. 從 members 移出這個階段的 member。
3. 把 `stages/<s>/` 搬到 `archive/<s>/files/`。
4. 把階段紀錄寫成 `archive/<s>/stage.json`（含 `worktrees_removed`，帶 `--keep-worktree` 時記於 `worktrees_kept`）。
5. 從 state 刪掉這個階段。

整理完，`machine.json` 有 `metrics_file` 時，替合併的 PR 寫一行量測紀錄：耗時、風險、防偷改標記、跨模型檢查次數和找到的嚴重問題。用自己的 `--brief` 派出、報告有 `VERDICT` 的檢查也算次數，有檢查過的一律記成高風險。同一個 PR 只寫一次；也會補上合併滿 7 天的 PR 有沒有被退回，並照專案的登記簿更新每個 PR 合併後才發現幾個問題（`escaped_bugs`）。寫入失敗只提示，不影響結案，重跑同一行 `stage-close` 就會補寫。token 數填 `null`，由量測腳本補。

每一步都看現有檔案決定要不要做。中途中斷時，重跑同一行 `stage-close` 就會補完。重跑不再檢查前置條件。重跑帶的 `--owner-ack` 不會改掉已記的裁定，輸出會註明忽略了它。`board.jsonl` 不動，seq 和讀取游標照舊。

已決定收尾、還沒整理完的階段是 closed。`board` 的階段清單不列它；`board --all` 把它列在已歸檔區，標 `tidying`（JSON 為 `"tidied": false`）。從決定收尾起：

- `dispatch`、`set-role`、`reset-stage`、`next-round`、`proof-gate` 指定這個階段時 exit 1，回 `STAGE_CLOSED`，state 不變。
- `post` 拒絕歸屬這個階段的貼文。用 `--reply-to` 回覆它的舊 post、它已關閉的 member 發的 post，都算在內；用 `--stage` 指定別的開放階段也一樣被拒。
- watcher 不帶階段的 `post` 照常接受，因為 `active_stage` 已清掉。
- 同名的 `stage-new` 一律拒絕。歸檔完成後，`archive/<s>/` 仍佔用這個名稱。
- `board`、`read`、`close-worker` 只讀取或關閉，不受限。
- 已歸檔的階段再跑 `stage-close`，會回報已歸檔並 exit 0。
- 已歸檔或不存在的階段，`proof-gate` 回報找不到階段，exit 1，不寫 state。

`archive/<s>/files/` 已有檔案時，搬移失敗，階段停在 closed，不會遺失檔案。清掉那些檔案，再重跑 `stage-close`。階段還開著時，`archive/<s>/` 的雜物不影響任何指令。

`board` 的階段狀態由資料推導：`halted…`、`round_limit` 照原值；有 `active` 或 `ready` member 是 `running`；最後一次 `proof-gate --commit` 在目前 round 和 attempt 通過是 `closable`；其餘是 `idle`。

## 常見錯誤

- 輪詢 member 畫面或 Orca 的 `check` 來等完成。完成以 board 推送為準，卡住交給 `watch`。
- 只看 `working` 就以為沒卡住。把測試日誌放進 `--watch-log` 或階段的 `logs/`，`watch` 才能判斷靜默卡死。
- 卡在權限提示時代按，或用 `hc send --force`。改 brief 的邊界或問 Owner。
- 用 `stage-new --force` 或換階段名稱，繞過重做上限或輪次上限。
- 收尾沒有 `stage-close`，`board` 上的階段一直是 `closable`。
- `stage-close` 中斷後沒有重跑。階段停在 closed，`board --all` 標 `tidying`。重跑同一行即可補完。
- 修正輪的日誌沒加 `r<n>_` 前綴。`proof-gate` 找不到本輪日誌，回報 `logs_present` 失敗；在 brief 裡寫清楚日誌檔名。
- 跨模型檢查沒過，卻沒跑 `next-round` 就派修正。round 停在原地，上限也擋不住。
- CI 還沒跑完就想派跨模型檢查。`dispatch` 回 `PROBE_TOO_EARLY`；它是最後一步，預設只做一次。
- 為了讓測試通過而刪斷言或加跳過標記。gate 會擋，寫了理由也會升為高風險，多一次檢查。
- 跨模型檢查 `VERDICT: FAIL` 就直接當成立。先跑它附的測試；通過就用 `--probe-unreproduced` 放行。
- 沒有先在這個階段 `set-role` 就派工，`dispatch` 回 `ROLE_UNDEFINED`；缺 model／effort 回 `ROLE_UNPINNED`；覆寫已確認角色的 `ade`/`cli`/`model`/`effort` 回 `ROLE_OVERRIDE_FORBIDDEN`（請走 `set-role --confirm`）。派工預留進行中時 `next-round`/`reset-stage` 回 `DISPATCH_IN_FLIGHT`，途中階段異動則派工中止回 `DISPATCH_STALE`；派工失敗後已清掉的 `last_gate` 不還原，須重跑 `proof-gate`。
- Coordinator 換了 terminal 卻沒再跑 `init`。之後的指令都回 `ROUTER_CONFLICT`。
- brief 的 `ci` 區塊寫了 `none:`，專案其實有 CI。整套檢查會在本機重跑，member 的名額被等鎖占掉。
- 直接跑重的指令，沒有經過 `heavy`。同時跑幾套完整測試可能耗盡記憶體。
- brief 只用散文寫允許範圍，沒有 `scope` 區塊。`proof-gate --commit` 回 `scope` 失敗。
- 修正輪換了 commit 卻沿用舊的 `acceptance.json`。`served_commit` 對不上，`proof-gate --commit` 擋下，要重新部署再驗收。
