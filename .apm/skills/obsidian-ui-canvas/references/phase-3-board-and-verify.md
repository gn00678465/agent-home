# Phase 3: Review Resolution, Safe Merge & Self-Check

## Resolving Decisions & Notes
- Read both `styleAttributes.reviewState` and `styleAttributes["review-state"]`; write `styleAttributes.reviewState` (Advanced Canvas maps kebab-case CSS `key: review-state` to camelCase in JSON).
- Chat decisions override missing/conflicting board states; backfill the board and tag `(來源：對話)` in `feedback.md`.
- Resolve sticky notes in order: `卡片內相對座標 → 文字關鍵字 → 連線目標`.
- **Unresolved gate**: If any variant group has 0 `approved` cards (and chat did not say "keep `base`"), stop and ask before synthesizing `v<N>.html`.

## Synthesis, Layout & Safe Write
- **Full-page `v<N>.html`**: Combine approved choices and render the complete page context (highlight changes inline); never ship isolated diff snippets or redundant `（完整版）` tags.
- **Dynamic layout**: Place new groups or `v<N>` at `x = maxRightX + 240`, aligned with the layer's top `y`. Connect triggering sticky notes with edge label `"Round N"`.
- **Archive processed notes**: Shrink (e.g., `260×90`), place neatly above the Round N group, prefix `已處理（Round N）：`, and keep edges.
- **Overview pointer (`總覽.canvas`)**: Keep **one latest preview card per page**; update in place (native `color`: `"3"` 審核中 / `"4"` 已定案 / `"1"` 已棄用, re-rendered PNG, and `狀態 / 畫布 / 內容 / 路由`).
- **Safe merge**: Re-read `board.canvas` immediately before writing, merge by `id` without clobbering user nodes/`styleAttributes`, and verify with `JSON.parse()`.

## JSON Canvas 1.0 Minimum Rules (Self-Contained)
- **Required fields**: nodes need `id`, `type`, `x`, `y`, `width`, `height` (plus `text` for `text` nodes, `file` for `file` nodes); edges need `id`, `fromNode`, `toNode` (optional `fromSide`, `toSide`, `label`).
- **Z-index ordering**: place `group` nodes **before** their child nodes in `nodes[]`.
- **Colors & escaping**: use presets `"1"`–`"6"` or `#RRGGBB`; escape quotes/newlines properly via `JSON.stringify()`.

## Pre-Delivery Self-Check (Mandatory)
- [ ] Screenshot **default state** and **every open dropdown/popover/modal** in headless Chrome to confirm zero clipping, wrapping, or text covering overlays (`z-index`).
- [ ] Reference-derived interactions and menus match actually inspected live DOM/computed CSS and screenshots (not assumptions).
- [ ] Zero `http(s)://` URLs in HTML; zero leftover `A / B / C` suffixes on layer names.
- [ ] Valid JSON, unique node/edge IDs, valid `fromNode`/`toNode` endpoints, all embedded PNG and `.html` paths exist, and user notes + `styleAttributes` preserved.
