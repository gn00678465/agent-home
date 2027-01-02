# 巡檢協議（watch 與 stop hook）

member 完成時會在 board 發 `done` post，並推送通知給 Coordinator。漏發 post 有兩道防線：

1. **stop hook**（第一道，即時）：member 結束回合時，CLI 呼叫 `hook-stop --as <worker>`。member 還欠 board 一則 post，或有寄給它的未讀時，就擋下這次結束，並給出要執行的 `post` 或 `read` 指令。
2. **watch**（後備，有延遲）：處理 hook 管不到的情況，包括 member 停了卻沒發 post、卡在提示畫面、看起來在跑其實已經不動。

## stop hook

| 條件 | 結果 |
|---|---|
| member 不是 `active`（已發 done、已關閉） | 放行 |
| 有寄給它、還沒讀的 post | 擋下，要它先跑 `read` |
| 最後一則交辦或待確認訊息（`brief`、`answer`、`ruling`）之後還沒發過 post | 擋下，要它發 `done` 或 `ask` |
| 發過 `ask` 在等 Coordinator | 放行，這是合法的等待 |
| 同一個 board 狀態已經擋過一次 | 放行，交給 watch，避免無限擋 |

hook 出錯時一律放行，不會把 member 卡住。

| ADE + CLI | stop hook |
|---|---|
| hc + claude | 有。`dispatch` 寫出 `stages/<stage>/<worker>.settings.json`，以 `claude --settings` 帶入，不改任何使用者或專案設定。已實測 |
| hc + codex | 沒有。codex 的 hook 寫在 `hooks.json`，需要先在 `config.toml` 信任，superagent 不代為信任 |
| hc + agy | 沒有。agy 沒有可從外部設定的 hook |
| orca | 沒有。CLI 參數由 Orca 組，superagent 帶不進去 |
| native | 沒有。subagent 結束時由 harness 通知 Coordinator |

沒有 stop hook 的組合只靠 watch。


## 誰來跑 watch

| 環境 | 跑法 |
|---|---|
| Coordinator 在 Orca | `dispatch` 開一個 Orca terminal（標題 `sa-watch-<repo>`）跑 `watch --auto-nudge --loop`，handle 記在 `members.json` 的 `watcher`。Orca 只收來自 Orca terminal 的信（hc 裡寄會回 `no_active_sender_terminal`），所以 hc member 送不到的通知由它在下一輪補推。迴圈結束時 terminal 一起關閉 |
| Coordinator 不在 Orca，且有裝 hc | `dispatch` 自動啟動 hc 背景 terminal `sa-watch-<repo>`，執行 `watch --auto-nudge --loop`：重度巡檢每 `poll_interval_sec`（預設 180 秒，平行探測上限 `max_probe_workers=8`），快速輪詢每 `fast_poll_sec`（預設 2 秒）補推未送達通知（同批冷卻 `retry_cooldown_sec=10` 秒、完成標記靜置 `marker_grace_sec=30` 秒才代發，且不累加 `dormant_idle_ticks`）。警報以 board post 經 Coordinator 端點推送，不需要 LLM 排程 |
| 其他情況且沒裝 hc | Coordinator 用自己 harness 的排程工具，每 3 分鐘跑一次 `watch --auto-nudge` |

迴圈在 `should_sleep: true` 時自行結束。條件如下，在本輪所有推送之後的同一次加鎖讀取中確認：

- 沒有 `active` member；
- 沒有 `ready` member（已 `done` 但還沒 `close-worker`，仍可能再發 post）；
- Coordinator 有推送通道時，沒有尚未通知到它的未讀 post（見[推送被拒時的通知對帳](#推送被拒時的通知對帳)）。

另外，「沒有 `active` 也沒有 `ready` member」要連續 `dormant_idle_ticks`（預設 5）次巡檢。下一次 `dispatch` 會再啟動 watch。

寄給 Coordinator 的 post 只來自 `active`／`ready` member 和 watch 自己。post 在推送成功前一直留在對帳集合，所以最後那次讀取一定會看到發送者還在，或看到那則 post。已 `close-worker` 的 member 再發 post 不在此保證內。

已知限制：watch 已決定休眠、行程還沒結束時，`dispatch` 呼叫 `ensure_watcher` 會看到 watch 仍在執行而不啟動新的。新派的 member 要等下一次 `dispatch` 才有人巡檢。這是既有行為。

## 每個 active member 收集的證據

1. **完成標記**：報告檔最後 20 行（略過空行）有沒有 `expected_marker`。member 寫了標記卻沒發 post，`watch` 會代它發一則 `done`（帶 `"by": "watch"`），讓 Coordinator 只需要看 board。後端回報 `working` 或 `blocked` 時先不代發：member 可能只是先寫好報告草稿，檢查還在跑。Orca 查詢較慢，只在完整巡檢時判斷。
2. **後端狀態**：hc 用 `hc get`（`state`、`status.state`、`exit_code`）；Orca 用 `worker-show`。
3. **畫面指紋**：`hc read` 或 `worker-read` 的輸出，濾掉計時、token 進度列等會一直變動的行，再算 sha256。
4. **日誌**：`--watch-log` 指定的檔案，加上階段 `logs/` 下最新的 3 個 `.log`，取 `(mtime, size)`。
5. **子行程 CPU**：以 member 根 PID 展開整棵子行程樹，加總 CPU 秒數。只有 hc 做得到。

native member 只檢查第 1 項。

## 判定

| 事件 | 條件 | Tier | watch 的動作 | Coordinator 怎麼處理 |
|---|---|---|---|---|
| `MARKER_WITHOUT_POST` | 報告有標記，member 已停下但沒發 post | 0 | 代發 `done` post | 照一般 `done` 處理 |
| `WORKER_EXITED_NO_POST` | 後端 `finished`，沒有 post | 2 | 寫鑑識包、發 alert | 看畫面尾端和 exit code，補收尾或重派 |
| `INTERACTIVE_BLOCK` | 後端回報 `blocked` 或 `error`，或畫面出現權限、信任、登入、額度、內容已滿的提示，持續 ≥ `prompt_stall_sec`（120 秒） | 2 | 寫鑑識包、發 alert。**不代按** | 權限問題就改 brief 重派或問使用者；額度問題就換模型或換 CLI；內容已滿（`context_full`）就關掉，縮短 brief 或換內容上限較大的模型再派 |
| `AUTO_NUDGED` | agent 狀態為 `done`／`idle`／`waiting`，沒有 post，無進展 ≥ `state_stall_sec`（180 秒），且還沒催過 | 1 | 推送一次催促，內含 `post` 和 `read` 指令 | 不用處理 |
| `STOPPED_NO_POST` | 同上，但催過之後又過 `state_stall_sec`，仍沒有開始工作 | 1 | 寫鑑識包、發 alert | 讀畫面，看 member 漏了哪一步 |
| `SILENT_HANG` | agent 顯示在工作，但畫面、日誌、子行程 CPU（差值 < 0.5 秒）都沒變，持續 ≥ `silent_hang_sec`（600 秒） | 3 | 寫鑑識包，含完整子行程樹，發 alert | 從鑑識包找出卡住的葉節點行程。可安全重跑的測試，問使用者或在已授權時終止該 PID；涉及外部寫入就交給使用者 |
| `ROUTER_UNREAD` | 給 Coordinator 的 post 超過 `state_stall_sec` 還沒讀 | 1 | 對最新那則再推送一次，同一則只推一次 | 跑 `read --as router` |
| `PROBE_ERROR` | `hc get`／`worker-show` 失敗 | 2 | 發 alert | 用 `diagnose` 確認 member 還在不在 |

只要畫面、日誌或 CPU 有任一項變化，就算有進展：清掉催促紀錄和告警計數。兩種情況例外，因為畫面變了也沒有在工作：

- 後端回報 `blocked` 或 `error`。提示框會自己重畫。
- 催過之後還是停著。畫面變化是催促訊息造成的。

### 多久會收到警報

巡檢每 180 秒一次，所以從停住到 Coordinator 收到警報，最長要：

| 情況 | 最長時間 |
|---|---|
| 等人允許或回答、內容已滿，hc 說得出從何時開始 | 5 分鐘 |
| 同上，後端說不出從何時開始（Orca） | 6 分鐘 |
| 停下沒回報 | 6 分鐘內催促，9 分鐘內警報 |
| 顯示在工作，實際沒有動靜 | 13 分鐘 |

> [!CAUTION]
> `watch` 和 Coordinator 一律不代 member 按權限、信任或登入確認，也不用 `hc send --force`。

## 防重複告警

- 告警簽章：`<worker>:<事件>:<畫面 hash 前 12 碼>`。
- 同一個簽章在 `repeat_cooldown_sec`（600 秒）內不重發。
- 同一個簽章發滿 `max_alerts`（3 次）後就不再發，直到簽章改變。
- 同一輪巡檢的警報依 member 的階段分組，每個階段一則 `alert` post，帶該階段的 `stage`，寄給 Coordinator。`ROUTER_UNREAD` 不屬於任何 member，照舊不指定 `stage`。

## 推送被拒時的通知對帳

Coordinator 的 terminal 停在對話框（例如權限詢問）時，`hc send` 會拒收通知（`t16b is blocked (question)`）。post 仍在 board 上，只有即時推送遺失。下面兩種也算沒送到：

- Coordinator 正在 working：推給 Coordinator 前先用 `hc get` 看狀態，working 就不貼上。貼進進行中的回合會排到回合結束才出現，晚一回合，也會和 Coordinator 用 Monitor 等管道讀到的重複。`hc send --if` 只接受 `idle`／`working`，而 Claude Code 回合結束後是 `done`，所以不用它；`hc get` 之後才開始的回合，通知最多晚一回合到。推給 member 不延後，因為沒有人會補推 member 的通知。Claude Code 停在輸入框、背景還有 Monitor 等工作時，也回報 `working`（實測：`{"msg": "1 monitor still running", "state": "working"}`），所以 watch 補推時，對帳集合中最舊的 post 已等滿 `state_stall_sec`，就不再延後。
- `hc send` 結束碼 0，但 `--json` 回報 `started: false`：文字貼上後目標沒有開始回合。已實測：Claude Code 開著 ctrl+o 對話紀錄檢視時，貼上的文字直接消失。

每次推送的結果都附加到 store 的 `pushes.jsonl`，供事後查證。對帳不讀這個檔，而是每輪從 board 推導哪些 post 還沒通知到 Coordinator。

- 游標：`members.router.last_notified_seq` 表示 Coordinator 已經由一則送達的通知得知到哪個 seq。只有推送成功時才往前移，只增不減。
- 每則推給 Coordinator 的通知都附上當下的未讀數（「另有 N 則未讀」），算法與 `read --as router` 列出的範圍相同：所有 post 中 `seq > last_read_seq`、不是 Coordinator 自己發的、不是本則。所以一則通知送達後，seq 不大於它的未讀 post 都已告知。
- 對帳集合：寄給 Coordinator、`seq` 大於 `last_read_seq` 也大於 `last_notified_seq` 的 post，包含 watch 自己的警報和代發的 `done`。
- 每輪在發完本輪的 post 之後，在鎖內計算對帳集合。非空時，對其中最新一則推一次提醒，用同樣的通知文字，不新增 post。推送成功就在鎖內把 `last_notified_seq` 推到該則 seq。
- 每輪最多推一次。本輪已發過給 Coordinator 的 post（新警報、`ROUTER_UNREAD`、代發的 `done`）時不再另推，因為那些 post 的通知已附未讀數。
- Coordinator 停在對話框多輪時，每輪各試一次，不新增 post，不累加告警計數，也不受冷卻和 `max_alerts` 限制。Coordinator 離開對話框後的下一輪會送達。
- 提問框（`blocked`、`kind: question`）依 hc 的 `status_ms` 已開滿 `state_stall_sec` 時，watch 補推前先送 Esc 取消提問，等 Coordinator 離開 `blocked`（最多約 10 秒）再貼上通知，推送紀錄記 `dismissed: question`。這是 Owner 的決定：曾有 Coordinator 開著提問框 12 小時，期間 member 的 post 全被拒收。權限框（`kind: permission`）不碰。Coordinator 持續回報 working 時，最舊的 post 等滿 `state_stall_sec` 後的那一輪直接推。
- Coordinator 有推送通道時，集合非空 watch 就不休眠，即使已經沒有 `active` 或 `ready` member。休眠前用推送之後重新讀到的集合判斷，不用推送前算出的那份。
- Coordinator 沒有推送通道（`ade` 為 `none` 或 `native`，或沒有 ref）時不推，也不動游標，集合非空也照常休眠。之後 `init` 重新登記 Coordinator，`dispatch` 再啟動 watch，下一輪就會補送。
- 鎖只包住「計算集合」和「推進游標」，推送本身在鎖外。Coordinator 剛好在推送期間讀完時，最多多收一則無害的通知。

## 鑑識包

路徑：`stages/<stage>/watchdog/<worker>_incident_<UTC 時間>.json`。

```json
{
  "timestamp": "2026-11-24T09:30:00Z",
  "worker_id": "impl-01-auth",
  "stage": "01-auth",
  "incident_type": "SILENT_HANG",
  "tier": 3,
  "alert_number": 1,
  "stalled_seconds": 642,
  "ade": "hc",
  "backend_ref": "t110",
  "backend_status": {"backend_state": "live", "agent_status": "working", "status_msg": "", "exit_code": null},
  "screen_tail": ["...最後 40 行..."],
  "watched_logs": [{"path": "...", "exists": true, "size": 53625, "mtime": "...", "tail": ["...最後 20 行..."]}],
  "process_tree": [{"pid": 35192, "ppid": 9904, "name": "cargo", "cpu_sec": 1.05, "cmdline": "..."}],
  "extra": {}
}
```

`diagnose --worker <id>` 會即時產生同樣的內容，不必等 `watch`。
