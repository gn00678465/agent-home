# Motion (#48–60)

> 整理為繁體中文原創 UI 工程規格（動態一律尊重 `prefers-reduced-motion` 並繼承專案 `DESIGN.md` 動效節奏）。概念分類參考：https://topinspo.design/vocabulary

## 48. Easing / 緩動曲線 [Motion]
- **ID**: `easing` | **症狀**: `stiff`
- **定義**：控制過渡速度變化，進場元素快起步、慢收尾，取代生硬的等速移動。
- **實作指引**：進場與展開動畫改用指數型 `ease-out` 曲線（約 `200–250ms`），避免使用 `linear`。
- **易混淆**：`shared-element`、`spring`

## 49. Directional Motion / 方向過渡 [Motion]
- **ID**: `directional-motion` | **症狀**: `stiff`
- **定義**：依導覽層級方向滑動切換——進入子層自右推入、返回上層向右退回。
- **實作指引**：多層檢視切換以水平位移對應前進與返回方向，取代無方向性的原地淡入淡出。
- **易混淆**：`shared-element`、`easing`

## 50. Spring / 彈簧動效 [Motion]
- **ID**: `spring` | **症狀**: `stiff`
- **定義**：以物理彈性曲線驅動滑塊或指示條位移，帶來自然靈活的落位手感。
- **實作指引**：分段器底塊或輕量切換採用高阻尼微回彈彈簧曲線，避免過度晃動干擾操作。
- **易混淆**：`easing`、`press-state`

## 51. Stagger / 錯峰出場 [Motion]
- **ID**: `stagger` | **症狀**: `stiff`
- **定義**：讓清單或網格項目依次錯開數十毫秒進場，營造有節奏的視覺層次。
- **實作指引**：每個子項遞增約 `30–50ms` 延遲（總延遲設上限，避免長清單等太久）。
- **易混淆**：`spring`、`easing`

## 52. Press State / 按壓回饋 [Motion]
- **ID**: `press-state` | **症狀**: `stiff`
- **定義**：在滑鼠按下或觸控瞬間給予微幅縮放與色階變化，即時確認點擊已觸發。
- **實作指引**：對主要按鈕加上 `:active` 微縮（約 `scale(0.97)`）與快速回彈過渡。
- **易混淆**：`spring`、`directional-motion`

## 53. Shared Element / 共享元素過渡 [Motion]
- **ID**: `shared-element` | **症狀**: `stiff`
- **定義**：同一個縮圖或卡片在切換至詳情視圖時平滑放大銜接，保持空間連續性。
- **實作指引**：透過 View Transitions API 或佈局動畫讓來源縮圖直接延展為詳情主圖，不硬切跳頁。
- **易混淆**：`easing`、`modal-vs-drawer`

## 54. Origin-Aware Motion / 原點縮放 [Motion]
- **ID**: `origin-aware-motion` | **症狀**: `stiff`
- **定義**：下拉選單或浮層自觸發按鈕的對應角落展開，建立明確的因果連結。
- **實作指引**：將浮層 `transform-origin` 對齊觸發按鈕方向，配合微幅縮放（如 `0.94 -> 1`）與位移展開。
- **易混淆**：`shared-element`、`directional-motion`

## 55. Hover Reveal / 懸停顯現 [Motion]
- **ID**: `hover-reveal` | **症狀**: `cramped`, `stiff`
- **定義**：列表每行的次要操作圖示平時隱藏，僅於滑鼠懸停或鍵盤聚焦該行時平滑顯現。
- **實作指引**：操作區預設 `opacity-0`，於父層 `group-hover` 與 `group-focus-within` 時轉為可見（觸控裝置維持可見）。
- **易混淆**：`press-state`、`progressive-disclosure`

## 56. Loading Button / 載入態按鈕 [Motion]
- **ID**: `loading-button` | **症狀**: `stiff`, `cramped`
- **定義**：非同步送出時鎖定按鈕原寬度並原地切換載入圖示，避免相鄰按鈕被擠動跳位。
- **實作指引**：按鈕保持原文字佔位（`invisible`）並將 Spinner 絕對置中，同時設 `disabled` 與 `aria-busy="true"`。
- **易混淆**：`press-state`、`skeleton`

## 57. Exit Motion / 退場動效 [Motion]
- **ID**: `exit-motion` | **症狀**: `stiff`, `ai-ui`
- **定義**：刪除或關閉項目時先輕滑淡出，再讓下方鄰項平順補位，消除突兀閃跳。
- **實作指引**：移除項目先執行短暫淡出與收合高度，再讓其餘列平順上移。
- **易混淆**：`stagger`、`undo-toast`

## 58. Scroll Snap / 滾動吸附 [Motion]
- **ID**: `scroll-snap` | **症狀**: `stiff`, `muddy`, `ai-ui`
- **定義**：橫向卡片軌道滑動放手後自動磁吸對齊完整卡片，避免停在切半的位置。
- **實作指引**：外層容器加 `scroll-snap-type: x mandatory`，每張卡片設 `scroll-snap-align: start` 或 `center`。
- **易混淆**：`edge-fade`、`spring`

## 59. Number Ticker / 數字滾動 [Motion]
- **ID**: `number-ticker` | **症狀**: `stiff`
- **定義**：即時數值更新時固定未變動的位數，僅讓改變的等寬數字沿垂直遮罩順滑滾入。
- **實作指引**：搭配 `tabular-nums` 與定高 `overflow: hidden` 遮罩，只針對變化位數做垂直位移過渡。
- **易混淆**：`tabular-numbers`、`stagger`

## 60. Hold to Confirm / 長按確認 [Motion]
- **ID**: `hold-to-confirm` | **症狀**: `stiff`, `hard-to-name`
- **定義**：高風險按鈕改以持續按住填滿進度條才觸發，中途放手即取消，防誤觸又不需額外彈窗。
- **實作指引**：實作約 1 秒按住填滿的水平進度背景與文字反白，並保留鍵盤 `Space`/`Enter` 長按支援。
- **易混淆**：`destructive-action`、`press-state`
