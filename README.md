# agent-home

個人的 agent 工作入口。從這個 repo 啟動 agent，它會讀 `AGENTS.md`，找到其他 repo 並使用共用 skills 與 agents。

## 內容

| 路徑 | 說明 |
|---|---|
| `AGENTS.md` | agent 的入口，引入 `repos.local.md` 並定義 repo 判定規則 |
| `GLOSSARY.md` | 共用術語對照表 |
| `.apm/skills/` | 共用 skills 的唯一來源 |
| `.apm/agents/` | 共用 agents，檔名為 `<name>.agent.md` |
| `dashboard/` | superagent 監看網頁：`server.py`、前端原始碼 `web/`、編譯結果 `dist/`、畫面規範 `DESIGN.md` |
| `evals/` | subtractive 系列 skill 與 agent 的評測案例 |
| `repos.local.example.md` | 本機路徑範本 |
| `repos.local.md` | 這台機器的 repo 路徑，不進版控 |
| `apm.yml`、`apm.lock.yaml` | apm-go 設定與鎖定檔 |

`.claude/`、`.agents/`、`.codex/` 是 `apm-go install` 產生的結果，不進版控。

### Skills

- [`be-delusional`](.apm/skills/be-delusional/SKILL.md)：將保守工程任務改寫為 10x–100x 且可客觀驗證的 **Objective**（Hard Invariants + Proof Bar）與 **Rewritten Prompt**
- [`done-or-not`](.apm/skills/done-or-not/SKILL.md)：完工與進度回報，產出白話判決與實證卷宗
- [`issue-template`](.apm/skills/issue-template/SKILL.md)：GitHub Issue Forms 模板
- [`obsidian-ui-canvas`](.apm/skills/obsidian-ui-canvas/SKILL.md)：改版前先在 Obsidian Canvas 並排比較 UI 原型，定案後才改程式
- [`pull-request`](.apm/skills/pull-request/SKILL.md)：建立與修改 GitHub PR
- [`review-forge`](.apm/skills/review-forge/SKILL.md)：多模型程式碼審查工作流
- [`subtractive-engineering`](.apm/skills/subtractive-engineering/SKILL.md)：減法工程
- [`superagent`](.apm/skills/superagent/SKILL.md)：跨 Claude Code、Codex、Antigravity 的交付編排
- [`superagent-pstack`](.apm/skills/superagent-pstack/SKILL.md)：superagent 編排搭配 member 端 pstack，多工 Swarm、時間盒自治與斷點續跑
- [`ui-design`](.apm/skills/ui-design/SKILL.md)：UI 設計入口（意圖優先、雙軌分流與詞庫路由）
- [`ui-design-vocabulary`](.apm/skills/ui-design-vocabulary/SKILL.md)：105 條繁體中文 UI 微觀設計規格與雙軸路由表
- [`verification-setup`](.apm/skills/verification-setup/SKILL.md)：替專案寫 `VERIFY.yaml`，把檢查接上 CI，並登記漏掉的問題

### Agents

- [`subtractive-brake`](.apm/agents/subtractive-brake.agent.md)

## 新機器設定

1. 安裝 [apm-go](https://github.com/gn00678465/apm-go)。
2. Clone 並安裝：

   ```bash
   git clone https://github.com/gn00678465/agent-home.git
   cd agent-home
   apm-go install
   ```

3. 建立本機路徑檔：

   ```bash
   cp repos.local.example.md repos.local.md
   ```

   把每行改成這台機器上的路徑。沒有的 repo 不用列，agent 會問你路徑或 clone 位置，再寫回這個檔案。
4. 在 `agent-home` 目錄啟動 agent。

## 監看網頁

看 `superagent` 的成員誰在工作、誰在等人處理。唯讀，涵蓋這台機器上所有專案：

```bash
python3 dashboard/server.py
```

開啟 <http://127.0.0.1:7420>。port 被佔用時加 `--port <編號>`。成員的即時狀態來自 `hc`。

修改前端時，在 `dashboard/web` 執行：

```bash
pnpm install
pnpm check && pnpm test && pnpm build
```

`dist/` 進版控，要和原始碼一起 commit。開發時用 `pnpm dev`，資料取自 7420 的伺服器。伺服器的測試是 `python3 -m unittest dashboard/test_server.py`。

## 新增 repo

`AGENTS.md` 不列 repo，只用 `@repos.local.md` 引入。

1. 在每台機器的 `repos.local.md` 加一行，路徑寫該機器的實際位置：

   ```text
   - <name> (<一句話職責>) [關鍵字: ...] [remote: <url>] [docs: <資料夾>] [reference: <名稱>]: <本機路徑>
   ```

   標籤至少一個，沒有的省略。`docs` 是放在 repo 外的文件資料夾，寫絕對路徑。`reference` 是要參考的別人的 repo：repo 本身自成一行，其他條目用名稱指向它，有多個時重複寫標籤：

   ```text
   - hono (Web 框架) [reference]: /srv/reference/hono
   - zod (型別驗證) [reference]: /srv/reference/zod
   - my-api (後端服務) [reference: hono] [reference: zod]: /srv/my-api
   ```

   只有一個條目用到時，也可以直接寫絕對路徑 `[reference: <路徑>]`。

   格式不符、標籤不認得、`docs` 或 `[reference]` 條目的路徑不存在，或 `reference` 找不到同名條目也不是存在的路徑時，`superagent overview` 會列出警告。
2. 想讓其他機器共用這個 repo，在 `repos.local.example.md` 加同一行，路徑改成 `~/Desktop/projects/<name>`，再 commit 並推送。

條目超過約 20 個時，改成每個領域一個檔案（例如 `repos.local/billing.md`），`repos.local.md` 只用 `@` 引入這些檔案。`repos.local/` 含本機路徑，不進版控。

## 新增或修改 skill、agent

1. 改 `.apm/skills/<name>/` 或 `.apm/agents/<name>.agent.md`。不要改扇出目錄。
2. 執行 `apm-go install`，更新 `.claude/`、`.agents/`、`.codex/`。
3. commit `.apm/` 與 `apm.lock.yaml`。

外部 skills 不放在這裡，由 [coding-agent-toolkit](https://github.com/gn00678465/coding-agent-toolkit) 轉發。
