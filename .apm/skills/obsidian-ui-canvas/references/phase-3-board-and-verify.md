# Phase 3: Review Resolution, Safe Merge & Verification

## Parsing Decisions & Notes

- **CamelCase key**: Advanced Canvas saves `key: review-state` as `styleAttributes.reviewState`. Read both `styleAttributes.reviewState` and `styleAttributes["review-state"]`; write `styleAttributes.reviewState`.
- **Chat precedence**: If chat decisions conflict with or are missing from `board.canvas`, chat wins—backfill `styleAttributes.reviewState` on the board and tag `(來源：對話)` in `feedback.md`.
- **Sticky note resolution**: Resolve target area in order `卡片內相對座標 → 文字關鍵字 → 連線目標`, and record the basis in `feedback.md`.
- **Unresolved variant gate**: Within a group that has 1 `approved` card, treat unmarked siblings as unselected; if any variant group has **0 `approved` cards** (and chat did not explicitly say "keep `base`"), **stop** and ask the user to decide before synthesizing `v<N>.html` or handing off to code.

## Synthesis, Layout & Safe Write

- **Diff-first `v<N>.html`**: Combine `approved` choices, exclude `rejected` patterns, and default the initial view/state to the modified region so the diff is immediately visible.
- **Dynamic layout**: Place new groups or `v<N>` at `x = maxRightX + 240` (never hard-code `x`). Connect triggering sticky notes to the new group with edge label `"Round N"`.
- **Archive processed notes**: Shrink addressed sticky notes, move them neatly above the Round N group, prefix text with `已處理（Round N）`, and keep edges.
- **Overview pointer (`總覽.canvas`, if present)**: Update only on Phase 3 or archival; mark **Signed-off** (`定案：v<N>`), never "Latest". Parallel branches from `base` (e.g., `v2` & `v3` changing different areas) stay `進行中（平行：v2 / v3，待合成）` and cannot be handed off until merged. Updating a signed-off design creates `v<N+1>.html` and moves the pointer without overwriting old files.
- **Safe concurrent write**: Re-read `board.canvas` immediately before writing, merge by `id` without overwriting untouched user nodes/notes/`styleAttributes`, and verify equality using `JSON.parse()` (Obsidian compacts JSON on save).

## Finalization (`feedback.md`)

Upon finalization, `feedback.md` must contain two sections with fixed headings:

- `## 必驗畫面清單`: Include **only** three items—must-verify screens and how to reach them, the product's default view, and demo-only aids (`data-proto-only`). This section is extracted standalone for black-box reviewers, so it must **not** contain defects, trade-off rationale, or expected answers.
- `## 未確認項目`: Undecided states, pages, or assets; write `無` if none.

## Pre-Delivery Checklist

- [ ] Headless Chrome screenshot every new variant at `WxH` to check clipping, whitespace, and wrapping (run click smoke test **only** on interactive variants). Headless Chrome screenshots of prototypes only verify the prototype and cannot serve as acceptance evidence for the real environment.
- [ ] When the project has a `DESIGN.md`, every color in the prototypes is defined there: search the HTML for hex, `rgb()`, `hsl()`, and `oklch()` values and compare each one.
- [ ] Zero `http(s)://` URLs in HTML; groups fully enclose child cards with no overlap against user nodes.
- [ ] Parsed JSON valid, IDs unique, and user notes + `styleAttributes` preserved verbatim.
