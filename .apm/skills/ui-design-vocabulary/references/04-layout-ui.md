# Layout & UI (#65–89)

> 整理為繁體中文原創 UI 工程規格（色票、圓角與間距數值一律繼承專案 `DESIGN.md`）。概念分類參考：https://topinspo.design/vocabulary

## 65. Button Hierarchy / 按鈕主次 [Layout & UI]
- **ID**: `button-hierarchy` | **症狀**: `no-hierarchy`
- **定義**：每個操作區只保留一個實心主按鈕，其餘次要動作降級為描邊按鈕或純文字連結。
- **實作指引**：盤點區域內所有動作，唯一首要任務用主按鈕樣式，次要動作退為描邊或幽靈按鈕。
- **易混淆**：`accent`、`hierarchy`

## 66. Touch Target / 點擊熱區 [Layout & UI]
- **ID**: `touch-target` | **症狀**: `cramped`, `hard-to-name`
- **定義**：維持圖示視覺纖細，但將實際可點擊區域擴大至至少 40×40px，降低誤點率。
- **實作指引**：小圖示外層按鈕保留足夠內距或最小寬高（≥ 40px），兼顧視覺輕盈與好點。
- **易混淆**：`padding`、`gap`

## 67. Empty State / 空狀態 [Layout & UI]
- **ID**: `empty-state` | **症狀**: `hard-to-name`
- **定義**：無資料或篩選無結果時的引導畫面，說清原因並提供直接的下一步操作。
- **實作指引**：以精簡圖示、一句白話說明與單一明確行動按鈕（如「重設篩選」或「新增項目」）取代光禿文字。
- **易混淆**：`skeleton`、`inline-validation`

## 68. Inline Validation / 即時校驗 [Layout & UI]
- **ID**: `inline-validation` | **症狀**: `hard-to-name`
- **定義**：將欄位錯誤訊息直接顯示在該輸入框正下方，無需回到表單頂部對照。
- **實作指引**：於出錯欄位下方以語義錯誤色顯示具體修正提示，並將該欄位描邊轉為錯誤狀態且綁定 `aria-describedby`。
- **易混淆**：`empty-state`、`proximity`

## 69. Skeleton / 骨架屏 [Layout & UI]
- **ID**: `skeleton` | **症狀**: `hard-to-name`
- **定義**：資料載入期間以貼近最終版面形狀的灰色佔位塊呈現，減少版面跳動感。
- **實作指引**：依實際元件結構（頭像、標題行、內文行）繪製輕柔脈動佔位，取代整頁空白配單一轉圈圖示。
- **易混淆**：`empty-state`、`streaming-text`

## 70. Popover vs. Tooltip / 浮層與提示 [Layout & UI]
- **ID**: `popover-vs-tooltip` | **症狀**: `hard-to-name`
- **定義**：Tooltip 只用於純文字簡短標註；凡包含按鈕、輸入框或連結的互動內容都必須放進 Popover。
- **實作指引**：可點擊或可複製的內容改為點擊開啟、可駐留互動的 Popover，勿塞進懸停即消失的 Tooltip。
- **易混淆**：`modal-vs-drawer`、`command-palette`

## 71. Modal vs. Drawer / 彈窗與抽屜 [Layout & UI]
- **ID**: `modal-vs-drawer` | **症狀**: `hard-to-name`
- **定義**：彈窗會中斷整個頁面流程；抽屜自側邊滑出，讓使用者在檢視詳情或篩選時仍看得見背景列表。
- **實作指引**：列表詳情與複雜篩選優先採用右側 Drawer；居中 Modal 只留給關鍵確認或獨立建立流程。
- **易混淆**：`popover-vs-tooltip`、`shared-element`

## 72. Tabs vs. Segmented / 標籤頁與分段器 [Layout & UI]
- **ID**: `tabs-vs-segmented` | **症狀**: `hard-to-name`, `no-hierarchy`
- **定義**：標籤頁切換不同功能頁；分段器切換同一份資料的不同檢視模式或區間。
- **實作指引**：頂層頁面導覽用 Tabs，列表檢視切換（如表格／卡片）或時間區間用精巧 Segmented Control。
- **易混淆**：`switch-vs-checkbox`、`button-hierarchy`

## 73. Switch vs. Checkbox / 開關與複選框 [Layout & UI]
- **ID**: `switch-vs-checkbox` | **症狀**: `hard-to-name`
- **定義**：開關代表撥動即刻生效的設定；複選框用於多選或需按提交才生效的表單選項。
- **實作指引**：即時切換功能改用 Switch；需搭配「儲存」按鈕或批次勾選列表則使用 Checkbox。
- **易混淆**：`tabs-vs-segmented`、`inline-validation`

## 74. Command Palette / 命令面板 [Layout & UI]
- **ID**: `command-palette` | **症狀**: `hard-to-name`
- **定義**：透過 `⌘K` / `Ctrl+K` 喚出的全域搜尋動作浮層，鍵入關鍵字即可快速執行功能。
- **實作指引**：集中常用頁面跳轉與高頻操作，支援鍵盤上下選取、即時過濾與右側快捷鍵徽標提示。
- **易混淆**：`popover-vs-tooltip`、`tabs-vs-segmented`

## 75. Bento Grid / 便當盒佈局 [Layout & UI]
- **ID**: `bento-grid` | **症狀**: `no-hierarchy`, `hard-to-name`
- **定義**：依資訊重要度分配不同格幅大小的非對稱網格，讓主指標自然成為視覺焦點。
- **實作指引**：以 CSS Grid 跨欄／跨列放大核心 KPI 卡片，次要數據退居旁側小格，取代四格均分的呆板排法。
- **易混淆**：`hierarchy`、`nested-cards`

## 76. Progressive Disclosure / 漸進式披露 [Layout & UI]
- **ID**: `progressive-disclosure` | **症狀**: `cramped`, `no-hierarchy`
- **定義**：首屏只露出最高頻的核心選項，將低頻進階設定收納至折疊區或次級入口。
- **實作指引**：保留 2–3 個最常用篩選／參數於主畫面，其餘進階條件收進可展開區塊，減少認知負擔。
- **易混淆**：`thinking-disclosure`、`empty-state`

## 77. Combobox / 可搜下拉框 [Layout & UI]
- **ID**: `combobox` | **症狀**: `hard-to-name`, `cramped`
- **定義**：在下拉選單頂部固定即時搜尋框，選項繁多時可打字快速過濾定位。
- **實作指引**：選項超過約 8–10 個的下拉選單改用 Combobox，支援鍵盤導覽與關鍵字即時篩選。
- **易混淆**：`command-palette`、`popover-vs-tooltip`

## 78. Input Affix / 輸入框前後綴 [Layout & UI]
- **ID**: `input-affix` | **症狀**: `cramped`, `hard-to-name`
- **定義**：將固定單位、幣別或網址協議直接內嵌於輸入框首尾，使用者只需填核心數值。
- **實作指引**：把標籤括號內的格式備註移入輸入框弱化前綴／後綴槽位，減少填錯與標籤冗長。
- **易混淆**：`inline-validation`、`shortcut-hint`

## 79. Split Button / 組合按鈕 [Layout & UI]
- **ID**: `split-button` | **症狀**: `cramped`, `no-hierarchy`, `hard-to-name`
- **定義**：將主操作與其衍生變體合併為單一按鈕，左側直接執行主動作、右側下拉選變體。
- **實作指引**：收斂同族群重複按鈕（如「匯出 CSV／JSON」），左側點按即預設動作、右側箭頭展開其餘選項。
- **易混淆**：`button-hierarchy`、`popover-vs-tooltip`

## 80. Breadcrumb / 麵包屑導航 [Layout & UI]
- **ID**: `breadcrumb` | **症狀**: `no-hierarchy`, `hard-to-name`
- **定義**：於深層子頁面頂部顯示可點擊的層級路徑，讓使用者清楚目前位置並一鍵退回上層。
- **實作指引**：上層路徑採弱化文字且可點擊，末段當前頁面改為主文字字重且不可點擊。
- **易混淆**：`tabs-vs-segmented`、`sticky-header`

## 81. Step Indicator / 步驟條 [Layout & UI]
- **ID**: `step-indicator` | **症狀**: `no-hierarchy`, `ai-ui`
- **定義**：以已完成、進行中、待辦三種清楚狀態串聯多步驟流程，避免使用者迷失進度。
- **實作指引**：已完成步驟以克制對勾退讓，當前步驟以強調色高亮聚焦，未開始步驟以淡灰細框弱化。
- **易混淆**：`breadcrumb`、`tabs-vs-segmented`

## 82. Selection Card / 選項卡片 [Layout & UI]
- **ID**: `selection-card` | **症狀**: `no-hierarchy`, `hard-to-name`, `ai-ui`
- **定義**：將附帶說明或方案價格的單選項做成整卡可點擊熱區，並以淺強調底標記選中態。
- **實作指引**：整張卡片綁定點擊選取，選中項套用同色淺底與清晰描邊，未選項維持一般表面細邊。
- **易混淆**：`switch-vs-checkbox`、`nested-cards`

## 83. OTP Input / 分格驗證碼 [Layout & UI]
- **ID**: `otp-input` | **症狀**: `cramped`, `hard-to-name`, `ai-ui`
- **定義**：將 6 位數驗證碼拆分為分組獨立字格（如 3+3），並高亮當前輸入格。
- **實作指引**：提供等寬獨立字格，支援自動跳下一格、Backspace 退格與整串貼上自動拆分填入。
- **易混淆**：`input-affix`、`tabular-numbers`

## 84. Inline Edit / 就地編輯 [Layout & UI]
- **ID**: `inline-edit` | **症狀**: `cramped`, `muddy`, `hard-to-name`
- **定義**：可修改的標題或欄位平時呈現為乾淨純文字，點擊時才在原地切換為輸入框編輯。
- **實作指引**：移除常駐硬邊框輸入框與外掛儲存鈕，點擊聚焦編輯、按 `Enter` 或失焦自動儲存、`Esc` 還原。
- **易混淆**：`input-affix`、`progressive-disclosure`

## 85. Secret Field / 密鑰脫敏框 [Layout & UI]
- **ID**: `secret-field` | **症狀**: `muddy`, `hard-to-name`
- **定義**：以等寬字體遮罩隱藏 API Key 或 Token 中段，並將顯示切換與複製圖示整合進框內右側。
- **實作指引**：預設僅露前綴與末幾碼（中段以圓點遮罩），框內右側配置「顯示／隱藏」與「一鍵複製」微按鈕。
- **易混淆**：`input-affix`、`middle-truncation`

## 86. Range Slider / 區間滑塊 [Layout & UI]
- **ID**: `range-slider` | **症狀**: `hard-to-name`, `no-hierarchy`
- **定義**：以雙滑柄夾出高亮有效區段，並清楚標示即時等寬區間數值與上下限刻度。
- **實作指引**：軌道與選中區段拉開對比，上方即時顯示格式化數值（`tabular-nums`），下方標註最小與最大邊界。
- **易混淆**：`input-affix`、`tabs-vs-segmented`

## 87. Dropzone / 檔案投放區 [Layout & UI]
- **ID**: `dropzone` | **症狀**: `hard-to-name`, `cramped`
- **定義**：以居中虛線投放區域取代原生選檔按鈕，同時說明支援拖放、檔案格式與大小上限。
- **實作指引**：外框採極細虛線與明確拖入高亮態，內部居中顯示上傳圖示、引導文案與格式／容量限制。
- **易混淆**：`empty-state`、`input-affix`

## 88. Split Pane / 分欄拖曳條 [Layout & UI]
- **ID**: `split-pane` | **症狀**: `hard-to-name`, `muddy`
- **定義**：可調寬度的左右／上下分欄平時只呈現 1px 細線，懸停於隱形熱區時才浮現拖曳微柄。
- **實作指引**：在 1px 分隔線周圍保留約 12–14px 隱形抓握熱區，懸停或拖曳時顯示居中微柄並即時更新寬度。
- **易混淆**：`hairline-border`、`bento-grid`

## 89. Character Counter / 字數限制提示 [Layout & UI]
- **ID**: `character-counter` | **症狀**: `hard-to-name`, `no-hierarchy`
- **定義**：在限字輸入框內即時顯示剩餘字數，超限時轉警示色並精準標記超出的尾部字元。
- **實作指引**：輸入框右下角放置等寬字數計數器（可配微進度環），超過上限顯示負數並柔和高亮溢出字段。
- **易混淆**：`inline-validation`、`input-affix`
