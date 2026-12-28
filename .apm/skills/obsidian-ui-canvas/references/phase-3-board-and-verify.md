# Phase 3: Synthesis, Board & Verification

## Resolve Decisions
- Read `styleAttributes.reviewState` and `styleAttributes["review-state"]`; write `reviewState`.
- Chat overrides the board: backfill the board and tag `(來源：對話)` in `feedback.md`.
- Match a sticky note to its target by `卡片內相對座標 → 文字關鍵字 → 連線目標`.
- **Gate**: if a variant group has no `approved` card and chat did not say to keep the current version, stop and ask.

## Synthesize
- `v<N>.html` renders the complete page with the approved choices. Mark change highlights `data-proto-only`.
- Re-render each `<state>` the change affects as `v<N>-<state>.html`.

## Sync the Flow Map
For every page added, changed, or removed:
1. Follow its incoming and outgoing edges in `總覽.canvas`. Fix edges, labels, and access rules that no longer match.
2. Update neighbor pages that show the changed entry, result, or navigation, or add a scoped sticky note to their boards.
3. Update the page's card in place: re-render its PNG, refresh its fields, and set `color` to `"3"` 審核中, `"4"` 已定案, or `"1"` 已棄用.

## Write the Board
- Place new groups at `x = maxRightX + 240`, aligned with the top `y`. Link the triggering note with edge label `Round N`.
- Shrink processed notes (e.g. `260×90`), move them above the new group, prefix `已處理（Round N）：`, and keep their edges.
- Re-read the file immediately before writing. Merge by `id`; preserve user nodes and `styleAttributes`.
- Nodes need `id`, `type`, `x`, `y`, `width`, `height`, plus `text`, `file`, or `label` by type. Edges need `id`, `fromNode`, `toNode`. Put `group` nodes before their children.

## Finalize (`feedback.md`)
`ui-design` and `superagent` read these headings after sign-off:
- `## 必驗畫面清單`: only the screens to verify and how to reach them, the product's default view, and `data-proto-only` items. It goes to black-box reviewers, so exclude defects, rationale, and expected answers.
- `## 未確認項目`: undecided states, pages, or assets; write `無` if none.

## Self-Check
Fix what fails before handoff:
- [ ] Screenshots of the default state and every open overlay show no clipping, wrapping, or stacking errors.
- [ ] Reference-derived interactions match the captured DOM, styles, and screenshots.
- [ ] HTML has no `http(s)://` assets and no colors outside `DESIGN.md`.
- [ ] JSON parses; IDs are unique; edge endpoints and embedded files exist; new nodes do not overlap user nodes.
- [ ] Every page in `總覽.canvas` has a current preview and matches its edges.
