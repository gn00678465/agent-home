## Self-Contained HTML Rules

- **Zero external URLs**: Inline all CSS, JS, and SVGs; forbid any `http://` or `https://` asset links.
- **Viewport reset**: Set `html, body { margin: 0; padding: 0; box-sizing: border-box; overflow-x: hidden; }`.
- **Conditional interactivity**: Add interactivity **only** where clicks genuinely update content/state (pre-generate deterministic state combinations). Keep decorative controls non-interactive; never add fake tabs that only change highlight color.
- **Design tokens only**: When the project has a `DESIGN.md`, `base`, variants, and `v<N>.html` use only the colors, fonts, radii, and spacing it defines, including hover and focus states. If an option needs any other value, leave it out of the prototype and list it in `feedback.md` under `## 未確認項目` for the user to decide. Before showing prototypes, run the Pre-Delivery Checklist in `phase-3-board-and-verify.md`.
- **Prototype-only controls**: Mark any control that exists only for prototype demonstration and will not exist in the product with `data-proto-only`.
- **Single-decision dimension**: Each group changes **only ONE design decision** while keeping all other regions identical to `base`. Name the scope and exclusions explicitly (e.g., `② 摘要放哪些資訊（不含按鈕）`).

## Sizing & Card Markdown Format

- Match actual UI or region width (e.g., `1440x900` desktop page, `984x432` list region) and fit height tightly to content.
- Card dimensions: `card.width = embedWidth + 40`, `card.height = embedHeight + 260`.
- Always use `![[...|WxH]]` and `> -` bullet syntax so Obsidian does not merge consecutive blockquote lines:

```markdown
### ① B · 緊湊清單樣式
![[prototypes/01-list-style/B.html|984x432]]
> - **意圖**：減少列高並強化狀態對比。
> - **適合**：超過 10 筆資料的桌面檢視。
> - **取捨**：次要欄位改為折疊顯示。
```
