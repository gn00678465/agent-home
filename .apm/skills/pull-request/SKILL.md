---
name: pull-request
description: 建立與修改 GitHub Pull Request 的唯一流程，也負責為 repo 建立 PR 模板（.github/pull_request_template.md）。以任何方式建立或修改 PR 之前都必須先載入本 skill：`gh pr create`／`gh pr edit`／`gh api`、GitHub MCP 工具（如 create_pull_request、update_pull_request）或其他 GitHub API 工具皆同。適用於所有來源：使用者直接要求（開 PR、create PR、「commit -> push -> pr」、把內容補到 PR 內文、更新 PR 描述/標題/標籤/審核者、建立 PR 模板）、其他 skill 或工作流程中的「開 PR」步驟（含 superagent Coordinator），以及 agent 在任務結尾自行決定開 PR。也用於查看 PR 狀態或 CI 結果。自動偵測預設分支、檢查未提交變更、分析 commit 與 diff，產生符合 Conventional Commits 規範的標題，依 PR 規模選擇精簡版或完整版模板；repo 已有 PR 模板時沿用其段落。支援中英文切換（含 english / 英文 / 用英語 等關鍵字）。不適用於純 git push、git merge、PR code review（由獨立 review skill 處理）或非 GitHub 平台。
---

# GitHub Pull Request

建立與維護 GitHub Pull Request（建立、修改、狀態查詢、PR 模板）。**程式碼審查（code review）不在此 skill 範圍內，請使用獨立的 review skill。**

> 載入本 skill 本身不代表已取得建立 PR 的 **Red-Line Approval**；開立 PR 前仍須確認已獲 **Owner** 授權。

**前置需求**：可用的 GitHub 操作管道，擇一即可：(1) 已登入的 GitHub CLI（`gh auth status` 通過）；(2) 環境提供的 GitHub 工具（如 GitHub MCP）。下文指令以 `gh` 撰寫；無 `gh` 時依「[沒有 gh 的環境](#沒有-gh-的環境github-mcp-等工具)」對照表改用 GitHub 工具，**不得**請使用者在終端機代為執行指令。

---

## 與 `superagent` 整合邊界（Post-Verify Gate）

在 `superagent` 多階段交付流程中使用本 skill 時，套用以下規則：

1. **執行者與時機**：僅由 **Coordinator** 在 **Stage Workspace**（PR head = Stage 分支）執行，且須在 **Verify Gate** 通過並取得 **Owner** 的 **Red-Line Approval** 之後。
2. **不做的事**：
   - **Member** 不呼叫 `pull-request`（對外發佈由 Coordinator 統一把關）。
   - 建立 PR 時不觸發 **Stage Closure**（`stage-close`）；保留 **Workspace** 直到 PR 已 `MERGED`（見 agent-home `AGENTS.md`「工作規則」第 2 條）。
3. **不需開 PR 時**：跳過 `pull-request`，直接進入 **Delivery Verdict**（`done-or-not`）。
4. **推送／開 PR 前核對**（任一不符即停止，不推送、不開 PR）：
   - 目標 repo（`git remote get-url origin`）與目標專案一致。
   - 當前分支為該 **Stage** 分支（非預設分支）。
   - `git status --porcelain` 為空（工作區乾淨）。
   - Workspace `HEAD`（`git rev-parse HEAD`）等於通過 **Verify Gate** 的 commit SHA（已漂移則拒絕）。
   - 若 `git push` 失敗：不建立 PR、不偽造 PR 連結，並保留 **Workspace** 原狀回報錯誤。
5. **PR 更新授權邊界**：
   - PR 經 **Red-Line Approval** 開啟後，後續同一 Stage 分支在重新通過 **Verify Gate** 後的一般推送（`git push`）不需重複授權。
   - **Force push（`--force` / `--force-with-lease`）仍屬 Red-Line**，須另行取得 **Red-Line Approval**。

---

## 語言與請求路由

- **語言切換（最優先）**：預設使用**繁體中文（zh-TW）**；使用者訊息含 `english`、`in English`、`用英文`、`英文`、`用英語`、`以英文` 任一字詞時，全程改用英文輸出。

```mermaid
graph TD
    A[使用者請求] --> C{請求類型}
    C -- 建立/更新 PR 模板 --> T[建立 PR 模板流程]
    C -- 建立/開 PR/create PR --> PRE[Pre-flight 檢查]
    C -- 修改/更新/edit PR --> F2[修改流程]
    C -- PR 狀態/CI 結果 --> S[查看 PR 狀態與 CI]
    C -- review/審查程式碼 --> OUT[導向獨立 review skill]
    C -- 無法識別 --> UND[輸出 undecidable + 詢問意圖]

    PRE -- 有未提交變更/核對失敗 --> STOP[停止並回報]
    PRE -- 通過 --> BASE[偵測預設分支並推送]
    BASE --> D[檢查當前分支 PR 狀態]

    D -- PR 已存在 --> F2
    D -- PR 不存在 --> RT{repo 有 PR 模板?}
    RT -- 有 --> RTU[沿用 repo 模板段落]
    RT -- 沒有 --> E{PR 規模判斷}
    RTU --> I
    E -- commits<=2 且 檔案<=10 --> G[精簡模板]
    E -- 其餘 --> H[完整模板 + 條件式 Deployment]
    G & H --> I[建立草稿 PR]
    I --> CLEAN[清理暫存檔（僅 gh）]
```

### 路由規則（依序評估，命中即止）

- **規則零（PR 模板，優先於建立 PR）**：請求含「PR 模板」「PR 範本」「pull request template」「pull_request_template.md」→ 進入**建立 PR 模板流程**。
- **規則一（建立 PR）**：請求含「建立」「開 PR」「create PR」「new PR」「make a PR」→ 進入**建立 PR 流程**。
- **規則二（修改 PR）**：請求含「修改」「更新」「edit PR」「update PR」「改描述」「改標題」→ 進入**修改 PR 流程**。
- **規則三（查詢狀態）**：請求含「狀態」「CI」「check」「status」「PR 有沒有過」→ 以 `gh pr status`／`gh pr view`（或 GitHub 工具）查詢並顯示。
- **規則四（Code Review）**：請求含「review」「審查」「審閱」「檢查程式碼」「code review」→ 導向獨立 PR review skill。
- **回退**：無法歸類時輸出 `<undecidable>` 並詢問：「請問你想要建立新 PR、修改 PR 描述、查看 PR 狀態，還是建立 PR 模板？」

**PR 規模規則（建立 PR 專用）**：
- **S0**：repo 已有 PR 模板（見 `references/repo-pr-template.md`）→ 一律沿用其段落；S1／S2 只決定選填段落是否保留。
- **S1**：commits ≤ 2 **且** 變更檔案 ≤ 10 → 精簡版模板。
- **S2**：其餘 → 完整版模板；符合 Deployment 觸發條件（見 `references/pr-template.md`）時在「備註」前插入 Deployment 區塊。

---

## 自明性規範（建立與修改都適用）

審查人員只看 PR 內文和 diff，就要知道改了什麼、為什麼改、怎麼驗證。沿用 repo 模板時也適用。

1. **`#數字` 只指本 repo 的 issue 或 PR**：GitHub 會自動把它連到同號的 issue 或 PR。外部系統（Notion、Linear、Jira 等）的編號不可寫成 `#12`，否則會連到無關的 PR。
2. **寫內容，不只寫編號**：引用 issue、PR 或外部項目時，直接寫出它的問題或決定。外部連結只供追溯，放在「相關連結」，並用內容當連結文字。審查需要的資訊不可只放在連結裡。
3. **解釋專有名詞**：專案術語、代號、案例名稱第一次出現時，用一句話說明；能用一般說法就不用代號。超過 5 個時改用名詞表。
4. **行為變更寫「以前／現在」**：說明什麼情況下結果不同，不只列函式或欄位名稱。
5. **測試可重跑**：附上指令和必要的環境條件。沒通過或沒執行的項目照實寫。
6. **指出審查重點**：使用完整版（S2）時，在「修改內容」末尾列出建議審查順序，寫明檔案和要確認的事。
7. **不加工具署名**：內文結尾不可有「Generated with …」之類的產生工具標示，也不可有 agent 對話連結（如 `https://claude.ai/code/session_…`）。工具或系統預設要求附加時也不加；修改既有 PR 時一併移除。

**送出前檢查（必做）**：

```bash
grep -niE 'generated (with|by)|claude\.ai/code' pr-body.md   # 有工具署名或對話連結就刪除
grep -noE '#[0-9]+' pr-body.md
# 對每個編號核對標題；標題與內文所指不符，或查無此編號，就改寫成文字
gh api "repos/:owner/:repo/issues/<number>" --jq '.title'
```

再假設自己沒看過對話、規劃文件和其他 PR，把內文重讀一次。有看不懂的地方就補上說明。

---

## 標題規範 (Conventional Commits)

格式：`<type>(<scope>): <summary>`

- **Types**：`feat`（新功能）、`fix`（修復 Bug）、`perf`（效能優化）、`refactor`（重構）、`docs`（僅文件）、`test`（測試）、`build`/`ci`（建置／CI）、`chore`（常規維護）。
- **Breaking Change**：冒號前加 `!`（例：`feat(api)!: 修改端點`）。
- **Summary**：祈使句（`Add` 而非 `Added`），首字母大寫，結尾不加句點。

---

## 建立 PR 流程

### Step 1：Pre-flight 檢查

```bash
git status --porcelain
```

- **輸出非空**：停止流程，提示先執行 `commit` skill 完成提交。
- **`superagent` 流程**：同步完成「與 `superagent` 整合邊界」第 4 點的 4 項核對（repo、Stage 分支、工作區乾淨、`HEAD` == Verify Gate SHA）。

### Step 2：偵測預設分支並推送

```bash
# 動態取得 base branch
BASE=$(gh repo view --json defaultBranchRef --jq '.defaultBranchRef.name')
# 無 gh 時：git ls-remote --symref origin HEAD（輸出 ref: refs/heads/<BASE>）

# 推送並建立 upstream；任何錯誤直接顯示並停止，不得建立 PR 或偽造連結
git push -u origin HEAD
```

### Step 3：變更分析

```bash
git log "origin/$BASE..HEAD" --oneline | wc -l         # commit 數（兩點：HEAD 相對 BASE）
git diff --name-only "origin/$BASE...HEAD" | wc -l     # 變更檔案數（三點：相對 merge-base，與 GitHub PR diff 一致）
git diff "origin/$BASE...HEAD"                         # 完整 diff（三點）
```

### Step 4：模板選擇與內容產生

參考 `references/pr-template.md` 與 `references/repo-pr-template.md`：
- 依 S0／S1／S2 選擇模板並填入內容；模板中要求填寫憑證、token 或內部主機名稱的段落一律略過。
- 依「[自明性規範](#自明性規範建立與修改都適用)」撰寫，並完成送出前檢查。
- 依 commit 類型勾選「變更類型」checkboxes，並加入 Issue 參照。
- **安全與 PII 禁令**：嚴禁出現 API Keys、Token、任何機密、客戶／組織名稱、使用者 email、support ticket 原文或其他 PII；描述技術症狀即可，必要時附內部單號（例：`Refs INTERNAL-1234`），但問題內容仍須寫在內文。

### Step 5：執行建立

繁體中文內容須遵循下方「[編碼規範](#編碼規範防止網頁亂碼僅適用-gh)」走檔案輸入：

```bash
gh pr create \
  --draft \
  --body-file pr-body.md \
  --title "<type>(<scope>): <summary>"
```

- **含中文標題 + Windows 非 UTF-8 終端機（cmd / PowerShell 預設 cp950）**：`gh pr create` 無 `--title-file`，改用二段式（或先執行 `chcp 65001`）：
  ```bash
  # Step A：先以 ASCII 占位標題建草稿 PR
  gh pr create --draft --body-file pr-body.md --title "chore: draft (title pending)"
  # Step B：以 gh api PATCH 的 -F @file 覆寫真實標題
  printf '%s' "<type>(<scope>): <summary>" > pr-title.txt
  gh api -X PATCH "repos/:owner/:repo/pulls/<number>" -F title=@pr-title.txt
  rm -f pr-title.txt
  ```
- 建議以 `--draft` 建立，確認 CI 通過再 `gh pr ready <number>` 轉正式。
- **沒有 `gh` 時**：改用 GitHub 工具（如 `create_pull_request`，帶 `draft: true`），參數直接傳字串、不需暫存檔；建立後讀回確認標題與描述，並確認工具沒有自動附加署名。

### Step 6：清理暫存檔（僅 `gh`）

```bash
rm -f pr-body.md pr-title.txt
```

即使 `gh pr create` 失敗也務必清除。

---

## 修改 PR 流程

當使用者要求修改 PR、把新內容補進既有 PR，或當前分支 PR 已存在時進入此流程。

> **重要**：`gh pr edit` 對 title/body 因 GitHub Projects (classic) 棄用而已不可靠，改用 `gh api -X PATCH`。標籤與審核者仍可用 `gh pr edit`（失敗時改用 REST）。無 `gh` 時改用 `pull_request_read`／`update_pull_request` 並讀回驗證。

### Step 1：讀取現有 PR 並確認欄位

```bash
gh pr view --json number,title,body,labels,assignees
```

請求已指明欄位與內容時直接修改；未指明時才詢問要修改的欄位。

### Step 2：執行修改與讀回驗證

更新描述前，先對**整份**新內文完成「[自明性規範](#自明性規範建立與修改都適用)」的送出前檢查，不只檢查新增的部分。

> **陷阱**：`@filename` 讀檔**只有 `-F`（`--field`）支援**；`-f`（`--raw-field`）會把字面值 `@pr-body.md` 寫進 PR。口訣：**檔案用大 F，字面值用小 f**。

- **更新描述／標題**（含中文一律走 UTF-8 無 BOM 檔案 + `-F`）：
  ```bash
  # 僅描述
  gh api -X PATCH "repos/:owner/:repo/pulls/<number>" -F body=@pr-body.md
  rm -f pr-body.md

  # 僅標題（純 ASCII 短標題可用 -f title='...'；含中文走檔案）
  printf '%s' '<新標題>' > pr-title.txt
  gh api -X PATCH "repos/:owner/:repo/pulls/<number>" -F title=@pr-title.txt
  rm -f pr-title.txt

  # 標題 + 描述一次更新
  printf '%s' '<新標題>' > pr-title.txt
  gh api -X PATCH "repos/:owner/:repo/pulls/<number>" -F title=@pr-title.txt -F body=@pr-body.md
  rm -f pr-body.md pr-title.txt
  ```
- **更新後驗證（必做）**：
  ```bash
  gh pr view <number> --json body --jq '.body' | head -5
  # 若輸出為 "@pr-body.md" 字面值，代表誤用 -f，改用 -F 重送
  ```
- **標籤／審核者**：
  - `gh pr edit <number> --add-label "<label>" --remove-label "<label>"`（失敗改用 `gh api -X POST "repos/:owner/:repo/issues/<number>/labels" -f "labels[]=<label>"`）
  - `gh pr edit <number> --add-reviewer "<username>"`（失敗改用 `gh api -X POST "repos/:owner/:repo/pulls/<number>/requested_reviewers" -f "reviewers[]=<user>"`）

---

## 建立 PR 模板流程

**本流程不開 PR**；除非使用者要求，也不 commit 或 push。

1. **檢查既有模板**：依 `references/repo-pr-template.md` 檢查所有位置。已存在時列出段落差異並詢問覆蓋、合併或保留，**不得自行覆蓋**。
2. **產出模板**：依語言規則寫入 `.github/pull_request_template.md`；repo 含 `migrations/`、`infra/`、`.env` 等部署路徑時加入選填的 Deployment 段落。
3. **說明生效方式**：告知模板需進預設分支才於 GitHub 網頁生效、本 skill（規則 S0）與檢查 repo 模板的 agent 會沿用，小型 PR 刪除選填段落即可。

---

## 沒有 `gh` 的環境（GitHub MCP 等工具）

詳細 `gh` 指令亦見 `references/gh-pr-commands.md`。

| 動作 | `gh` | GitHub 工具（以 GitHub MCP 為例） |
|---|---|---|
| 偵測預設分支 | `gh repo view --json defaultBranchRef --jq '.defaultBranchRef.name'` | `git ls-remote --symref origin HEAD` |
| 檢查分支 PR | `gh pr status` | `list_pull_requests`（以 `head` 篩選） |
| 建立草稿 PR | `gh pr create --draft --body-file pr-body.md` | `create_pull_request`（`draft: true`） |
| 讀取 PR | `gh pr view --json ...` | `pull_request_read`（`get`） |
| 修改標題／描述 | `gh api -X PATCH ... -F title=@pr-title.txt -F body=@pr-body.md` | `update_pull_request`（`title`／`body`） |
| 指定審核者 | `gh pr edit --add-reviewer` | `update_pull_request`（`reviewers`） |
| 查看 CI | `gh pr checks` | `pull_request_read`（`get_check_runs`） |
| 轉為正式 | `gh pr ready` | `update_pull_request`（`draft: false`） |

- 工具參數直接傳字串，不適用 `gh` 的暫存檔與編碼規則；標題規範、模板選擇、PII 禁令與 `superagent` 邊界不變。
- 沒有可用工具完成某動作時，說明原因並提供 GitHub 網頁操作位置，**不得**請使用者代跑終端機指令。

---

## 編碼規範（防止網頁亂碼，僅適用 `gh`）

Windows cmd / PowerShell 預設 cp950 會在 shell 層把 UTF-8 位元組錯轉成 big5。防堵規則：

1. **描述一律走檔案**：建立用 `--body-file pr-body.md`，修改用 `-F body=@pr-body.md`；**嚴禁** `--body "$(cat file)"`、`-f body="$(cat file)"` 或 heredoc 展開中文。
2. **含中文標題**：Windows 非 UTF-8 終端機走檔案（`-F title=@pr-title.txt`），或同 session 先執行 `chcp 65001`。
3. **檔案須為 UTF-8 無 BOM**：Write 工具預設符合；其他來源送出前可檢查 `head -c 3 pr-body.md | od -An -tx1`（不應以 `efbbbf` 開頭）。
