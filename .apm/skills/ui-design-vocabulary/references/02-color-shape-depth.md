# Color (#23–30), Shape (#31–42) & Depth (#43–51)

> 整理為繁體中文原創 UI 工程規格（色票、圓角與陰影一律繼承專案 `DESIGN.md`）。概念分類參考：https://topinspo.design/vocabulary

## 23. Accent / 強調色 [Color]
- **ID**: `accent` | **症狀**: `no-hierarchy`, `muddy`
- **定義**：將高識別度的強調色集中在畫面上唯一最重要的主要操作。
- **實作指引**：同區域內僅主按鈕套用專案強調色，篩選、匯出等次要操作全部退為中性表面與細描邊。
- **易混淆**：`semantic-color`、`contrast`

## 24. Contrast / 對比度 [Color]
- **ID**: `contrast` | **症狀**: `muddy`
- **定義**：前景文字與背景色之間的可讀性比值，屬於無障礙底線。
- **實作指引**：確保內文與次要說明對背景皆達到 WCAG AA（≥ 4.5:1），大標題與圖形達 ≥ 3:1。
- **易混淆**：`muted-text`、`accent`

## 25. Muted Text / 弱化文字 [Color]
- **ID**: `muted-text` | **症狀**: `no-hierarchy`, `muddy`
- **定義**：降低表頭、時間戳與輔助說明的視覺權重，讓核心資料內容先跳出來。
- **實作指引**：使用 `DESIGN.md` 定義的次要／弱化灰階文字 token，同時守住可讀對比度門檻。
- **易混淆**：`contrast`、`hierarchy`

## 26. Semantic Color / 語義色 [Color]
- **ID**: `semantic-color` | **症狀**: `no-hierarchy`
- **定義**：依系統狀態賦予約定色相（成功綠、警告琥珀、錯誤紅），其餘非狀態元素維持中性。
- **實作指引**：僅於狀態標籤、告警條與校驗訊息套用專案語義色 token，不把語義色拿來當一般裝飾。
- **易混淆**：`accent`、`contrast`

## 27. Tint & Shade / 同色明暗階 [Color]
- **ID**: `tint-and-shade` | **症狀**: `muddy`, `no-hierarchy`
- **定義**：以同色相的淺淡底色搭配深色文字與極淡描邊，取代刺眼的高飽和實心色塊。
- **實作指引**：狀態膠囊、提示橫幅與選中標籤改採低飽和淺底（約 8–12% 透明）＋同色深字，柔和且清晰。
- **易混淆**：`accent`、`semantic-color`

## 28. Disabled State / 禁用態 [Color]
- **ID**: `disabled-state` | **症狀**: `muddy`, `no-hierarchy`
- **定義**：將不可操作控制項壓平為無陰影的啞光弱化表面，明確傳達目前不可點擊。
- **實作指引**：避免只對深色實心按鈕降 `opacity`；改為專案定義的禁用淺底、弱化文字並移除投影與 hover 回饋。
- **易混淆**：`muted-text`、`button-hierarchy`

## 29. Destructive Action / 危險操作 [Color]
- **ID**: `destructive-action` | **症狀**: `no-hierarchy`, `ai-ui`
- **定義**：將刪除、撤銷等不可逆項目與一般操作隔離，並以克制警示紅標記防誤觸。
- **實作指引**：選單中的危險操作置於最底部，上方加極細分隔線與留白，文字與圖示套用專案錯誤語義色。
- **易混淆**：`semantic-color`、`button-hierarchy`

## 30. Status Dot / 狀態指示點 [Color]
- **ID**: `status-dot` | **症狀**: `muddy`, `no-hierarchy`
- **定義**：在密集表格或清單中，以 6px 語義圓點搭配中性文字取代滿屏彩色膠囊。
- **實作指引**：每列狀態改用統一大小語義圓點配一般內文字色，降低視覺噪音並突顯主欄位內容。
- **易混淆**：`semantic-color`、`tint-and-shade`

## 31. Border Radius / 圓角 [Shape]
- **ID**: `border-radius` | **症狀**: `muddy`
- **定義**：統一全站容器、輸入框與按鈕的圓角尺度，讓介面呈現克制且一致的輪廓。
- **實作指引**：嚴格套用專案 `DESIGN.md` 的圓角階梯（外層容器 ≥ 內層控制項），消除混雜的大膠囊與過大圓角。
- **易混淆**：`concentric-radius`、`nested-cards`

## 32. Concentric Radius / 同心圓角 [Shape]
- **ID**: `concentric-radius` | **症狀**: `muddy`
- **定義**：嵌套元件的內層圓角應等於外層圓角減去兩者內邊距，確保四角間隙均勻。
- **實作指引**：依 `innerRadius = max(0, outerRadius - padding)` 計算卡片內縮圖或內框圓角，不直接複製相同圓角值。
- **易混淆**：`border-radius`、`padding`

## 33. Nested Cards / 卡片套娃 [Shape]
- **ID**: `nested-cards` | **症狀**: `muddy`, `cramped`
- **定義**：避免在卡片內層層嵌套多餘邊框與陰影，導致畫面擁擠且視覺沉重。
- **實作指引**：壓平為單層外框，移除內層多餘卡片邊框與陰影，改用留白或單條極淡細線分隔區塊。
- **易混淆**：`hairline-border`、`divider-vs-space`

## 34. Hairline Border / 極細描邊 [Shape]
- **ID**: `hairline-border` | **症狀**: `muddy`
- **定義**：以低對比極細邊框輕巧勾勒容器輪廓，取代厚重深灰邊線。
- **實作指引**：將粗重邊框替換為專案 `DESIGN.md` 的低對比細描邊 token，無需額外堆疊陰影。
- **易混淆**：`layered-shadow`、`divider-vs-space`

## 35. Optical Alignment / 視覺對齊 [Shape]
- **ID**: `optical-alignment` | **症狀**: `muddy`
- **定義**：針對非對稱圖形（如播放三角形）微調位移，使視覺重心而非幾何外框落在中心。
- **實作指引**：對視覺偏重的圖示依方向微調 1–2px 偏移，確保在圓形或方形按鈕中看起來真正置中。
- **易混淆**：`concentric-radius`、`padding`

## 36. Avatar Stack / 疊加頭像組 [Shape]
- **ID**: `avatar-stack` | **症狀**: `cramped`, `hard-to-name`
- **定義**：多名協作者頭像採負間距重疊並加底色切割外環，末尾以 `+N` 收斂節省橫向空間。
- **實作指引**：頭像群組設負水平間距，每顆加與背景同色的 2px 外環防粘連，超出上限以精簡計數膠囊收尾。
- **易混淆**：`gap`、`border-radius`

## 37. Icon Container / 圖示容器 [Shape]
- **ID**: `icon-container` | **症狀**: `muddy`, `no-hierarchy`
- **定義**：將外型輪廓不一的圖示放進統一尺寸的淺底圓角方格，讓列表左緣齊整穩重。
- **實作指引**：清單項目左側建立固定寬高（如 28–32px）淺色底托並繼承專案圓角，內置圖示置中呈現。
- **易混淆**：`optical-alignment`、`avatar-stack`

## 38. Badge Counter / 數字角標 [Shape]
- **ID**: `badge-counter` | **症狀**: `cramped`, `muddy`
- **定義**：側欄與分頁數字角標採用等寬自適應膠囊，超過 99 顯示 `99+`，為 0 時直接隱藏。
- **實作指引**：角標開啟 `tabular-nums` 與最小寬度定高設定，次要計數使用中性淺底，零值不渲染元素。
- **易混淆**：`tabular-numbers`、`avatar-stack`

## 39. Aspect Ratio / 畫幅比例 [Shape]
- **ID**: `aspect-ratio` | **症狀**: `cramped`, `muddy`
- **定義**：鎖定媒體容器長寬比並採居中裁切，防止圖片拉扯變形與網格高低不齊。
- **實作指引**：對卡片圖片外框套用統一 `aspect-ratio`（如 `16/9` 或 `4/3`）搭配 `object-cover`。
- **易混淆**：`line-clamp`、`border-radius`

## 40. Segmented Bar / 分段占比條 [Shape]
- **ID**: `segmented-bar` | **症狀**: `cramped`, `no-hierarchy`
- **定義**：將多項分類占比整合進單條細長分段條，以極小間隙區隔並配一行精簡圖例。
- **實作指引**：取代多條獨立進度條，改為單行 Flex 分段軌道（段間留 2px 縫隙）搭配底部精簡圖例與等寬數值。
- **易混淆**：`step-indicator`、`status-dot`

## 41. Sparkline / 迷你趨勢線 [Shape]
- **ID**: `sparkline` | **症狀**: `cramped`, `no-hierarchy`
- **定義**：在小型 KPI 卡片內去除座標軸與網格線，只留單條簡潔曲線呈現走勢。
- **實作指引**：移除軸線、刻度與背景格線，僅保留細趨勢折線與末端當前點標記。
- **易混淆**：`segmented-bar`、`bento-grid`

## 42. Tag Overflow / 標籤折疊 +N [Shape]
- **ID**: `tag-overflow` | **症狀**: `cramped`, `no-hierarchy`
- **定義**：將列表行內過多的標籤限制在單行顯示，超出上限折疊為精簡 `+N` 膠囊避免撐高行距。
- **實作指引**：每列僅顯示前 2 個主要標籤，其餘收進中性淺底的 `+N` 膠囊，於懸停或點擊時預覽完整標籤清單。
- **易混淆**：`avatar-stack`、`badge-counter`

## 43. Layered Shadow / 多層陰影 [Depth]
- **ID**: `layered-shadow` | **症狀**: `muddy`
- **定義**：疊加多層低透明度投影，讓浮起元素顯得通透柔和而不發髒。
- **實作指引**：以專案定義的多層柔陰影搭配極細描邊取代單層重黑投影。
- **易混淆**：`hairline-border`、`scrim`

## 44. Scrim / 遮罩層 [Depth]
- **ID**: `scrim` | **症狀**: `muddy`, `no-hierarchy`
- **定義**：在彈窗後方鋪設半透明深色遮罩，壓暗背景並引導視線聚焦於前景對話框。
- **實作指引**：開啟 Modal 時背景加克制半透明深色遮罩（可選微幅 `backdrop-blur`），點擊遮罩或 `Esc` 可關閉。
- **易混淆**：`layered-shadow`、`modal-vs-drawer`

## 45. Edge Fade / 邊緣漸隱 [Depth]
- **ID**: `edge-fade` | **症狀**: `cramped`, `muddy`
- **定義**：於橫向或縱向捲動容器邊緣加漸隱遮罩，柔化截斷並暗示尚有更多內容。
- **實作指引**：對可捲動標籤列邊緣套用 CSS `mask-image` 線性漸層淡出，避免文字在框邊被硬切。
- **易混淆**：`line-clamp`、`scrim`

## 46. Sticky Header / 吸頂表頭 [Depth]
- **ID**: `sticky-header` | **症狀**: `muddy`, `hard-to-name`
- **定義**：表格或清單向下捲動時固定頂欄，浮出極細底邊與輕微下投影穩穩壓住內容。
- **實作指引**：表頭設 `position: sticky; top: 0` 與不透明表面背景，捲動後顯示細底邊線防文字重疊。
- **易混淆**：`layered-shadow`、`edge-fade`

## 47. Floating Bar / 懸浮操作欄 [Depth]
- **ID**: `floating-bar` | **症狀**: `cramped`, `hard-to-name`
- **定義**：多選清單項目時在底部浮出情境操作條，避免在頂部工具列常駐一堆批量按鈕。
- **實作指引**：有勾選項目時於視窗底部居中浮出高對比操作膠囊（顯示已選數量、主要批量動作與取消選擇）。
- **易混淆**：`sticky-header`、`layered-shadow`

## 48. Card Stack / 層疊堆疊 [Depth]
- **ID**: `card-stack` | **症狀**: `cramped`, `muddy`
- **定義**：將多條排隊通知或卡片逐級微縮收疊在後方，節省版面並建立前後景深。
- **實作指引**：限制前景只展開最新 1 張，後方 2 張遞減縮放並微露邊緣，點擊或懸停時展開全部。
- **易混淆**：`layered-shadow`、`floating-bar`

## 49. Drag Lift / 拖拽浮起 [Depth]
- **ID**: `drag-lift` | **症狀**: `muddy`, `stiff`
- **定義**：拖曳排序時將抓起的項目微放大並浮起投影，原位顯示虛線凹槽提示落點。
- **實作指引**：拖曳中給予微幅縮放與浮起陰影，原位置改為虛線佔位框，其餘相鄰項目輕微退讓。
- **易混淆**：`layered-shadow`、`card-stack`

## 50. Sticky Column / 凍結欄位 [Depth]
- **ID**: `sticky-column` | **症狀**: `no-hierarchy`, `hard-to-name`
- **定義**：寬表格橫向捲動時固定首欄識別名稱（或最右操作欄），並於捲動邊界顯示細縫投影。
- **實作指引**：目標欄設 `position: sticky`（`left: 0` 或 `right: 0`）配不透明底色與邊界細線陰影。
- **易混淆**：`sticky-header`、`edge-fade`

## 51. Viewport Flip / 浮層貼邊翻轉 [Depth]
- **ID**: `viewport-flip` | **症狀**: `cramped`, `hard-to-name`
- **定義**：下拉選單或浮層偵測視窗／容器邊界，靠近邊緣時自動向內翻轉對齊，防止選單被裁切。
- **實作指引**：為浮層啟用碰撞偵測（如 Floating UI `flip`／`shift` 或邊界計算），空間不足時自動切至對側並緊貼觸發按鈕。
- **易混淆**：`origin-aware-motion`、`popover-vs-tooltip`
