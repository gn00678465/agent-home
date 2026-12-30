# Phase 1: HTML Prototypes & Canvas Cards

Make variants only for an open design choice. When the user already decided, or only wording or fields change, go straight to `v<N>.html` (Phase 3).

## HTML Rules
- **Self-contained**: inline page CSS, JS, and SVG; no `http(s)://` assets. The only linked files are `foundation.css` and `shell.js`.
- **Shared styles**: when pages share components, keep color tokens, radii, and control sizes as CSS variables in `01-foundation/foundation.css`, with the component rules that use them. Link it last in `<head>` with a path relative to the prototype, e.g. `../../01-foundation/foundation.css` from `<page>/prototypes/`. Never write those values into a prototype. Embed HTML inlines both linked files and reloads the embeds when they change.
- **Reset**: `html, body { margin: 0; padding: 0; box-sizing: border-box; overflow-x: hidden; }`.
- **Design tokens only**: when the project has a `DESIGN.md`, use only its colors, fonts, radii, and spacing. List any other such value needed under `## 未確認項目` in `feedback.md`.
- **Real interactivity only**: add JS only where a click changes content or state. Leave controls that open another page inert: embeds cannot follow relative links, and the flow map shows navigation.
- **Prototype-only controls**: mark anything the product will not have with `data-proto-only`.
- **Stacking**: a container holding a dropdown or popover needs a higher `z-index` than its sibling content.
- **Single decision**: each variant group changes one decision and keeps everything else identical to the current version.

## Cards
- Embed at the real UI or region size. `card.width = embedWidth + 40`, `card.height = embedHeight + 260`.
- Embed by vault path; short names like `base.html` collide across folders. Use `> -` bullets: `意圖 / 適合 / 取捨` for variants, `內容 / 進入方式` for other cards.
- Never paste raw HTML into a node.

```markdown
### ① B · 緊湊清單樣式
![[UI-Review/<page>/prototypes/01-list-style/B.html|984x432]]
> - **意圖**：減少列高並強化狀態對比。
> - **適合**：超過 10 筆資料的桌面檢視。
> - **取捨**：次要欄位改為折疊顯示。
```
