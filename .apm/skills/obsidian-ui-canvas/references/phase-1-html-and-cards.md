# Phase 1: HTML Prototypes & Canvas Cards

## Self-Contained HTML Rules
- **Zero external URLs**: Inline all CSS, JS, and SVGs; forbid `http(s)://` assets.
- **Viewport reset**: `html, body { margin: 0; padding: 0; box-sizing: border-box; overflow-x: hidden; }`.
- **Real interactivity only**: Add JS only where clicks genuinely update content/state (no fake highlight-only tabs).
- **Stacking context**: Any container holding a dropdown/popover (e.g., `.topbar`) must have a higher `z-index` than sibling content wrappers (e.g., `.wrap`).
- **Single-decision variants**: Each Phase 1 group changes one decision only. Use `A / B / C` exclusively for competing options inside that group.

## Sizing & Card Format
- Match actual UI/region size (e.g., `1440x900`, `984x432`). Set `card.width = embedWidth + 40`, `card.height = embedHeight + 260`.
- Use `![[...|WxH]]` and `> -` bullets. Avoid bare duplicate names across layers (Obsidian's default "Shortest path" links can collide when multiple layers have `prototypes/base.html`); include the layer prefix or keep filenames unique.

```markdown
### ① B · 緊湊清單樣式
![[prototypes/01-list-style/B.html|984x432]]
> - **意圖**：減少列高並強化狀態對比。
> - **適合**：超過 10 筆資料的桌面檢視。
> - **取捨**：次要欄位改為折疊顯示。
```
