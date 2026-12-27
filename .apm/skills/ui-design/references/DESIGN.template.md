---
# 以下皆為欄位結構佔位符，建立專案 DESIGN.md 時填入專案自己的色碼、字型與尺寸。
name: "<專案名稱>"
description: "<一句話視覺定調>"
colors:
  canvas: "<hex>"
  surface: "<hex>"
  primary: "<hex>"
  text-primary: "<hex>"
  text-muted: "<hex>"
  border-subtle: "<hex>"
  danger: "<hex>"
typography:
  display:
    fontFamily: "<display-font>"
    fontSize: "<size-or-clamp>"
    fontWeight: "<weight>"
    lineHeight: "<ratio>"
  body:
    fontFamily: "<body-font>"
    fontSize: "<size>"
    fontWeight: "<weight>"
    lineHeight: "<ratio>"
  mono:
    fontFamily: "<mono-font>"
    fontSize: "<size>"
    fontWeight: "<weight>"
    lineHeight: "<ratio>"
rounded:
  control: "<radius>"
  card: "<radius>"
  pill: "<radius>"
spacing:
  unit: "<base-unit>"
  group-inner: "<inner-spacing>"
  group-outer: "<outer-spacing>"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.surface}"
    rounded: "{rounded.control}"
    height: "<height>"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text-primary}"
    rounded: "{rounded.control}"
    height: "<height>"
---

# <專案名稱>

## Overview
- **畫面錨點**：<一句話畫面定調>
- **模式與階段**：`adapt`（`reproduce` | `adapt`）／`seed`（`seed` | `draft` | `verified`，改版必先更新此檔再改碼）
- **宿主平台**：`none`（`none` | `ios` | `android` | `shopify-polaris` | `<自訂>`）
- **衝突優先序**：資訊準確與操作可達 > 視覺層級 > 品牌特徵
- **未確認項目**：此檔不列待辦清單；尚未確認的狀態、頁面或素材記於該設計的 `feedback.md` 之 `## 未確認項目`。

## Layout
- **裝置寬度**：桌面 `<寬度>`／行動 `<寬度>`（不適用填無）
- **間距節奏**：所有間距取 `spacing.unit` 倍數，且組內間距（`group-inner`）小於組間間距（`group-outer`）。

## Components
- **按鈕一致性**：同操作區主次按鈕維持 `height` 與 `rounded` 一致；刻意偏離時於此明列例外。

## Do's and Don'ts
僅寫專案級視覺特例（不重複 Impeccable 通用禁令）；互動規則（如刪除前須確認）屬於專案 `REVIEW.md`，不寫在此檔。
- **Do**：<專案視覺特例，如：主要強調色僅用於單一主 CTA，佔畫面面積不超過 10%>
- **Don't**：<專案視覺禁令，如：卡片區隔不使用陰影，改以 `border-subtle` 與背景色差呈現>
