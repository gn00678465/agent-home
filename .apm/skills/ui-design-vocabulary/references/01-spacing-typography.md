# Spacing (#1–10) & Typography (#11–22)

> 整理為繁體中文原創 UI 工程規格（色票、圓角與間距數值一律繼承專案 `DESIGN.md`）。概念分類參考：https://topinspo.design/vocabulary

## 1. Padding / 內邊距 [Spacing]
- **ID**: `padding` | **症狀**: `cramped`
- **定義**：容器邊界與內部內容之間的緩衝距離，避免文字或按鈕貼邊。
- **實作指引**：放大容器四邊內邊距（依專案間距刻度），同時保持內部相鄰元素的 `gap` 不變。
- **易混淆**：`gap`、`line-height`

## 2. Gap / 條目間距 [Spacing]
- **ID**: `gap` | **症狀**: `cramped`
- **定義**：列表、工具列或網格內，同層相鄰元素之間的均勻間距。
- **實作指引**：以 CSS `gap` 統一水平與垂直間距，避免在子元素上混寫不對稱 `margin`。
- **易混淆**：`padding`、`proximity`

## 3. Line Height / 行高 [Spacing]
- **ID**: `line-height` | **症狀**: `cramped`
- **定義**：同一段落內相鄰文字行之間的垂直距離，直接影響長文閱讀疲勞度。
- **實作指引**：內文與說明段落採用寬鬆行高（約 `1.6–1.7`），大標題則維持緊湊（約 `1.15–1.25`）。
- **易混淆**：`gap`、`padding`

## 4. Proximity / 親密性 [Spacing]
- **ID**: `proximity` | **症狀**: `cramped`, `no-hierarchy`
- **定義**：視覺距離越近的元素會被視為同一組，用間距落差建立清楚歸屬。
- **實作指引**：標籤緊貼對應輸入欄（較小間距），不同欄位群組之間拉開至少 2–3 倍間距，避免標籤懸在兩欄中間。
- **易混淆**：`gap`、`whitespace`

## 5. Whitespace / 留白 [Spacing]
- **ID**: `whitespace` | **症狀**: `cramped`, `no-hierarchy`
- **定義**：刻意保留的空白區域，用來突顯核心視覺焦點而非塞滿版面。
- **實作指引**：依區塊層級拉開導覽、主標題、副標與主按鈕的縱向呼吸空間，不靠額外框線硬隔。
- **易混淆**：`padding`、`proximity`

## 6. Divider vs. Space / 分割線與留白 [Spacing]
- **ID**: `divider-vs-space` | **症狀**: `muddy`, `no-hierarchy`
- **定義**：優先用留白區分群組，僅在跨大類或留白不足以辨識時才加極淡細線。
- **實作指引**：移除同質列表行之間多餘的粗框線，組內靠間距分開，僅在跨群組邊界保留一條專案定義的極細分隔線。
- **易混淆**：`hairline-border`、`proximity`

## 7. Key-Value Alignment / 鍵值對齊 [Spacing]
- **ID**: `key-value-alignment` | **症狀**: `cramped`, `no-hierarchy`, `ai-ui`
- **定義**：將標籤與數值拆成固定兩欄縱向對齊，取代用冒號緊貼混排的閱讀雜訊。
- **實作指引**：詳情頁與屬性表改為兩欄 Grid，左側固定寬度放弱化標籤（省略冒號），右側數值齊頭對齊同一縱軸。
- **易混淆**：`tabular-numbers`、`proximity`

## 8. Bottom-Aligned CTA / 卡片底對齊 [Spacing]
- **ID**: `bottom-aligned-cta` | **症狀**: `cramped`, `no-hierarchy`
- **定義**：並排卡片文案長短不一，將底部金額或操作按鈕鎖齊在同一條水平基準線。
- **實作指引**：並排卡片設為等高縱向 Flex（`flex-col`），底部按鈕或操作列加上 `mt-auto` 吸收高度差。
- **易混淆**：`gap`、`baseline-alignment`

## 9. Hanging Indent / 列表懸掛對齊 [Spacing]
- **ID**: `hanging-indent` | **症狀**: `cramped`, `no-hierarchy`
- **定義**：將清單圖示或序號固定在左側溝槽，讓折行後的第二行文字與首行左緣齊平。
- **實作指引**：清單項目改為左右兩欄 Flex，左側固定寬度放圓點／圖示，右側文字自然折行不繞回圖示下方。
- **易混淆**：`key-value-alignment`、`line-height`

## 10. Proportional Inputs / 按內容配框寬 [Spacing]
- **ID**: `proportional-inputs` | **症狀**: `cramped`, `no-hierarchy`
- **定義**：依預期輸入字數決定表單欄位寬度，讓短欄位（如郵遞區號、國碼、簡碼）同行並排而不一律拉滿整行。
- **實作指引**：以 Grid 欄寬比例配合欄位預期長度（如短欄位併排於同一列），避免每個輸入框都無差別撐滿 100% 寬度。
- **易混淆**：`proximity`、`key-value-alignment`

## 11. Hierarchy / 視覺層級 [Typography]
- **ID**: `hierarchy` | **症狀**: `no-hierarchy`
- **定義**：透過字級、字重與灰階對比排出明確的第一、第二、第三閱讀順序。
- **實作指引**：核心數值或標題使用最高對比與字重，次要欄位標籤退至中灰，時間戳與輔助說明再降一階（全數取自 `DESIGN.md`）。
- **易混淆**：`font-weight`、`muted-text`

## 12. Font Weight / 字重 [Typography]
- **ID**: `font-weight` | **症狀**: `no-hierarchy`, `cramped`
- **定義**：字體筆畫粗細；在空間受限的密集介面中，加粗比放大字級更穩重。
- **實作指引**：列表標題維持原本字級，改以半粗字重（`font-semibold`）區分層級，避免撐高行距。
- **易混淆**：`hierarchy`、`tracking`

## 13. Tracking / 字距 [Typography]
- **ID**: `tracking` | **症狀**: `muddy`
- **定義**：字元間的整體間距；超大展示標題微收，極小全大寫標籤適度放寬。
- **實作指引**：主展示標題微調負字距（如 `-0.03em`），小號大寫 eyebrow 標籤加正字距（如 `+0.08em`），內文維持預設。
- **易混淆**：`font-weight`、`line-height`

## 14. Tabular Numbers / 等寬數字 [Typography]
- **ID**: `tabular-numbers` | **症狀**: `muddy`
- **定義**：強制每個數字佔用相同寬度，確保金額與計數欄上下對齊且數值變動時不左右抖動。
- **實作指引**：對表格金額、數量、計時器與 KPI 加上 `font-variant-numeric: tabular-nums`，數值欄一律靠右對齊。金額沿用專案的地區格式、千分位與精度。若尚無格式規範，使用 `Intl.NumberFormat` 分組並保留原有精度。
- **易混淆**：`tracking`、`line-clamp`

## 15. Text Balance / 標題平衡斷行 [Typography]
- **ID**: `text-balance` | **症狀**: `muddy`
- **定義**：讓多行短標題自動分配接近的行長，避免最後一行孤零零剩下單一字詞。
- **實作指引**：對卡片與頁面短標題套用 `text-wrap: balance`。
- **易混淆**：`line-clamp`、`tracking`

## 16. Line Clamp / 多行截斷 [Typography]
- **ID**: `line-clamp` | **症狀**: `cramped`, `muddy`
- **定義**：限制簡介文字最多顯示固定行數，超出部分自動以省略號收尾。
- **實作指引**：對網格卡片摘要套用 `line-clamp-2`（或 `line-clamp-3`），確保同排卡片高度一致。
- **易混淆**：`text-balance`、`line-height`

## 17. Baseline Alignment / 基線對齊 [Typography]
- **ID**: `baseline-alignment` | **症狀**: `muddy`, `no-hierarchy`
- **定義**：大小字混排（如大金額配小單位）時對齊共同文字基線，避免小字懸浮在半空。
- **實作指引**：將混排容器從 `items-center` 改為 `items-baseline`，讓數值與單位穩落同一閱讀線。
- **易混淆**：`optical-alignment`、`tabular-numbers`

## 18. Shortcut Hint / 快捷鍵徽標 [Typography]
- **ID**: `shortcut-hint` | **症狀**: `no-hierarchy`, `muddy`
- **定義**：將選單快捷鍵從文字括號抽離，於行尾右對齊呈現為精巧等寬鍵帽。
- **實作指引**：以 `<kbd>` 搭配等寬字體、弱化文字色與極細描邊置於選單列右側，保持左欄指令乾淨易掃。
- **易混淆**：`command-palette`、`muted-text`

## 19. Middle Truncation / 中間截斷 [Typography]
- **ID**: `middle-truncation` | **症狀**: `cramped`, `no-hierarchy`
- **定義**：長檔名、路徑或雜湊值從中間省略，同時保留前綴辨識字與尾部副檔名／版本號。
- **實作指引**：將超長檔名拆分為開頭與結尾兩段，中間以 `…` 省略，避免尾端關鍵資訊被截斷。
- **易混淆**：`line-clamp`、`tabular-numbers`

## 20. Inline Code / 行內程式碼 [Typography]
- **ID**: `inline-code` | **症狀**: `no-hierarchy`, `hard-to-name`
- **定義**：在一般說明文字中，以淺底等寬小塊標示指令、檔名或識別符。
- **實作指引**：為 `<code>` 加上等寬字體、專案定義的次級表面淺底與極細描邊，與周圍內文拉開區隔。
- **易混淆**：`shortcut-hint`、`font-weight`

## 21. Relative Time / 相對時間 [Typography]
- **ID**: `relative-time` | **症狀**: `cramped`, `no-hierarchy`
- **定義**：動態與日誌列優先顯示易掃讀的相對時間（如「3 分鐘前」），完整時刻改在懸停時顯示。
- **實作指引**：主畫面顯示精簡相對時間，並透過 `title` 或 Tooltip 在懸停時提供完整 ISO／本地時間戳。
- **易混淆**：`tabular-numbers`、`muted-text`

## 22. Digit Grouping / 長數字分段 [Typography]
- **ID**: `digit-grouping` | **症狀**: `cramped`, `muddy`
- **定義**：將長串帳號、卡號或流水編號每 4 位分為一組，降低人工核對時看錯位數的疲勞感。
- **實作指引**：對唯讀長編碼套用等寬字體與 `tabular-nums`，視覺上按每 4 碼留空分段（複製時仍可保留原始連續字串）。
- **易混淆**：`tabular-numbers`、`otp-input`
