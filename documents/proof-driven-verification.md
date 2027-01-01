# 3 步證明驅動驗證架構與重構規格（Proof-Driven Verification）

本文件定義 `superagent` 與 `superagent-pstack` 的 Clean-Slate 驗證重構規格，供地端 Coding Agent 讀取後直接執行程式碼重構，並規範重構前後的量化證據收集方式。

> **核心原則**：跳脫舊有「多輪跨模型法庭辯論（Review-Driven）」流程，改以「可執行的確定性證明（Proof-Driven）」作為主導；將跨模型審查移至合併前的最後一步，並大幅降低其觸發比重與阻塞權力。

## 1. 典範轉移：為什麼放棄舊有流程

| 維度 | 舊架構（Review-Driven 法庭模式） | 新架構（3 步 Proof-Driven 證明模式） |
| --- | --- | --- |
| 預設角色配置 | 每個 stage 預設綁定 `impl` + 跨模型 `review`（禁止 `native` 自審） | 單一實作 Agent 持有確定性驗證迴圈，跨模型僅在最後一步條件觸發 |
| 品質把關主力 | 多輪自然語言審查、P0–P3 分級、`objection` 與 `ruling` 辯論 | 事前 I/O 契約、本地快取靜態檢查、真實容器整合／E2E、防篡改閘門 |
| 跨模型定位 | 必經主審（每輪全量或 Diff-Only 審查，P1/P2 即阻擋） | 最後一步的單發盲點探測器（One-Shot Blind-Spot Probe，僅擋 P0） |
| 測試防作弊機制 | 仰賴人工或審查者肉眼發現假測試 | Hook／Git diff 偵測測試篡改，鎖定契約與斷言不被偷改 |
| 合併後防護 | 停在合併前 | Feature Flag、Staging QA 錄影／監控、自動開 Revert PR、事故轉 Eval |

## 2. 架構流程圖（Mermaid）

```mermaid
flowchart TD
    S0["Task / Issue 輸入"] --> S1

    subgraph Step1["Step 1：Proof Contract（開工前鎖定證明契約）"]
        S1["定義 I/O 契約與驗收斷言<br/>鎖定核心行為測試與 E2E 路徑"]
    end

    S1 --> S2A

    subgraph Step2["Step 2：Self-Proving Loop（本地極速自證迴圈）"]
        S2A["實作 Agent 撰寫／修改程式碼"] --> S2B["本地極速確定性檢查<br/>Lint Cache + Typecheck + Contract/E2E"]
        S2B -->|"失敗：明確錯誤訊息回饋"| S2A
        S2B -->|"全綠"| S2C["Deterministic Gate + Test-Tamper Guard<br/>檢查測試檔是否遭弱化或繞過"]
        S2C -->|"偵測到篡改或契約缺漏"| S2A
    end

    S2C -->|"Proof Bundle 通過"| DEC{"高風險變更？<br/>（跨模組／安全／Schema／公開 API／UI 核心流）"}

    subgraph Step3["Step 3：Final Cross-Model Blind-Spot Probe（低比重單發探測）"]
        S3A["單發跨模型盲點掃描（1 Round 上限）<br/>剝離風格與 nit，僅限高信心邏輯／安全缺陷"]
        S3B{"發現高信心 P0 缺陷？"}
        S3A --> S3B
    end

    DEC -->|"否：低風險直接放行"| SHIP
    DEC -->|"是：條件觸發"| S3A
    S3B -->|"是：退回補齊測試證明"| S2A
    S3B -->|"否（或僅 P2/P3 建議）"| SHIP

    subgraph PostMerge["Safe Ship & Post-Merge Feedback（合併後安全網）"]
        SHIP["合併上線（Feature Flag / 漸進發布）"] --> QA["Staging QA 實跑與指標監控"]
        QA -->|"異常偵測"| REV["一鍵 / 自動開 Revert PR"]
        REV --> EVAL["將線上事故轉為永久回歸測試與 Eval"]
    end
```

## 3. 三步證明驅動架構規格

### Step 1：Proof Contract（開工前鎖定證明契約）

- **目標**：在寫任何實作程式碼前，先以「外部可驗證的輸入與輸出邊界」取代事後猜測，避免 Agent 寫出「自圓其說的假單元測試（self-consistent fake unit tests）」。
- **交付物（`proof-contract.md` 或 stage brief 的 `## Proof Contract` 區塊）**：
  1. **I/O 契約**：明列模組或 API 的輸入邊界、輸出狀態與錯誤條件（避免鎖死內部實作細節）。
  2. **不可變驗證指令**：單一步驟即可執行的命令清單（明確 pass/fail、具資訊量的錯誤輸出、決定性不 flaky）。
  3. **風險等級判定**：標記 `low`（一般修正／單模組）或 `high`（安全認證、資料庫 Schema、跨模組契約、公開 API、核心 UI 流程），決定 Step 3 是否觸發。
  4. **受保護測試路徑**：列明既有 E2E／契約測試檔案路徑，交由 Step 2 的 Test-Tamper Guard 監控。

### Step 2：Self-Proving Loop + Deterministic Gate（本地極速自證迴圈）

- **設計標準（Lean / Fast / Robust）**：
  - **Lean**：刪除重複、測實作細節或長期 flaky 的低價值單元測試；保留高信號的 E2E、真實容器整合測試與核心域契約測試。
  - **Fast**：啟用增量與快取（例如 `eslint --cache`、Oxlint + ESLint 混合、僅跑受影響測試），讓單輪回饋時間（`T_loop`）壓低至 2 分鐘內。
  - **Robust**：針對複雜狀態機、解析器或演算法邊界，按需搭配 Property-Based Testing（如 `fast-check`）或狀態空間模型檢查（如 TLA+）。
- **Proof Bundle（確定性證明包）**：
  - 取代舊版「審查者口頭 PASS」，改由指令輸出結構化證明：
    - `static_check`：快取 Lint + Typecheck 執行結果與耗時。
    - `contract_e2e`：契約整合測試與 E2E 實跑結果、耗時與失敗摘要。
    - `ui_evidence`（UI 變更適用）：實際錄影或關鍵狀態截圖 + `served_commit` 驗證。
    - `tamper_check`：**Test-Tamper Guard** 檢查 `git diff` 是否刪除斷言、新增 `.skip`／`eslint-disable`、或修改受保護的測試檔案；若修改測試檔，必須在 Proof Bundle 附上明確理由並自動升級為 `high` 風險。

### Step 3：Optional One-Shot Cross-Model Blind-Spot Probe（低比重最後一步）

- **觸發條件（預設關閉，條件觸發）**：
  - 僅在以下任一條件成立時執行跨模型探測：`risk == high`、Test-Tamper Guard 標記測試檔異動、或使用者手動指定 `--probe`。
  - 低風險變更（`risk == low` 且 Deterministic Gate 全綠）**直接放行進入合併**，跨模型審查次數 `R_cross = 0`。
- **執行規則（嚴格低比重）**：
  - **單發上限（Max 1 Round）**：移除多輪往復、`next-round` 與 `objection / ruling` 法庭流程。
  - **隔離輸入（Fresh Context）**：只餵入 `Proof Contract`、`git diff` 與 `Proof Bundle` 摘要，不繼承實作過程的雜訊對話。
  - **嚴格過濾雜訊**：系統提示詞明確禁止風格評論、命名偏好與 nit；只允許回報「確定性測試未覆蓋的高信心邏輯漏洞、安全風險或狀態競態」。
  - **單一阻塞條件**：僅高信心 **P0（會導致資料遺失、安全漏洞、嚴重契約破壞）** 才退回 Step 2，且退回時必須同時補上一條能重現該缺陷的確定性測試；P2/P3 建議僅作為非阻塞註記。

### Post-Merge Safe Ship & Feedback Loop（合併後安全網）

- 透過 Feature Flag 與漸進式發布降低單次合併的爆炸半徑。
- Staging QA 實跑與關鍵指標監控若抓到異常，走一鍵／自動 Revert PR 流程。
- 每次線上回歸或 Revert 都必須沉澱為一條新的確定性測試或 `evals/` 題目，讓同類缺陷在未來 Step 2 就被攔截。

## 4. 地端重構減法清單與實作對照（給地端 Agent）

> **執行前提醒**：依據本 repo `AGENTS.md`，修改程式碼前請先於目標分支檢查 `git status` 與最新 `main`，若下方對照與實際程式碼有差異，以實際程式碼為準並回報。

### 4.1 應刪除或廢除的舊有機制（Subtractive Removal）

| 檔案路徑 | 舊有機制／符號 | 重構動作 |
| --- | --- | --- |
| `.apm/skills/superagent/scripts/sa/stage.py` | `DEFAULT_STAGE_ROLES = (("impl", "write"), ("review", "review"))` | 改為預設僅啟動單一實作角色 `("impl", "write")`，不再預設派發 `review` |
| `.apm/skills/superagent/scripts/sa/stage.py` & `commands.py` | `NATIVE_REVIEW_FORBIDDEN` 強制跨模型規則 | 移除強制跨模型阻擋；本地自證由實作 Agent 執行確定性指令 |
| `.apm/skills/superagent/scripts/sa/stage.py` | `cmd_next_round`、`DEFAULT_MAX_REVIEW_ROUNDS = 2` | 移除多輪審查推進機制，Step 3 嚴格限制為單發（1-shot） |
| `.apm/skills/superagent/scripts/sa/stage.py` | `evaluate_fail_reviews`、`evaluate_objections`、`ruling` 流程 | 廢除法庭辯論狀態機，改以 `Proof Bundle` + `P0-only` 判定取代 |
| `.apm/skills/superagent/scripts/sa/commands.py` | `default_review_brief_text()` 中的 Round 2 Diff-Only 與 P1/P2 即 FAIL 規則 | 重寫為精簡的 One-Shot Blind-Spot Probe Prompt（剝離風格／nit，僅 P0 阻塞） |
| `.apm/skills/superagent/references/REVIEW.template.md` | T0/T1/T2 審查表、P1/P2 雙雙觸發 `VERDICT: FAIL`、2 輪上限條款 | 替換為 `PROOF_CONTRACT.template.md` 與精簡版 `BLIND_SPOT_PROBE.template.md` |
| `.apm/skills/superagent-pstack/SKILL.md` | `write` 一貼 `done` 就立刻並發派送 `review` / `Gauntlet` | 改為先跑 `verify-proof` 確定性閘門，僅高風險 PR 在最後一步觸發單發 Probe |

### 4.2 應保留與新增的模組（What to Keep & Build）

| 檔案路徑 | 保留／新增項目 | 具體規格 |
| --- | --- | --- |
| `.apm/skills/superagent/scripts/sa/stage.py` | 保留並擴充 `check_acceptance`（`served_commit`、UI 狀態證據） | 整合進統一的 `verify-proof`（或改寫 `cmd_verify_gate`），輸出結構化 `proof_bundle.json` |
| `.apm/skills/superagent/scripts/sa/tamper_guard.py`（新增） | **Test-Tamper Guard** | 檢查 `git diff <base>...HEAD`：偵測測試檔刪除斷言、新增 `.skip`/`only`/`eslint-disable`/`@ts-ignore` 或修改受保護測試路徑，並回傳 `tamper_flags` |
| `.apm/skills/superagent/scripts/sa/metrics.py`（新增） | **Verification Telemetry Logger** | 自動在 stage 結束時寫入 6 欄位驗證遙測紀錄（見第 5 節），供前後對比 |
| `.apm/skills/superagent/SKILL.md` | 更新工作流說明 | 以 3 步 Proof-Driven 取代舊版多輪 Review-Gate 說明 |
| `.apm/skills/superagent-pstack/SKILL.md` | 更新編排規則 | 實作完成 → 跑 Deterministic Gate → 依 `risk` 與 `tamper_flags` 決定是否觸發 Step 3 One-Shot Probe |

## 5. 驗證的前後證據收集項目（Before vs. After Evidence Spec）

為確保這次重構帶來可驗證的實質效益（例如加速倍數、每張 PR 節省分鐘數、人工注意力回報），而不是「體感變快」，重構前後必須以**同一套量化口徑**收集證據。

### 5.1 重構前（Baseline）證據萃取來源

在開始修改 `superagent` 程式碼之前，先從既有工作區與 Git 歷史冷凍至少 **10 張近期已完成 PR（或 stage）** 的 Baseline 證據，輸出至 `evals/verification-baseline.jsonl`：

1. **Superagent 歷史狀態檔**（`.superagent/<owner>-<repo>/`）：
   - `state.json`：萃取每個 stage 的建立時間、結束時間、總輪數（`round`）、是否進入 `objection`／`ruling`。
   - `board.jsonl`：計算 `impl` 首次貼 `done` 到 `review` 最終貼 `PASS` 之間的等待與來回時間、各次 `FAIL` 的嚴重度分布（P0/P1/P2/P3）。
   - `stages/*/logs/`：統計跨模型審查呼叫次數、Token 消耗量（input/output）與單次執行耗時。
2. **CI 與 Git 紀錄**：
   - 透過 `gh pr list --state merged` 與 `gh run list` 萃取對應 PR 的 CI 執行時間（`T_ci`）、PR 建立到合併總耗時（`T_merge`）。
   - 透過 `git log --grep="Revert"` 與近 14 天 hotfix／bugfix commit 統計基準期 `Revert%` 與逃逸缺陷數（`Escape`）。

### 5.2 五大核心指標與比較公式

| 指標維度 | 代號 | 定義與收集方式 | 比較計算公式 | 目標方向 |
| --- | --- | --- | --- | --- |
| **本地回饋速度** | `T_loop` | 單次「修改程式碼 → 跑完本地確定性檢查並取得結果」的牆鐘秒數／分鐘數 | 加速倍數 = `T_loop_before / T_loop_after`<br/>每次節省 = `T_loop_before - T_loop_after` | 壓至 `< 2 min`（目標 ≥ 5x 加速） |
| **CI 管線耗時** | `T_ci` | PR 觸發 CI 到全綠的總耗時（秒） | 加速倍數 = `T_ci_before / T_ci_after`<br/>單 PR 節省分鐘 = `(T_ci_before - T_ci_after) / 60` | 目標 ≥ 3x 加速 |
| **端到端合併耗時** | `T_merge` | 從實作首次完成（first `done`）到可合併（ready-to-merge）的總分鐘數 | 加速倍數 = `T_merge_before / T_merge_after`<br/>單 PR 節省分鐘 = `T_merge_before - T_merge_after` | 顯著下降（消除多輪等待） |
| **跨模型審查成本** | `R_cross` / `tokens` | 每張 PR 觸發跨模型審查的次數與 Token 消耗量 | 次數降幅 = `(R_before - R_after) / R_before`<br/>Token 節省率 = `(Tok_before - Tok_after) / Tok_before` | `R_cross` 降至 `0`（低風險）或 `≤ 1`（高風險），Token 降 ≥ 60% |
| **人工注意力與品質安全** | `H_attn` / `Revert%` / `Escape` | 人工審查與處置 PR 的總分鐘數（含事後修 bug 與 revert）；合併後 7 天內 Revert 比例與逃逸至生產環境的 P0/P1 缺陷數 | **Net Human Time Saved** = `(H_review + H_bugfix)_before - (H_review + H_bugfix)_after` | `H_attn` 下降且 `Revert%`、`Escape` **不惡化**（持平或下降） |

### 5.3 統一的 6 欄位結構化紀錄 Schema

重構前後每一張納入評估的 PR／Stage，均以同一份 6 欄位 JSONL（可同步匯出 Markdown 表格）保存於 `evals/verification-metrics.jsonl`：

```json
{
  "pr_id": "owner/repo#123",
  "mode": "baseline | proof_driven",
  "risk_tier": "low | high",
  "timing": {
    "t_loop_sec": 95,
    "t_ci_sec": 42,
    "t_merge_min": 6.5
  },
  "cross_model": {
    "rounds": 0,
    "tokens": 0,
    "p0_found": 0,
    "false_positive_nits": 0
  },
  "quality_and_human": {
    "human_review_min": 2.0,
    "human_bugfix_min": 0.0,
    "tamper_flags": 0,
    "reverted_within_7d": false,
    "escaped_bugs": 0
  }
}
```

### 5.4 兩週成對實測 SOP 與驗收門檻

1. **樣本配對**：選取同類型專案與相近變更複雜度（以修改檔案數、diff 行數與 `risk_tier` 分層），收集 **Baseline ≥ 10 張 PR** 與 **Proof-Driven ≥ 10 張 PR**。
2. **固定基準測試集**：另抽 3–5 題歷史真實 PR（含至少 2 題過去曾抓到真實 bug 或發生過 revert 的案例），以 `evals/` 重播確認新架構的 Step 2 確定性測試與 Step 3 單發 Probe 仍能攔截關鍵缺陷。
3. **驗收通過條件（Pass Gate）**：
   - `T_merge` 中位數縮短 **≥ 40%**（或加速 **≥ 1.7x**）且 `T_loop` 壓低至 **≤ 2 分鐘**。
   - 跨模型審查總 Token 消耗下降 **≥ 60%**，低風險 PR 跨模型觸發率為 **0%**。
   - `Net Human Time` 呈現正節省，且 7 天內 `Revert%` 與 `Escape` **不高於 Baseline**。
4. **回退與調校條件（Rollback / Tune）**：
   - 若出現任何逃逸至線上的 P0 缺陷，立即將該事故補寫為 Step 2 確定性回歸測試，並檢討 `risk_tier` 觸發規則或 Test-Tamper Guard 覆蓋範圍，而非退回舊版多輪法庭辯論。

## 6. 參考資料

- **Notion 專案頁（含完整視覺化報告與流程圖）**：[Testing for coding agents](https://app.notion.com/p/4389e18eb3ef800ea5d0d07cd020cf7d)
- **Ben Holmes (`@BHolmesDev`, Warp)** — *It's time to fix your agent's verification loop* (2026-12-29)：<https://x.com/BHolmesDev/status/2138010573598032078>
- **Addy Osmani (`@addyosmani`)** — *How the Claude Code team does code review* (2026-12-21)：<https://x.com/addyosmani/status/2114604912520921136>
- **Addy Osmani (`@addyosmani`)** — *Testing for coding agents* (2026-12-20)：<https://x.com/addyosmani/status/2133821323004760171>
- **Evgenii Matsiuk (`@e_matsyuk`)** — *Unit Tests Are Dead. And That’s Fine* (2026-12-23)：<https://x.com/e_matsyuk/status/2135801619799572710>
