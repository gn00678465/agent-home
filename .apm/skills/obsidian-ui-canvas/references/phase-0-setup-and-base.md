# Phase 0: Setup, Controls & Base Immutability

## Required Plugins & CSS Snippet

- **`json-canvas` skill**: Requires the official `json-canvas` skill. If it is not installed, give the user this command to run in the repo whose `apm.yml` manages their skills, then stop: `apm-go install obsidianmd/obsidian-skills/plugins/obsidian#1.2.4 --skill json-canvas`.
- **Vault location**: The canvas lives under `<Vault>/UI-Review/<task-slug>/`. If the vault path is unknown, ask the user first; never place it inside the project repo.
- **Advanced Canvas**: Custom toolbar review menu (`assets/canvas-review.css` → `<Vault>/.obsidian/snippets/canvas-review.css`, enable in **Settings → Appearance → CSS snippets**). Keep one `value: null` option as the unmarked default, or Advanced Canvas rejects the snippet.
- **Embed HTML (`mnaoumov`)**: Renders prototypes in isolated iframes (scripts run by default; `|WxH` parsed natively). Never write raw HTML directly into Markdown/Canvas nodes—Obsidian's `td { overflow: hidden }` clips dropdowns.
- **Canvas Authoring**: Child-card branching and borderless annotations.

## User Quick-Start Controls (Share on First Board)

- **藍點（Obsidian 內建）**：拖曳到空白處放開 → 選 `Add annotation` 建立便利貼。
- **綠點（Canvas Authoring）**：點一下長出連好線的子卡片；拖曳畫無箭頭關聯線。
- **審查按鈕**：選取卡片後，於上方工具列「審查」切換採納／棄用／保留／批註貼，標完等 2 秒再通知 Agent。

## Base, Viewports & Requirement Changes

- **HTML and card sizing**: Before building `base`, read the HTML, sizing, and card format rules in `references/phase-1-html-and-cards.md`; they apply to `base` cards too.
- **Design tokens (`DESIGN.md`)**: When the project has a `DESIGN.md`, derive colors, typography, border radius, and spacing for `base` and subsequent prototypes from it.
- **Viewport scope check**: Before building `base`, confirm target devices if unspecified: Desktop (`1440px`), Mobile (`390px`), or Both (stack `base-desktop.html` and `base-mobile.html` vertically; never cram both into one fixed-width iframe).
- **Multi-state & immutability**: Stack sibling screen states (`prototypes/base-<state>.html`) vertically below `base.html`. Write `base` files **once** in Phase 0; never overwrite or regenerate them.
- **Full premise invalidation** (e.g., RBAC → PBAC): Freeze/archive the old `<task-slug>/`, start a new `<task-slug>/` from Phase 0, and scan `UI-Review/` (`rg -l`) for stale terms to locate impacted pages.
- **Partial upstream impact** (e.g., Log page referencing deprecated fields): Stay in the existing `<task-slug>/`, add an upstream-change sticky note scoping affected areas, and run Phase 1 (if visual options are open) or synthesize `v<N>.html` directly (if pure field/copy swap).
