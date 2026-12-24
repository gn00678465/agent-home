---
# 色碼、字型與尺寸都是範例，全部換成專案自己的值。
name: "<專案名稱>"
description: "<一句話視覺定調>"
colors:
  canvas: "#FBF7ED"
  surface: "#FFFFFF"
  primary: "#1D4ED8"
  text-primary: "#1E293B"
  text-muted: "#64748B"
  border-subtle: "#E2E8F0"
  danger: "#DC2626"
typography:
  display:
    fontFamily: "Fraunces"
    fontSize: "clamp(28px, 3vw, 40px)"
    fontWeight: 600
    lineHeight: 1.15
  body:
    fontFamily: "Source Sans 3"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.6
  mono:
    fontFamily: "Fira Code"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.5
rounded:
  control: "6px"
  card: "8px"
  pill: "9999px"
spacing:
  unit: "4px"
  group-inner: "8px"
  group-outer: "24px"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.surface}"
    rounded: "{rounded.control}"
    height: "36px"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text-primary}"
    rounded: "{rounded.control}"
    height: "36px"
---

# <專案名稱>

## Overview
- **畫面錨點**：<一句話畫面定調，如：帳冊與鋼筆>
- **模式與階段**：`adapt`（`reproduce` | `adapt`）／`seed`（`seed` | `draft` | `verified`，改版必先更新此檔再改碼）
- **宿主平台**：`none`（`none` | `ios` | `android` | `shopify-polaris` | `<自訂>`）
- **衝突優先序**：資訊準確與操作可達 > 視覺層級 > 品牌特徵
- **未確認項目**：此檔不列待辦清單；尚未確認的狀態、頁面或素材記於該設計的 `feedback.md` 之 `## 未確認項目`。

## Layout
- **裝置寬度**：桌面 `1440px`／行動 `390px`（不適用填無）
- **間距節奏**：所有間距取 `spacing.unit` 倍數，且組內間距（`group-inner`）小於組間間距（`group-outer`）。

## Components
- **按鈕一致性**：同操作區主次按鈕維持 `height` 與 `rounded` 一致；刻意偏離時於此明列例外。

## Do's and Don'ts
僅寫專案級視覺特例（不重複 Impeccable 通用禁令）；互動規則（如刪除前須確認）屬於專案 `REVIEW.md`，不寫在此檔。
- **Do**：<專案視覺特例，如：主要強調色僅用於單一主 CTA，佔畫面面積不超過 10%>
- **Don't**：<專案視覺禁令，如：卡片區隔不使用陰影，改以 `border-subtle` 與背景色差呈現>
