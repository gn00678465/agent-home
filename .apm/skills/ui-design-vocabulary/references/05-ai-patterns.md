# AI Patterns (#90–105)

> 整理為繁體中文原創 UI 工程規格（色票、圓角與間距數值一律繼承專案 `DESIGN.md`）。概念分類參考：https://topinspo.design/vocabulary

## 90. Prompt Composer / AI 輸入框 [AI Patterns]
- **ID**: `prompt-composer` | **症狀**: `ai-ui`, `hard-to-name`
- **定義**：整合多行輸入、附件上傳、模型切換與送出按鈕於一體的複合式 AI 輸入容器。
- **實作指引**：上方為自適應多行文字區，底部左側排列附件與模式小標籤，右側固定主送出／停止按鈕。
- **易混淆**：`suggested-prompts`、`slash-command`

## 91. Streaming Text / 串流輸出 [AI Patterns]
- **ID**: `streaming-text` | **症狀**: `ai-ui`, `stiff`
- **定義**：模型生成內容時逐字即時呈現並搭配輕量游標提示，取代長時間空白等待。
- **實作指引**：首字到達即刻渲染並自動平順捲動，生成結束後移除閃爍游標並顯示操作列。
- **易混淆**：`skeleton`、`thinking-disclosure`

## 92. Thinking Disclosure / 折疊思考過程 [AI Patterns]
- **ID**: `thinking-disclosure` | **症狀**: `ai-ui`, `cramped`
- **定義**：將冗長的模型推理過程收合為單行「思考耗時」折疊列，讓最終答案優先呈現在眼前。
- **實作指引**：預設收合置於答案上方，顯示簡短耗時與展開箭頭，點擊才顯示完整推理細節。
- **易混淆**：`tool-call-steps`、`streaming-text`

## 93. Citation Pill / 引用標註 [AI Patterns]
- **ID**: `citation-pill` | **症狀**: `ai-ui`, `muddy`
- **定義**：以精巧句末編號標記取代正文中的冗長原始網址，並連結至可核對的來源清單。
- **實作指引**：內文論點末尾放置微型引用編號膠囊，懸停預覽或點擊跳轉，並在回覆下方附精簡來源卡。
- **易混淆**：`diff-view`、`popover-vs-tooltip`

## 94. Slash Command / 斜槓指令 [AI Patterns]
- **ID**: `slash-command` | **症狀**: `ai-ui`, `hard-to-name`
- **定義**：在輸入或編輯游標處鍵入 `/` 就地彈出動作選單，免去切換頂部工具列。
- **實作指引**：偵測 `/` 觸發跟隨游標的可過濾選單，支援方向鍵選取與 `Enter` 插入或執行動作。
- **易混淆**：`command-palette`、`prompt-composer`

## 95. Diff View / 行內對比 [AI Patterns]
- **ID**: `diff-view` | **症狀**: `ai-ui`, `no-hierarchy`
- **定義**：直接在原文脈絡中以語義紅刪除線與語義綠底色標記 AI 改寫內容，並提供接受／拒絕操作。
- **實作指引**：單一視圖內標示刪減與新增字段，緊鄰底部或行尾提供明確的 Accept 與 Reject 按鈕。
- **易混淆**：`citation-pill`、`semantic-color`

## 96. Undo Toast / 可撤銷提示 [AI Patterns]
- **ID**: `undo-toast` | **症狀**: `ai-ui`, `stiff`
- **定義**：對可逆操作直接執行並彈出限時「復原」提示條，取代每次都打斷流程的確認彈窗。
- **實作指引**：執行動作後立即更新畫面，於角落顯示停留數秒的 Toast 並內建可一鍵回滾的 Undo 按鈕。
- **易混淆**：`modal-vs-drawer`、`press-state`

## 97. Suggested Prompts / 推薦提問 [AI Patterns]
- **ID**: `suggested-prompts` | **症狀**: `ai-ui`, `hard-to-name`
- **定義**：空白對話狀態下提供 3–4 個具體範例提問膠囊，降低初次使用者的空白頁阻力。
- **實作指引**：於歡迎語下方呈現精簡提問標籤，點擊直接填入輸入框或立即送出。
- **易混淆**：`empty-state`、`prompt-composer`

## 98. Tool Call Steps / 工具呼叫步驟 [AI Patterns]
- **ID**: `tool-call-steps` | **症狀**: `ai-ui`, `hard-to-name`
- **定義**：將 Agent 背後執行的多步驟工具呼叫轉譯為帶狀態圖示的白話進度清單。
- **實作指引**：每次工具呼叫佔一精簡列（進行中／完成／失敗圖示 + 一句白話描述），原始參數折疊隱藏。
- **易混淆**：`thinking-disclosure`、`streaming-text`

## 99. Context Chips / 上下文標籤 [AI Patterns]
- **ID**: `context-chips` | **症狀**: `ai-ui`, `cramped`
- **定義**：將附加檔案、選取片段或參考來源收斂成輸入框上方可單獨移除的小膠囊。
- **實作指引**：以橫排精簡標籤顯示檔名／來源與移除按鈕 `×`，避免長路徑混進使用者指令正文。
- **易混淆**：`prompt-composer`、`citation-pill`

## 100. Approval Gate / 人工確認節點 [AI Patterns]
- **ID**: `approval-gate` | **症狀**: `ai-ui`, `no-hierarchy`
- **定義**：Agent 執行外發、刪除或不可逆變更前先暫停，以結構化確認卡列明影響範圍待人工核准。
- **實作指引**：卡片清楚呈現目標對象、變更內容與明確的「拒絕／核准」按鈕，未核准前不得執行副作用。
- **易混淆**：`tool-call-steps`、`undo-toast`

## 101. Structured Output / 結構化輸出 [AI Patterns]
- **ID**: `structured-output` | **症狀**: `no-hierarchy`, `ai-ui`
- **定義**：將 AI 萃取出的日程、帳單或表單資料渲染為帶明確欄位與按鈕的實體卡片，取代冗長散文。
- **實作指引**：對高結構度結果採用具視覺層級的卡片元件並附帶直接操作按鈕，刪去多餘開場客套話。
- **易混淆**：`approval-gate`、`tool-call-steps`

## 102. Ghost Text / 幽靈補全 [AI Patterns]
- **ID**: `ghost-text` | **症狀**: `ai-ui`, `cramped`
- **定義**：在游標後方以同基線弱化灰字預覽 AI 續寫建議，配極輕 `Tab` 提示而不彈框遮擋內容。
- **實作指引**：與使用者輸入文字同字級同基線銜接，按 `Tab` 採納、繼續打字或按 `Esc` 即自動消失。
- **易混淆**：`streaming-text`、`combobox`

## 103. Response Versions / 生成版本切換 [AI Patterns]
- **ID**: `response-versions` | **症狀**: `ai-ui`, `cramped`
- **定義**：重新生成 AI 回覆時保留在同張訊息卡片內，以精簡 `‹ 2/3 ›` 切換器原地對照各版本。
- **實作指引**：不覆蓋舊版也不堆疊重複訊息，於卡片底部提供輕量版本步進器方便前後比較。
- **易混淆**：`undo-toast`、`structured-output`

## 104. Voice Input / 語音輸入波形 [AI Patterns]
- **ID**: `voice-input` | **症狀**: `ai-ui`, `stiff`
- **定義**：收音中以即時律動的單色聲波、等寬計時器與明確取消／確認鍵回饋語音狀態。
- **實作指引**：以動態微聲波條搭配 `tabular-nums` 錄音秒數取代靜態紅點，並將取消與送出按鈕清楚分開。
- **易混淆**：`prompt-composer`、`streaming-text`

## 105. Selection Toolbar / 劃詞操作條 [AI Patterns]
- **ID**: `selection-toolbar` | **症狀**: `ai-ui`, `cramped`
- **定義**：僅在使用者反白選取文字時於選區旁就近浮出精簡 AI 改寫膠囊，取代頂部常駐的臃腫工具列。
- **實作指引**：監聽選取範圍座標，於選區上方浮出單色精簡動作條（如改寫、摘要、翻譯），取消選取即刻隱藏並搭配邊界防裁切。
- **易混淆**：`floating-bar`、`ghost-text`
