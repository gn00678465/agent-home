# Phase 0: Setup, Layering & Base Immutability

## Vault Checks (Run First)
- `.obsidian/core-plugins.json`: confirm `"canvas": true`.
- `.obsidian/community-plugins.json` & `.obsidian/plugins/`: confirm **installed and enabled**, and report any missing plugin:
  - **Advanced Canvas** (`advanced-canvas`): review toolbar menu (`assets/canvas-review.css` → `.obsidian/snippets/canvas-review.css`, keep one `value: null` option).
  - **Embed HTML (`mnaoumov`)** (`embed-html`): isolated iframe rendering via `![[...|WxH]]`. Never paste raw HTML into Markdown/Canvas nodes.
  - **Canvas Authoring** (`canvas-authoring`): child-card branching and borderless annotations.
- `.obsidian/appearance.json`: confirm `"canvas-review"` is in `enabledCssSnippets`.

## Controls (Share on First Board)
- **藍點**：拖曳到空白處 → `Add annotation` 建立便利貼。
- **綠點**：點一下長出子卡片；拖曳畫無箭頭關聯線。
- **審查按鈕**：選取卡片後切換採納／棄用／保留／批註貼，標完等 2 秒再通知 Agent。

## Layering, Previews & Immutability
- **Strict layers**: Separate `01-foundation` (`base-foundation.html` → `base-layout.html` → shared `base-topbar.html`, `base-sidebar.html`), `02-main`, `03-<detail>`, and optional downstream layers. Connect shared slots from `layout` using edge `label: "slot: <name>"`.
- **Live reference extraction**: When an interactive reference site or app exists, actually operate it in a browser and capture DOM, computed CSS, and screenshots of every interactive state (hover, dropdowns, popovers, modals, filters) before drafting `base`.
- **Overview previews**: Render a headless Chrome/Edge PNG into `UI-Review/previews/` and embed it in each `總覽.canvas` card with `狀態 / 畫布 / 內容 / 路由`. On Windows PowerShell, use `Start-Process -Wait` with a temporary `--user-data-dir` and `--no-sandbox` so screenshots flush reliably.
- **Viewports**: Confirm Desktop (`1440px`), Mobile (`390px`), or Both (stack separate files vertically).
- **Immutability**: Write `base` files once in Phase 0; never overwrite them. On premise invalidation, archive the old folder and restart; on partial upstream impact, add a scoped sticky note.
