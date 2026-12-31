---
name: superagent 監看網頁
description: 一眼看出成員在工作還是閒置。中性灰階，只有需要處理的事才有顏色。
colors:
  background: "oklch(1 0 0)"
  background-dark: "oklch(0.145 0 0)"
  sidebar: "oklch(0.985 0 0)"
  sidebar-dark: "oklch(0.175 0 0)"
  panel: "oklch(1 0 0)"
  panel-dark: "oklch(0.145 0 0)"
  fill: "oklch(0.97 0 0)"
  fill-dark: "oklch(0.205 0 0)"
  hover: "oklch(0.94 0 0)"
  hover-dark: "oklch(0.269 0 0)"
  border: "oklch(0.922 0 0)"
  border-dark: "oklch(1 0 0 / 10%)"
  text: "oklch(0.145 0 0)"
  text-dark: "oklch(0.985 0 0)"
  text-secondary: "oklch(0.371 0 0)"
  text-secondary-dark: "oklch(0.87 0 0)"
  muted: "oklch(0.52 0 0)"
  muted-dark: "oklch(0.708 0 0)"
  primary: "oklch(0.649 0.193 251.78)"
  link: "oklch(0.53 0.162 252.19)"
  link-dark: "oklch(0.764 0.126 249.46)"
  human: "oklch(0.5 0.22 295)"
  human-dark: "oklch(0.78 0.13 300)"
  error: "oklch(0.53 0.215 27.325)"
  error-dark: "oklch(0.704 0.191 22.216)"
  stopped: "oklch(0.5 0.12 60)"
  stopped-dark: "oklch(0.8 0.14 75)"
  standby: "oklch(0.48 0.08 190)"
  standby-dark: "oklch(0.8 0.1 190)"
  done: "oklch(0.48 0.13 150)"
  done-dark: "oklch(0.8 0.17 150)"
typography:
  hero:
    fontSize: "2rem"
    fontWeight: 600
    lineHeight: 1.4
    letterSpacing: "-0.01em"
  title:
    fontFamily: "Inter, Noto Sans CJK TC, Noto Sans TC, PingFang TC, Microsoft JhengHei, system-ui, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 600
    lineHeight: 1.4
    letterSpacing: "-0.01em"
  heading:
    fontSize: "1rem"
    fontWeight: 600
    lineHeight: 1.5
  body:
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.5
  message:
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.7
  caption:
    fontSize: "0.75rem"
    fontWeight: 400
    lineHeight: 1.5
  code:
    fontFamily: "Geist Mono, JetBrains Mono, ui-monospace, monospace"
    fontSize: "0.75rem"
rounded:
  xs: "4px"
  sm: "8px"
  md: "10px"
  lg: "12px"
  xl: "14px"
  2xl: "16px"
  full: "999px"
spacing:
  1: "4px"
  2: "8px"
  3: "12px"
  4: "16px"
  6: "24px"
  8: "32px"
  12: "48px"
components:
  nav-item:
    textColor: "{colors.text-secondary}"
    rounded: "{rounded.sm}"
    padding: "4px 8px"
    height: "32px"
  nav-item-current:
    backgroundColor: "{colors.hover}"
    textColor: "{colors.text}"
  frame:
    backgroundColor: "{colors.fill}"
    rounded: "{rounded.2xl}"
    padding: "4px"
  frame-panel:
    backgroundColor: "{colors.panel}"
    rounded: "{rounded.lg}"
  button:
    backgroundColor: "{colors.background}"
    rounded: "{rounded.md}"
    padding: "0 12px"
    height: "32px"
  status-badge:
    typography: "{typography.caption}"
    rounded: "{rounded.full}"
    padding: "0 8px"
    height: "20px"
  input:
    backgroundColor: "{colors.background}"
    rounded: "{rounded.md}"
    height: "32px"
---

# 監看網頁設計規範

## Overview

風格取自 [Calm UI](https://calmui.dev/)（MIT 授權）。Calm UI 的元件是 React 加 Tailwind，這裡只採用色票和元件規格，元件用 Solid 重寫。

畫面以中性灰階為底。成員正常工作時，畫面保持安靜。有人要處理的事情才加上色塊。

版面依兩個問題安排：誰在做事、有什麼要我處理。答案放最前面，其他的收合或縮成一列。

## Colors

淺色與深色跟隨系統設定。名稱結尾是 `-dark` 的為深色值。

| 用途 | 顏色 |
|---|---|
| 連結、工作中 | `link` |
| 焦點框、跳到的留言 | `primary` |
| 等人處理 | `human` |
| 異常 | `error` |
| 停下未回報 | `stopped` |
| 待命 | `standby` |
| 待合併、通過 | `done` |
| 未知、閒置 | `muted` |

- **色塊只給三種狀態**：等人處理、異常、停下未回報。底色是該狀態色 10%。其他狀態只有圓點。
- **狀態一定附文字**，不只靠顏色分辨。
- **軌道環和彗星保留 bloub 的彩色**，只在工作中出現。
- **成員頭像用灰色**，等人處理、異常、停下未回報時才換成該狀態色。靠身形和表情分辨是誰。角色寫在名稱旁邊。Coordinator 固定是雲朵，其他成員不用這個身形。
- **文字對比至少 4.5:1**。`muted` 和淺色的 `link` 比 Calm UI 深一點，因為原值在灰底上不到 4.5:1。
- **`primary` 不用在文字上**，它在白底的對比不足。文字用 `link`。
- **混色用 `oklab`**。用 `oklch` 混白，紫色會變成粉紅色。

## Typography

字級只有四種：20、16、14、12px。唯一例外是專案名稱，在頁面最上方時是 32px。

- 粗細用 400、500、600。標題與名稱用 600，連結、目前項目和狀態用 500。
- 數字用等寬數字（`tabular-nums`）。
- 留言行高 1.7，留言區最寬 800px。
- 字型依序使用系統已安裝的，不下載外部字型。

## Layout

間距以 4px 為單位，只用 4、8、12、16、24、32、48px。對齊邊框用的 1px 除外。

**親密性原則**：依功能關聯、資訊層級和操作順序分組。組內間距一定小於組間間距。

| 關係 | 間距 | 例子 |
|---|---|---|
| 同一項目內 | 4–8px | 圖示與名稱、作者與時間 |
| 框內每列的上下 | 8–12px | 清單 8px，成員 12px |
| 同一區的框之間 | 12px | Stage 與 Stage |
| 側欄的專案之間 | 16px | |
| 側欄的大區塊之間 | 24px | 狀態數量與專案清單 |
| 頁面區塊之間 | 32px | 調度、提問、Stage |
| 頁面底部 | 48px | |

- 有關聯的資訊放在一起。時間、編號緊接在作者後面，不放到畫面另一端。
- 同層級的元素用相同的間距、尺寸和對齊線。跨框的欄位寬度相同，狀態才能由上往下掃讀。
- 點擊範圍至少 24×24px，側欄項目高 32px。
- 內容區最寬 1120px。

| 寬度 | 側欄 | 內容左右內距 |
|---|---|---|
| 大於 1080px | 272px | 32px |
| 601–1080px | 224px | 24px |
| 600px 以下 | 移到上方，可展開 | 16px |

860px 以下，成員列改成上下排列，狀態留在名稱右側。

### 頁面順序

| 頁面 | 由上到下 |
|---|---|
| 跨專案總覽 | 各專案中有成員在做、等人處理或派工失敗的 Stage |
| 專案 | 調度、等待答覆、有成員或派工失敗的 Stage、待合併、閒置 |
| Stage | 目標、狀態與目前輪次、等待答覆、範圍與工作區、使用中、已關閉（有使用中成員時預設收合） |
| 成員 | 調度、使用中、已關閉（預設收合） |
| 留言板 | 搜尋與篩選、依 Stage 和輪次分組的留言 |

## Elevation & Depth

層次靠底色差異和 1px 外框表示。只有浮在內容上方的選單有陰影：`0 4px 12px`，黑色 10%。

## Shapes

| 圓角 | 用在 |
|---|---|
| 4px | 行內程式碼 |
| 8px | 側欄項目、選單項目、程式碼區塊 |
| 10px | 按鈕、輸入框、選單、留言 |
| 12px | 框內的面板 |
| 14px | 調度、空白狀態、已關閉的成員 |
| 16px | 框 |
| 999px | 狀態與留言類型標籤 |

內外兩層圓角同心：框是 16px，內距 4px，所以面板是 12px。

## Components

- **框（Frame）**：灰底外框，標題列在上，內容放在白色面板。一框只放一組：一個 Stage、使用中的成員，或一種狀態的 Stage。不用框區分輪次。框不放進另一個框。
- **成員列**：狀態、成員、正在做的事、模型、時間。列與列之間用 1px 線。
- **精簡列**：沒有成員在做的 Stage 只佔一列，依狀態收進同一框。
- **等待答覆**：紫色的框，底色是 `human` 10%。沒有提問就不顯示。
- **調度**：Coordinator 和 `watch` 並排，1px 外框。
- **留言**：不加框，用間距分開。等待答覆的留言底色是 `human` 8%，跳到的留言是 `primary` 8%。
- **側欄**：只負責導覽。最上面是各狀態的成員數量，下面是專案與 Stage。
- **專案標題列**：專案名稱與分頁一起固定在畫面上方。往下捲時，名稱由 32px 縮到 20px，下方內容不跳動。名稱太長時以「…」截斷。
- **分頁**：目前頁有 2px 底線。
- **留言板捲動**：搜尋列固定在分頁下方，600px 以下除外。留言在上緣 24px、下緣 48px 內淡出；那個方向沒有內容時不淡出。
- **焦點**：3px 外框，`primary` 50%。
- **頭像動作**：用 bloub 的動作表示狀態，見下表。每個動作之間回到原本的樣子，才認得出是誰。系統設定減少動態時，停在該狀態最好認的一格，專案名稱固定 20px。
- **動態**：滑過的顏色變化 150ms。資料更新時不加動畫，也不移動使用者正在看的內容。

| 狀態 | 頭像 |
|---|---|
| 工作中 | 隨機輪流 bloub 的動作：眨單眼、睜大眼、三個點、軌道環、碎開再聚合、彗星 |
| 待命 | 眨眼，視線緩慢飄移 |
| 等人處理 | 斜的驚嘆號，左右滑動（bloub 的 `alert`） |
| 異常 | 直的驚嘆號（bloub 的 `exclaim`） |
| 停下未回報 | 右上角冒出通知點（bloub 的 `notify`） |
| 未知 | 不動 |
| 已關閉 | 愛睏的表情加 zzz。bloub 沒有 zzz，這部分是自己畫的 |
| 留言板 | 留言是過去的紀錄，頭像不動 |

專案樹和選單的行為由 `@ui-sdk/solid` 提供，樣式照本文件。

## Do's and Don'ts

- 新增間距時，先判斷兩個元素是否同組，再從間距表選值。
- 需要區隔時，先加大間距。間距不夠清楚才加線。
- 不為了裝飾加顏色、陰影、漸層或圖示。
- 不用一樣的份量顯示全部 Stage。沒有人在做的縮成一列。
- 不把留言改成卡片。
- 不寫表外的間距、字級和圓角。
