# Phase 0: Setup, Flow & Base

## Vault Checks
Report anything missing before drawing:
- `.obsidian/core-plugins.json`: `"canvas": true`.
- `.obsidian/community-plugins.json` and `.obsidian/plugins/`: `advanced-canvas` (審查 menu), `embed-html` by mnaoumov (HTML embeds), `canvas-authoring` (child cards), each installed and enabled.
- `.obsidian/snippets/canvas-review.css`: copy from `assets/` if absent, keep its `value: null` option, and list `"canvas-review"` in `enabledCssSnippets` of `.obsidian/appearance.json`.
- `.obsidian/plugins/canvas-review-save/`: copy from `assets/` if absent, add `"canvas-review-save"` to `community-plugins.json`, and ask the user to reload Obsidian. Without it, 審查 marks show on screen but are not written to the `.canvas` file.

## Controls (Share on First Board)
- **藍點**：拖曳到空白處 → `Add annotation` 建立便利貼。
- **綠點**：點一下長出子卡片；拖曳畫無箭頭關聯線。
- **審查按鈕**：選取卡片後切換採納／棄用／保留／批註貼，標完等 2 秒再通知 Agent。

## Flow Map (`總覽.canvas`)
1. List pages, entry points, and access rules from the spec or running app. Draw no edge for an unknown transition; list it as a question at handoff.
2. Add one card per page and one edge per user action, labeled with the action or condition (`按「登入」`, `未登入開啟需登入的頁面`). Put the shell's navigation and access rules on its own card, with an edge to each page that has no other entry.
3. Cards cover edges, so leave gaps wider than the edge labels (about 16px per CJK character).
4. Draw pages in flow order. An action, role, or entry condition that changes what the same page shows becomes a `base-<state>.html`, linked on that page's board.
5. Fill each card with a 1440×900 headless Chrome/Edge PNG from `previews/` and `狀態 / 畫布 / 內容 / 路由`, with `color` `"3"` (審核中). On Windows PowerShell, use `Start-Process -Wait` with a temporary `--user-data-dir` and `--no-sandbox`.

## Shell
Do this before the first `base` when the flow map has two or more pages.
1. From the flow map, list what stays on screen while the content changes. That list is the shell; everything else belongs to a page.
2. Write its markup once in `01-foundation/shell.js`, which inserts it around `<main>`. A page passes only its location and state, e.g. `<div class="shell" data-at="orders" data-case="offline">`. Put the `<script src>` before `<main>` so the shell paints first.
3. Build `shell/` with a placeholder in `<main>`: each location highlighted, each global state, and the narrow-screen menu open. Add its card to `總覽.canvas`.
4. Mark a page that has no shell (login, print) with `<html data-no-shell>`.

Done when `python3 <skill>/scripts/check_shell.py <UI-Review>` prints `shell ok`. Run it again after building each page.

## Base
- Create `feedback.md` for each page with its open questions under `## 未確認項目`.
- Confirm viewports: Desktop (`1440px`), Mobile (`390px`), or both as separate files stacked vertically.
- In layered layouts, connect shared slots from `layout` with edge label `slot: <name>`.
- If a requirement change invalidates the whole page, archive its folder and restart. If it affects part of the page, add a scoped sticky note.
