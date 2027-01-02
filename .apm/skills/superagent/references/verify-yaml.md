# `VERIFY.yaml`

檢查引擎放在 superagent，專案只放 `VERIFY.yaml`。語言 Preset 已經夠用時，連這個檔案都不用放。

設定一律從預設分支讀取。PR 改了 `VERIFY.yaml`，合併後才生效。

## 自動選擇 Preset

| 根目錄有 | Preset |
|---|---|
| `go.mod` | `go` |
| `Cargo.toml` | `rust` |
| `pyproject.toml` | `python` |
| `package.json` | `ts-frontend` |
| `package.json`，加上 `bun.lock` 或 `bun.lockb` | `ts-bun` |

同時符合兩種語言，或一種都不符合時會停下。這時寫一份 `VERIFY.yaml`，用 `preset:` 指定。

## 完整範例

```yaml
preset: go
fast_loop:
  - 'go vet ./...'
contract_e2e:
  - 'go test -count=1 -run TestContract ./cmd/app'
  - run: 'go test -count=1 ./internal/deploy'
    paths:
      - 'internal/deploy/**'
      - 'internal/rootfs/**'
robust:
  - 'go test -count=1 -run Property ./...'
protected_tests:
  - 'cmd/app/testdata/contract/**'
high_risk_paths:
  - 'internal/auth/**'
removed_lines:
  - '^func ([A-Z]\w*)\('
  - pattern: 'json:"([^",]+)'
    paths:
      - 'internal/api/**'
contract_extra: 'verification/contract-extra.md'
probe_extra: 'verification/probe-extra.md'
```

## 欄位

| 欄位 | 用途 | 和 Preset 的關係 |
|---|---|---|
| `fast_loop` | 每次都跑的靜態檢查和快速測試 | 取代 |
| `contract_e2e` | 契約和整合測試。可以加路徑條件 | 取代 |
| `robust` | 命中 `high_risk_paths` 或 `removed_lines` 時才跑的深入測試 | 取代 |
| `high_risk_paths` | 改到就是高風險，要跨模型檢查 | 取代 |
| `removed_lines` | 移除公開函式或旗標就是高風險。可以加路徑條件 | 取代 |
| `protected_tests` | 不能隨意改的測試和檢查工具。改到就要寫理由，而且升為高風險 | 加在一起，專案不能拿掉 Preset 的項目 |
| `tamper_*` | 判斷測試被改弱的樣式 | 加在一起 |
| `ci_jobs` | 要通過的 CI job | 取代 |
| `contract_extra`、`probe_extra` | 專案自己的條款，見下方 | Preset 沒有 |
| `max_probe_rounds` | 跨模型檢查的上限，預設 1 | 取代 |
| `timeout_sec` | 一個指令的時間上限，預設 1800 | 取代 |
| `target_sec` | 整份證明的目標秒數，預設 120。超過時印出 `slow:` 和最慢的指令，不算失敗 | 取代 |
| `run_test`、`run_tests`、`ran_nothing`、`ran_something`、`did_not_build` | 怎麼跑單一測試，以及怎麼看出沒有測到 | 取代 |
| `fix_commits` | 哪些 commit 算修 bug，要登記問題 | 取代 |

只支援上面範例的寫法。不認得的欄位、重複的欄位、縮排不對，都會停下並指出行號。值裡有特殊字元時，整個值用單引號包起來。

檢查指令可以用環境變數 `VERIFY_BASE`，它是這次改動的起點 commit。

`prove` 同時執行所有指令。指令不能共用同一個暫存檔或連接埠。有先後順序的，用 `&&` 寫成一條。

`paths` 裡用 `!` 開頭的樣式代表排除，例如 `'!**/internal/**'`。

## 依路徑挑選 `contract_e2e`

- 沒有 `paths` 的指令每次都跑。
- 有 `paths` 的指令，改到其中任何一個檔案才跑。刪除檔案也算。
- 沒跑的指令會印出 `skip`，並記在證明檔的 `contract_e2e.skipped`。
- `paths` 在專案裡找不到任何檔案時，檢查不通過。程式搬家時要一起改。

指令超過 10 秒，而且只和某幾個目錄有關時，就加上 `paths`。它看的是檔案，不是相依關係：改共用模組也要跑時，把共用模組寫進 `paths`。整套測試由 CI 負責。

## `removed_lines` 看名稱有沒有消失

每一條是正規表示式，括號抓到的是名稱。引擎比較改動前後，同一個資料夾裡少了哪些名稱：

- 算移除：刪掉、改名，或搬到別的資料夾。
- 不算：新增、改說明文字、改參數，或在同一個資料夾裡搬移。

沒有 `paths` 時看所有程式碼，測試不算。沒有括號時比對整行，改說明文字也會算成移除。

Preset 涵蓋的範圍：

| Preset | 公開函式 | 旗標 |
|---|---|---|
| `go` | 大寫開頭的函式，和大寫型別的方法。`internal/` 裡的不算，模組外面用不到 | cobra 的旗標和子命令、標準函式庫的 `flag` |
| `rust` | `pub fn` | clap 寫出名稱的旗標。只寫 `long`、由欄位推出名稱的抓不到 |
| `python` | 不以底線開頭的模組層函式。類別的方法不算 | `argparse`、`click` |
| `ts-bun`、`ts-frontend` | `export` 的函式。`export { … }` 清單抓不到 | `commander` 的 `.option` |

## `high_risk_paths` 只列最少的路徑

只放三種：登入和權限、秘密的儲存和傳送、會動到既有資料的遷移。寫檔案，不要寫整個模組。

路徑比對看不出改了什麼。把公開 API、資料格式、核心流程的檔案也放進來時，改一行內部邏輯也會變成高風險；真的移除公開函式時，檔案又常常不在清單上。用 apm-go 最近 30 個 PR 計算：

| 清單 | 高風險 | 需要跨模型檢查 |
|---|---|---|
| 五類都列，共 20 條 | 17 | 21 |
| 只列登入和秘密處理，共 5 條 | 3 | 14 |

其他風險用別的方法處理：

| 風險 | 由誰擋下 |
|---|---|
| 移除別人在用的函式、指令或旗標 | `removed_lines` 自動升為高風險 |
| 改了函式的參數、檔案格式或輸出內容 | 在驗收條件標 `risk: high`，以及把錄下輸出的契約測試放進 `protected_tests` |
| 刪除或覆寫使用者的內容 | 在驗收條件標 `risk: high`，以及 `verification/replay.json` 的類型規則 |
| 測試被刪除、改弱或跳過 | 自動偵測，不用寫路徑 |
| 改了期望值或 TLA+ 模型（`*.tla`），而且驗收條件沒有事先列出 | 自動偵測，不用寫路徑 |
| 改了其他檢查工具，例如驗證腳本 | 把路徑放進 `protected_tests` |

調整清單前，先用最近 30 個 PR 試算。

## 事先說明的測試改動

改了既有測試的期望值，可能是新行為需要，也可能是遷就錯誤。從 diff 分不出來，所以看有沒有在開工前說明。

驗收條件的 `expected-test-changes` 列出的改動，照樣顯示，commit 也要寫理由，但不升為高風險。引擎比對路徑和測試名稱：

| 改動 | 可以事先說明 |
|---|---|
| 既有測試的期望值改了 | 可以，要寫測試名稱 |
| 模型改了 | 可以，寫路徑 |
| 受保護的檔案只增加內容，原本的每一行都還在 | 可以，寫路徑 |
| 受保護的測試檔只多了新的測試 | 不用說明，不會標記 |
| 測試和它測的函式一起刪掉，而且沒有換個名字留下來 | 可以，要寫測試名稱。引擎會確認函式真的不在 |
| 函式還在卻刪掉測試、拿掉斷言、加上跳過、改掉受保護檔案原本的內容 | 不可以，一律高風險 |

CI 看不到驗收條件，所以 CI 印出的風險可能比較高。是否需要跨模型檢查，以 `proof-gate` 為準。

## 專案自己的條款

`contract_extra` 和 `probe_extra` 各指向一個 Markdown 檔。內容加在共用範本後面，不會取代它。

**`contract_extra`** 分成兩部分：

- **第一個標題之前**：放進 `## Proof Contract`，開工後和驗收條件一起鎖定。沒填完不能開工，刪掉條款也不能開工。
- **第一個標題之後**：放在驗收條件後面，不鎖定。開 PR 前才勾選的項目放這裡。

```markdown
- **依據**：<填寫：PRODUCT.md 或 AGENTS.md 的條目，引用原文>
- **Limits**：<填寫：刻意不處理的輸入或平台；沒有就寫「無」>

## 開 PR 前

- [ ] 既有使用者看得到的改變，已寫進 release notes。<證據：連結>
```

要人填的地方用 `<填寫：…>`。檔案裡不能有 `risk`、`scope` 這類由 superagent 填的區塊。

**`probe_extra`** 整份放進跨模型檢查的說明，標題是「這個專案另外要看的」。裡面要分段時用 `###`。

## 測試寫在原始碼裡的語言

Rust 的 `#[cfg(test)]` 區塊算測試，同一個檔案的其他部分算產品程式。樣式在 Preset 的 `tamper_inline_tests`。它用大括號找區塊的結尾，只適用大括號語言。
