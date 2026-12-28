# Phase 1: HTML Prototypes & Canvas Cards

## HTML Rules
- **Self-contained**: inline all CSS, JS, and SVG; no `http(s)://` assets.
- **Reset**: `html, body { margin: 0; padding: 0; box-sizing: border-box; overflow-x: hidden; }`.
- **Design tokens only**: when the project has a `DESIGN.md`, use only its colors, fonts, radii, and spacing. List any other value needed under `## 未確認項目` in `feedback.md`.
- **Real interactivity only**: add JS only where a click changes content or state.
- **Prototype-only controls**: mark anything the product will not have with `data-proto-only`.
- **Stacking**: a container holding a dropdown or popover needs a higher `z-index` than its sibling content.
- **Single decision**: each variant group changes one decision and keeps everything else identical to the current version.

## Cards
- Embed at the real UI or region size. `card.width = embedWidth + 40`, `card.height = embedHeight + 260`.
- Embed by vault path; short names like `base.html` collide across folders. Use `> -` bullets.
- Never paste raw HTML into a node.

```markdown
### ① B · 緊湊清單樣式
![[UI-Review/<page>/prototypes/01-list-style/B.html|984x432]]
> - **意圖**：減少列高並強化狀態對比。
> - **適合**：超過 10 筆資料的桌面檢視。
> - **取捨**：次要欄位改為折疊顯示。
```

Before handoff, run the board rules and self-check in `phase-3-board-and-verify.md`.
