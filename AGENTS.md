# agent-home

個人的 agent 工作入口。這裡存放共用 skills（`.apm/skills/`）、共用 agents（`.apm/agents/`）和共用文件，並指向其他 repo。

第一次使用先執行 `apm-go install`，把 `.apm/` 扇出到 `.claude/`、`.agents/` 和 `.codex/`。這些扇出目錄不進版控。

## Other Repos

repo 清單、本機路徑與 remote 都在 `repos.local.md`（不進版控，範本是 `repos.local.example.md`）。各機器的系統與路徑不同，所以本檔不列 repo。

每條格式：`- <name> (<一句話職責>) [關鍵字: ...] [remote: <url>] [docs: <資料夾>] [reference: <名稱>]: <本機路徑>`，標籤至少一個，沒有的省略；`reference` 有多個時重複寫。用職責和關鍵字判斷任務屬於哪個 repo。

放在 repo 外的文件與參考資料：

- 規劃或修改 repo 前，先列出該條目的 `docs` 資料夾：有索引檔（檔名含「索引」或 `index.md`）就先讀它，再挑相關檔案；沒有就依檔名和版本挑。不要讀完整個資料夾，略過標示 `archived` 的內容。
- `reference` 是別人的 repo，只在需要參考別人的作法時讀，一律不修改。`docs` 要我明確要求才修改。
- 參考的 repo 自成一行：`- <name> (<說明>) [reference]: <本機路徑>`，其他條目用 `[reference: <name>]` 指向它。這種條目不是工作目標，不適用下方判定規則。
- 路徑不存在時告訴我，不要掃描硬碟。

新增 repo 的步驟見 README.md「新增 repo」。先讀它再動手。
條目超過 20 個時，改成每個領域一個檔案（如 `repos.local/billing.md`），`repos.local.md` 只用 `@` 引入這些檔案。

@repos.local.md

## Repo 判定規則

1. 修改程式碼或執行寫入指令前，先列出目標 repo 的完整路徑。
2. 需求可能對應兩個以上 repo 時，停下來問我，不要猜。
3. `repos.local.md` 沒有目標 repo 的條目時，問我路徑或 clone 位置，再寫回 `repos.local.md`。不要掃描硬碟。
4. 進入路徑前，執行 `git -C <path> remote get-url origin`，與該條目 `remote` 的主機與 `owner/name` 比對，忽略 https 與 ssh 的差異。不符就停下來問我。
5. 進入 repo 後，若它有 `AGENTS.md`，先讀；若指令檔或記憶與 repo 實際程式碼或測試衝突，以程式碼為準並回報差異。
6. Git 指令一律用 `git -C <path>`，不依賴 `cd`。
7. 修改前，執行 `git -C <path> status`。不在預期分支或工作區不乾淨時，先回報。
8. 讀 repo 內容前，執行 `git -C <path> fetch`。落後遠端時告訴我，由我決定是否 pull。PR 合併後快轉 main 不用問，見「工作規則」第 2 條。
9. 除非我明確要求更新 agent-home 本身，不在 agent-home 目錄執行 `git commit`。

## 工作規則

1. 專案修改一律在該 repo 的主目錄（`repos.local.md` 列的路徑）開分支進行。只有多個分支要同時修改時才用 worktree。
2. PR 合併（狀態是 `MERGED`）後直接清理，不用問我。依序：
   1. superagent 的 stage 執行 `stage-close`；其他 linked worktree 用 `git -C <主目錄> worktree remove <路徑>` 移除。
   2. 主目錄切回 main 並快轉：`git -C <path> switch main`，再 `git -C <path> pull --ff-only`。
   3. 刪除本機已合併的分支：`git -C <path> branch -d <branch>`。squash 或 rebase 合併讓 `-d` 拒絕時，確認 PR 狀態是 `MERGED` 再用 `-D`。
   4. 刪除測試留下的暫存目錄和 member scratchpad，關掉用完的終端機。
3. commit 一律實際呼叫 `commit` skill，開 PR 一律實際呼叫 `pull-request` skill。回報時說明有呼叫哪個 skill。
4. UI 修改要用 ego-lite（`ego-browser` skill）或 agent-desktop 實際跑過畫面和流程，再回報完成。
