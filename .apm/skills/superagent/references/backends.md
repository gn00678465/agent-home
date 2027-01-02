# ADE 對照：hc、Orca、native

每個角色在 `state.json` 的 `stages.<stage>.roles.<role>.ade` 指定 member 跑在哪個 ADE。角色由 `set-role --stage` 建立，沒給的欄位沿用 `config.json` 的 `kinds.write` 或 `kinds.review` 預設。`dispatch` 只讀設定檔決定怎麼啟動，Coordinator 不用記。

| | `hc`（herdr-core） | `orca` | `native` |
|---|---|---|---|
| 啟動 | `hc run --bg --outlive-parent` | `orca-ide orchestration worker-start` | Coordinator 用自己 harness 的 subagent 工具 |
| `backend_ref` | hc 位址（如 `t110`） | dispatch id（`ctx_…`） | 無 |
| 推送通知給它 | `hc send <ref> <text>` | `orchestration send --to dispatch:<id>` | 無，subagent 結束時 harness 會通知 Coordinator |
| `watch` 巡檢 | `hc get` + `hc read` + 子行程 CPU | `worker-show` + `worker-read` | 只檢查完成標記 |
| 收尾 | `hc kill` → `hc rm` | `worker-stop`；member 已 settled 時再 `worker-release` | 無 |
| 可用 CLI | claude、codex、agy | claude、codex、agy（Orca 叫 `antigravity`） | harness 自己的模型 |

## Adaptor

每個 ADE 是 `scripts/sa/adaptors/` 下的一支 adaptor，實作 `base.py` 的 `Adaptor` 介面。`dispatch`、`watch`、`post`、`close-worker` 只呼叫這個介面，不判斷是哪個 ADE。

| 方法／屬性 | 用途 | hc | orca | native |
|---|---|---|---|---|
| `detect_router()` | Coordinator 是否跑在這個 ADE 上，回傳端點 | `HC_TERMINAL_ID` | `ORCA_TERMINAL_HANDLE`，沒有時用 `ORCA_AGENT_SESSION_ID` | 無 |
| `validate(model, effort)` | 這個 ADE 不接受的組合 | 無 | 有 effort 沒 model | 無 |
| `launch(LaunchRequest)` | 回傳要執行的指令，或給 Coordinator 的 subagent prompt | `hc run …` | `worker-start …` | `native_spawn` |
| `parse_ref(stdout, wid)` | 從啟動輸出取出 `backend_ref` | `address` | `result.dispatchId` | 無 |
| `parse_workdir(stdout)` | ADE 自己開 worktree 時，取出實際路徑 | 無 | `result.workspace` 的 `::` 後半 | 無 |
| `send(ref, text, defer_busy, dismiss_question_after)` | 推送通知；`defer_busy`（推給 Coordinator 時）遇到 working 就不送；`dismiss_question_after`（watch 補推時）先對開了這麼久的提問框按 Esc；回傳 `new_ref` 時，board 和 watch 會把 member 的 `backend_ref` 改成它 | `hc send --json`，看 `started` | `orchestration send` | 不支援 |
| `probe(worker)` | 給 `watch` 的狀態、畫面、子行程 | `hc get` + `hc read` + CPU | `worker-show` + `worker-read` | 不支援 |
| `stop(ref)` | 收尾 | `kill` + `rm` | `worker-stop`（+ `worker-release`） | 無 |
| `can_push`／`can_probe`／`needs_pinned_model`／`creates_worktree`／`passes_cli_args` | 能力旗標 | 是／是／是／否／是 | 是／是／是／是／否 | 否／否／否／否／否 |

新增 ADE：寫一支 `<名稱>_adaptor.py` 實作這個介面，在 `adaptors/__init__.py` 的 `ADAPTORS` 加一行；Coordinator 也可能跑在上面時，再加進 `ROUTER_ORDER`。`--ade` 的選項和 `set-role` 都會自動接受新名稱。畫面判斷用 `sa/screen.py` 的 `probe_result()`，回傳格式就會和其他 adaptor 一致。

## Coordinator 端點

`init` 依環境變數判斷 Coordinator 在哪裡，寫進 `members.json` 的 `router`。Coordinator 重開、換 terminal 或換 chat 後要再跑一次 `init` 更新端點，否則其他指令會回 `ROUTER_CONFLICT`。同一個 bot 的每個 chat 有各自的 session ID，所以各自處理不同專案時，通知不會混在一起。

| 環境 | 判斷依據 | 推送方式 | Coordinator 收到的樣子 |
|---|---|---|---|
| hc | `HC_TERMINAL_ID` | `hc send <id> <text>` | 通知原文直接出現在對話中，內含 `read` 指令 |
| Orca chat（bot 的 chat） | 沒有 `ORCA_TERMINAL_HANDLE`，只有 `ORCA_AGENT_SESSION_ID` | `orchestration send --to orca_session_id:<uuid> --type status` | 通知原文直接出現在對話中，不用跑 `check`（Orca 1.4.324 實測） |
| Orca chat（受監管的 member） | `ORCA_TERMINAL_HANDLE`（`structworker_<uuid>`） | `orchestration send --to structworker_<uuid>` | 通知原文直接出現在對話中，不用跑 `check`（已實測） |
| Orca terminal | `ORCA_TERMINAL_HANDLE`（`term_<uuid>`） | `orchestration send --to term_<uuid>` | 只會出現一行提示：`You have 1 orchestration message. Run orca orchestration check --terminal term_…`。要跑 `check` 才看得到通知原文，再照原文跑 `read` |
| 都沒有 | `CLAUDE_CODE_SESSION_ID`（只用來分辨是不是同一位；其他 CLI 沒有這個值，無法分辨） | 無推送 | Coordinator 要定期跑 `read --as router`；沒裝 hc 時還要自己排程 `watch` |

- `hc send` 會等該 terminal 裡使用者還沒送出的輸入，最多約 60 秒。等完會把通知接在那段草稿後面一起送出。
- 結束碼 0 不代表送到。superagent 用 `hc send --json` 的 `started` 判斷，`false` 算沒送到。
- Orca 的 `check` 不帶參數時，會把讀到的訊息標成已讀。只想看不標已讀，用 `check --peek`。
- 不要用 Orca 的 `terminal send` 對 agent 發訊息，那是給 shell 用的。
- 受監管的 Orca member 自己執行 `orchestration send` 時，Orca 把它記成任務備註（回應帶 `recordedOnTask`），結束碼 0，但不寄信也不喚醒 Coordinator（Orca 1.4.295 實測）。superagent 把這種回應算成沒送到，交給 `watch` 補推。
- 寄給 bot 的 chat 必須明確帶 `--type`，否則 Orca 拒收（Orca 1.4.324 實測），所以 superagent 一律帶 `--type status`。
- `orchestration send` 只接受 Orca terminal 或 Orca chat 裡的寄件者。不要把 Coordinator 的 handle 當 `--from` 或 `ORCA_TERMINAL_HANDLE` 交給 member，那會以 Coordinator 的信箱名義行事。

## hc

- 執行檔找 `hc`，找不到再找 `herdr-core`。
- terminal 名稱是 member 名稱加 6 碼，例如 `impl-01-ui-3fa9c1`。hc 的名稱全機共用，後綴讓不同專案的同名 member 不會相撞。
- member 一律加 `--outlive-parent`。沒有這個旗標，Coordinator 的 terminal 一關，member 跟著被殺。
- `config.json` 的 `herdr_space` 預設為 `"router"`：member 會帶 Coordinator terminal 的 `herdr.space` label，出現在 Coordinator 所在的 Herdr 視窗。不帶 `herdr.tab`，每個 member 開一個新分頁。要固定別的 space 就填該 space 的 ID；填 `null` 則不加 label。
- Coordinator 在 Orca、member 用 hc 時，Coordinator 沒有 `herdr.space` 可以跟隨，`"router"` 等同 `null`：member 照常執行，但不會出現在 Herdr 視窗，只能用 `hc ls`、`hc read` 看。要在視窗裡看到，把 `herdr_space` 填成固定的 space ID。
- claude member 以 `--add-dir` 取得 store 的寫入權。store 所在目錄沒被 claude 信任過時，member 會停在「Adding a new directory … one you trust?」提示，watch 會回報 `INTERACTIVE_BLOCK`。預設 store 在 agent-home 底下，只要 agent-home 已信任就不會出現；用 `SUPERAGENT_HOME` 改到別處時，先在那個目錄開一次 claude 並信任它。
- 讀畫面用 `hc read`，不要用 `hc attach`。
- 卡在權限或信任提示時，不要用 `hc send --force` 代按。

## Orca

- 執行檔順序：`ORCA_CLI_COMMAND` → `orca-dev`（有 `ORCA_DEV_REPO_ROOT` 時）→ Linux 上不在 Orca terminal 裡時用 `orca-ide` → `orca`。Linux 上單打 `orca` 通常是 GNOME 螢幕閱讀器。
- 跨模型檢查的 Claude 成員在 Orca 上，啟動時仍會載入專案的 `CLAUDE.md` 和它引入的檔案，因為 CLI 參數由 Orca 組。這些檔案超過模型上限時，檢查者的角色改用 hc，或換內容上限較大的模型。hc 派的檢查者用 `claudeMdExcludes` 略過它們。
- 派工指令：`worker-start --environment local --spec-file <prompt> --worktree path:<dir> --agent claude|codex|antigravity [--model <id> [--effort <level>]]`。Orca 規定要有 `--model` 才能給 `--effort`。
- 目標專案必須先登錄成 Orca 的 repo（`orca repo add --path <專案>`）。沒登錄時 `worker-start` 回 `selector_not_found`，`dispatch` 回 `BACKEND_ERROR`。
- `--create-worktree-branch <名稱>` 在 Orca 上改用 `--worktree new-top-level --repo path:<專案> --name <名稱>`，由 Orca 決定 worktree 位置，`--worktree` 參數不使用。`dispatch` 從回應的 `workspace` 記下實際路徑，`close-worker --remove-worktree` 移除的就是它。Orca 會依設定替分支加前綴，實測 `--name sa-wt-probe` 得到分支 `<git 使用者名稱>/sa-wt-probe`。不用 `new-child`，因為它會把 worktree 開在 Coordinator 自己的工作區（另一個 repo）底下。
- member 照 Orca 的前言回報 `worker_done` 後，dispatch 變成 settled。用既有 worktree（`path:`）的 member 約 2 分鐘後自動釋放；新 worktree 的 member 保持開啟（回應帶 `keptOpen`）。
- 對已 settled 的 member 推送，Orca 會把它重開成後續任務，回應是 `"delivery":"reopened"` 和新的 `dispatchId`。member 會醒來照通知執行 `read` 並回覆（已實測）。superagent 把 `backend_ref` 改成新 id，之後的 `watch` 和 `close-worker` 才會找到它。member 還沒 settled 時，推送直接送進原 dispatch。
- member 在 board 回報、卻沒送 `worker_done` 就結束回合時，Orca 會寄一則「Worker stopped without reporting」給 Coordinator。superagent 以 board 為準，不用處理。
- `watch` 讀 `worker-show`：`liveness=exited` 判為 finished；`stage=settled` 判為 `done`，因為 Orca 在 settled 後仍保留最後的 `activity`（常是 `working`）；其餘用 `activity`（`working`、`idle`）。`waitingOnHuman` 實測一律是 `unknown`，`--full` 也沒有 `observation.agentWait`；Orca 給 member 的前言禁止 AskUserQuestion，所以等待人類回答的狀態還沒實測過。
- `close-worker` 先跑 `worker-stop`。member 已 settled 時它回 `alreadySettled` 而不動作，member 會繼續開著，所以接著跑 `worker-release` 關掉它。
- Orca member 結束時，Orca 自己也會送 `worker_done` 給它的 coordinator。superagent 一律以 board 上的 `done` post 為準。
- Coordinator 不在 Orca 時（例如在 hc 上派 Orca member），Orca 仍會把它自己的 `worker_done` 寄給某個 Orca terminal。實測時寄到了同一個 workspace 裡另一個 agent 的 terminal。那個 agent 不用回覆，也不用處理。
- Orca 依模型能力檢查 effort：claude haiku 帶任何 `--effort` 都被拒（實測 low、medium、high）。這類模型的角色要設成 `effort=none`，代表模型沒有 effort 設定，算已指定，但不會帶進指令。直接用 claude CLI 時，haiku 接受 `--effort low`，但是否真的有作用無法從外部確認。
- 不要輪詢 `orchestration check` 來等 member，監控交給 `watch`。

## CLI 參數

`model` 和 `effort` 必須寫在角色設定裡。任一欄空著，`dispatch` 回 `ROLE_UNPINNED`；確定要吃 CLI 當天的預設值才加 `--allow-cli-default`。

| CLI | model | effort | 其他 |
|---|---|---|---|
| `claude` | `--model <id>` | `--effort <level>` | `--permission-mode auto`、`--add-dir <store>`；在 hc 上另加 `--settings <worker>.settings.json` 掛 stop hook |
| `codex` | `-m <id>` | `-c model_reasoning_effort="<level>"` | `--no-daemon -s workspace-write -c sandbox_workspace_write.network_access=true -a never`、`--add-dir <store>` |
| `agy` | `--model <id>` | `--effort <level>` | `-i`、`--add-dir <store>` |

member 的 prompt 只有一句「讀 `<stage>/<worker>.prompt.md` 並照做」。prompt 檔列出 brief、報告路徑和 `post`、`read` 的完整指令。`--add-dir` 讓 member 能寫入 `.superagent/<repo>/` 下的報告。
