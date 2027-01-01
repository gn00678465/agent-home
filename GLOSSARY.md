# GLOSSARY（術語對齊表）

`agent-home` 是個人跨工具的 AI 開發協作入口，負責把需求拆成可驗證的 **Stage**、分派給獨立 **Member** 執行與審查，並以一致的語言向 **Owner** 回報與交付。

## 核心角色與工作單位

**Owner**：
對產品語意、**Red-Line Approval** 與最終驗收負最終決策權的人類使用者。
*Avoid*：使用者、人類、PM

**Member（成員）**：
為同一個 **Objective** 工作的 agent，包含一位 **Coordinator**，以及在 **Workspace** 中依指派的 **Role** 執行單一寫作或審查職責的其他成員。只有 **Coordinator** 與 **Owner** 對話。
*Avoid*：Worker、子代理、開發者、執行緒

**Coordinator**：
負責釐清需求、建立 **Stage**、派工、裁定一般爭議並對 **Owner** 單一窗口回報的 **Member**；不親自實作，升級的爭議交由 **Owner** 裁定。
*Avoid*：Router、主代理、總控、Orchestrator

**Objective（任務目標）**：
跨單一或多個 **Stage** 的整體需求（包含 **Feature Scope**、上限、Proof Bar 與 Hard Invariant），由 **Coordinator** 在開工前向 **Owner** 確認後，再拆分為各 **Stage** 的 **Mandate**。只屬於一個專案；涉及兩個專案時，各開一個 **Objective**。
*Avoid*：Mandate、總需求、大任務

**Stage**：
針對單一交付目標建立的獨立工作單位，擁有明確的 **Mandate**、**File Scope** 與專屬 **Workspace**。
*Avoid*：任務、Ticket、回合

**Mandate**：
一個 **Stage** 要達成的預期結果與成功條件，只描述目標與邊界，不規定實作步驟。只指單一 **Stage** 層級；跨多個 **Stage** 的整體需求稱為 **Objective**。
*Avoid*：實作計畫、Plan、Spec、Objective

**Workspace（工作現場）**：
**Stage** 專屬、與主分支隔離的工作副本；同一 **Stage** 的寫作與審查 **Member** 共用它，**Stage Closure** 時清理。
*Avoid*：Worker、隔離現場、沙盒、工作目錄

**Role（角色）**：
在單一 **Stage** 內由 **Coordinator** 命名並經 **Owner** 確認的 **Member** 職責設定，分為寫作類（補齊 **Mandate**、實作、修正）與審查類，並綁定執行工具與模型。
*Avoid*：身分、Persona、Agent 類型

## 狀態與進度（拆解「進度」撞車）

**Stage Status（單專案進度）**：
單一專案內所有進行中 **Stage** 的即時結構化狀態，包含 **Round**、**Proof Gate** 狀態與 **Cross-Model Check** 次數。
*Avoid*：進度、目前狀態

**Portfolio Overview（跨專案總覽）**：
跨多個專案的統一注意力燈號清單，用來判斷哪個專案正在等待 **Owner** 拍板、卡住或可進入 **Stage Closure**。
*Avoid*：總進度、儀表板

**Progress Check（對話進度摘要）**：
針對本輪一般對話沒有進行中的 **Stage** 時，提供給 **Owner** 的輕量文字進度摘要。
*Avoid*：進度報告、狀態表

## 邊界、審查與授權（拆解「範圍／審查／放行」撞車）

**Feature Scope（需求邊界）**：
開工前與 **Owner** 確認要做與不做的產品能力範圍。
*Avoid*：範圍、白名單

**File Scope（檔案白名單）**：
一個 **Stage** 內允許被修改的檔案路徑集合，作為自動化驗證的硬性邊界。
*Avoid*：範圍、改動清單

**Pre-Work Review（開工前審查）**：
在寫程式碼前，對 **Objective**、**Mandate** 與設計提案進行的紅隊或減法檢核，目的是補出工程與產品空白，並刪去多餘複雜度。
*Avoid*：審查、Code Review

**Cross-Model Check（跨模型檢查）**：
合併前的最後一步：由和實作者不同的模型看一次驗收條件、改動和 **Proof Bundle**，找測試沒蓋到的問題。只在高風險、既有測試被改弱、或手動指定時做。每個 **Stage** 預設一次，專案可以用 `max_probe_rounds` 調高。只有弄丟資料、安全漏洞或嚴重破壞契約會擋合併。
*Avoid*：審查、Loop Review、Code Review

**Standalone Review（獨立變更審查）**：
針對一份凍結變更集或 PR 進行的多視角獨立評審與投票，不綁定多輪派工迴圈，修正項須經 **Owner** 勾選。
*Avoid*：審查、Gauntlet

**Rule Exception（規則例外核准）**：
**Owner** 對超出 **File Scope**、達 **Round** 上限或重做上限等閘門規則所給的逐項裁定。
*Avoid*：放行、確認、繞過規則

**Red-Line Approval（紅線授權）**：
**Owner** 對不可逆、對外或花費成本的高風險動作所給的明確許可，包括合併主分支、強制推送（含 `--force-with-lease`）、在 `agent-home` 執行 `git commit`、資料庫遷移、刪除正式資料、付費操作，以及建立 PR、Issue 或其他對外發佈。已授權開立的 PR，後續以一般推送更新同一分支不需重新授權；推送 **Stage** 的功能分支讓 CI 跑、不開 PR，也不需授權。強制推送都不適用。
*Avoid*：放行、核准、確認

## 迴圈、閘門與爭議

**Round（輪次）**：
一次寫作（第一輪是實作，之後是修正）加上它之後的檢查；**Cross-Model Check** 或 PR review 要求修正時才進入下一輪；每個 **Stage** 有輪次上限，到上限就停止修正；**Owner** 給予 **Rule Exception** 時可再開一輪。
*Avoid*：回合、迭代、Iteration

**Attempt（重做）**：
**Stage** 從起點重新開始的次數；僅於實際啟動重做時遞增（達到 **Round** 上限本身只會停止修正），並隔離舊的 **Ruling**，**Cross-Model Check** 次數不歸零。超過重做上限需要 **Rule Exception**。
*Avoid*：重試、Retry、重來

**Proof Contract（驗收條件）**：
開工前寫在 brief 裡的輸入、輸出、邊界、驗收指令、風險等級和受保護的測試，加上專案自己的條款。沒填完不能派實作者；開工後要改須 **Owner** 同意。
*Avoid*：需求、規格、測試計畫

**Verification Engine（檢查引擎）**：
superagent 裡判斷一個改動的程式：算風險、找被改弱的測試、執行檢查、重播登記過的問題。專案不放副本，CI 用完整的 commit SHA 取得固定版本。
*Avoid*：verify.py、檢查程式、檢查腳本

**VERIFY.yaml（專案設定）**：
專案根目錄的設定檔，寫出和語言 **Preset** 不同的檢查指令、高風險路徑、受保護的測試和專案條款。一律讀預設分支上的版本。
*Avoid*：config.json、驗證設定

**Preset（語言預設）**：
superagent 替一種語言準備好的設定。專案根目錄的檔案決定用哪一份，夠用時專案不用寫 **VERIFY.yaml**。
*Avoid*：範本、預設檔

**Register（登記簿）**：
專案的 `verification/replay.json`，記錄每個漏掉的問題、抓得到它的測試、屬於哪一類錯誤，以及每一類的規則。
*Avoid*：問題清單、事故紀錄

**Proof Bundle（證明檔）**：
**Verification Engine** 替一個 commit 留下的紀錄：跑了哪些驗收指令、結果、風險等級、被改弱的測試和引擎版本。
*Avoid*：測試報告、日誌

**Proof Gate（驗證閘門）**：
**Stage** 宣告完成或合併前必過的自動化檢核，確認完成標記、**Proof Bundle**、**File Scope**、同一個 commit 的 CI 結果、需要時的 **Cross-Model Check** 與 **User-Visible Acceptance**。
*Avoid*：Verify Gate、檢查、CI、測試

**Ruling（裁定）**：
**Coordinator** 對工程細節、審查意見或爭議所作、留有紀錄的決定，會帶入後續 **Member** 的工作指示。
*Avoid*：決議、回覆、結論

**User-Visible Acceptance（真實環境驗收）**：
對 **Owner** 會在真實環境看到結果的 **Stage**，部署後以截圖與部署步驟紀錄，證明驗收的對象就是待合併的版本。
*Avoid*：UAT、手動測試、截圖驗證

## 交接、交付與結案（拆解「收尾」撞車）

**Handoff（暫停交接）**：
因時間盒到期、達成階段目標、等待 **Owner** 拍板或準備關機而暫停時，保留 **Workspace** 並記錄接續切入點，供下一次 **Coordinator** 續跑的狀態切換。
*Avoid*：收尾、結案、完工報告

**Delivery Verdict（完工交付判定）**：
向 **Owner** 回報 **Stage** 或任務的交付結果時，提供的白話結果判定（已完成、部分完成或未完成）、影響半徑與可溯源實證紀錄，並須逐項列出未完成與未驗證項目的證據或原因。
*Avoid*：收尾、總結、Handoff

**Stage Closure（階段結案）**：
在 PR 合併（見 agent-home `AGENTS.md`「工作規則」第 2 條）、**Owner** 完成最終確認或決定棄置後，封存該 **Stage** 紀錄並清理 **Workspace** 的終止動作；結案裁定生效後，即使 **Workspace** 清理中斷，**Stage** 仍維持已結案狀態。
*Avoid*：收尾、暫停、關閉 Member
