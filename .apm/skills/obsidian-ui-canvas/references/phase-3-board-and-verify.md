# Phase 3: Synthesis, Board & Verification

## Resolve Decisions
- Read `styleAttributes.reviewState` and `styleAttributes["review-state"]`; write `reviewState`.
- Chat overrides the board: backfill the board, tag `(來源：對話)` in `feedback.md`, and report any conflict at handoff.
- Record each round in `feedback.md` as `## Round N`: every decision, its source, and the note's target region.
- Match a sticky note to its target by `卡片內相對座標 → 文字關鍵字 → 連線目標`.
- **Gate**: if a variant group has no `approved` card and chat did not say to keep the current version, stop and ask. An unmarked `v<N>` stays 審核中. If the user says they marked cards but the file has no marks, check that `canvas-review-save` is enabled, then ask them to mark again.
- When the user accepts a page, mark its current cards `approved`.

## Synthesize
- `v<N>.html` renders the complete page with the approved choices. Mark change highlights `data-proto-only`.
- Re-render each `<state>` the change affects as `v<N>-<state>.html`. List on the `v<N>` card which earlier states still apply.

## Change a Shared Component
1. Before the first change after a round, copy `foundation.css` and `shell.js` to `-v<N>` files and point superseded prototypes at the copies, so they keep their look.
2. Change styles in `foundation.css` (and the value in `DESIGN.md`), and shell markup in `shell.js`. Every current prototype picks both up.
3. Other shared markup lives in each prototype. Edit every current prototype that uses it in place, keeping the file name.
4. Keep each card and its `reviewState`. Adjust an embed's height if the content grew, refresh the preview PNG, and record the change in `feedback.md`.
5. Check the rendered values on every page that uses the component, not only the link.

## Sync the Flow Map
For every page added, changed, or removed:
1. Follow its incoming and outgoing edges in `總覽.canvas`. Fix edges, labels, and access rules that no longer match.
2. Update neighbor pages that show the changed entry, result, or navigation, or add a scoped sticky note to their boards.
3. Update the page's card in place: re-render its PNG, refresh its fields, and set `color` to `"3"` 審核中, `"4"` 已定案, or `"1"` 已棄用.

## Write the Board
- Place new groups at `x = maxRightX + 240`, aligned with the top `y`. Link its source (sticky note, approved variant, or previous version) with edge label `Round N`.
- Once a note has its variants or `v<N>`, shrink it to fit its text, move it above the new group, prefix `已處理（Round N）：`, and keep its edges. Leave notes the user deferred untouched.
- Re-read the file immediately before writing. Merge by `id`; preserve user nodes and `styleAttributes`.
- Nodes need `id`, `type`, `x`, `y`, `width`, `height`, plus `text`, `file`, or `label` by type. Edges need `id`, `fromNode`, `toNode`. Put `group` nodes before their children.

## Finalize (`feedback.md`)
Write these when the page is signed off; `ui-design` and `superagent` read them:
- `## 必驗畫面清單`: only the screens to verify and how to reach them, the product's default view, and `data-proto-only` items. It goes to black-box reviewers, so exclude defects, rationale, and expected answers.
- `## 未確認項目`: undecided states, pages, or assets; write `無` if none.

## Self-Check
Fix what fails before handoff:
- [ ] `python3 <skill>/scripts/check_shell.py <UI-Review>` prints `shell ok`.
- [ ] Screenshots of the default state and every open overlay show no clipping, wrapping, or stacking errors.
- [ ] Every list matches its heading: the counted noun is the first column, and the count equals the rows.
- [ ] Sample data comes from one moment of one real record, so names, states, and counts agree across pages. Label invented data 示意 on its card.
- [ ] Reference-derived interactions match the captured DOM, styles, and screenshots.
- [ ] HTML has no `http(s)://` assets and no colors outside `DESIGN.md`.
- [ ] Current prototypes that use shared components link `foundation.css`, and their rendered radii and control sizes match `DESIGN.md`.
- [ ] JSON parses; IDs are unique; edge endpoints and embedded files exist; new nodes do not overlap user nodes; edge labels are not covered by cards.
- [ ] Every page in `總覽.canvas` has a current preview and matches its edges.
