---
name: ui-design-vocabulary
description: >
  Micro-level UI design vocabulary & prescription router (105 UI engineering patterns)
  designed to pair with Impeccable, DESIGN.md, and UI refactoring/redesign workflows.
  Use when translating plain-language UI complaints ("too cramped", "muddy", "no hierarchy", "feels stiff",
  "AI-generated look") into exact UI pattern names and implementation specs, or when auditing
  concrete visual defects on tables, forms, cards, navigation, overlays, and AI surfaces.
---

# UI Design Vocabulary (105-Term Dual-Axis Router)

Translates plain-language visual complaints into exact micro-level UI patterns — structured for **progressive disclosure** so agents load only the 1–2 reference files needed.

## 1. Non-Negotiable Guardrails (Zero Collision with `DESIGN.md` & Impeccable)

1. **Structure from Vocabulary, Tokens from `DESIGN.md`**:
   - Adopt the **layout, interaction mechanics, hierarchy logic, and CSS behavior** from a vocabulary term.
   - **Never hardcode** arbitrary hex colors or radii when the project defines tokens in `DESIGN.md` or Tailwind config — always inherit project tokens.
2. **Macro vs. Micro Division of Labor**:
   - **Impeccable** owns macro direction (`Distill`, `Typeset`, `Colorize`, `Layout`, `Polish`, `Animate`), `DESIGN.md`, and bundled `impeccable detect`.
   - **This Skill** owns micro-level component recipes (e.g., `tabular-numbers`, `hover-reveal`, `divider-vs-space`, `floating-bar`).
3. **Cap Prescriptions per Pass**:
   - Apply **at most 1–3 terms** per component pass to prevent over-polishing or conflicting edits.

## 2. Dual-Axis Routing (Surface × Symptom Intersection)

Always intersect **Axis A (Target Surface)** with **Axis B (Symptom Tag)** to narrow 105 terms down to 2–5 candidates BEFORE opening any reference file. Open **at most 2** `references/0x-*.md` files per task.

### Axis A: Target Surface / Component Intent

| Target Surface | High-Frequency Term IDs | Reference File(s) |
| :--- | :--- | :--- |
| **Table / List** (表格／列表) | `tabular-numbers`（金額對齊與千分位）, `digit-grouping`（長編號每四碼分組）, `tag-overflow`, `sticky-header`, `sticky-column`, `hover-reveal`, `floating-bar`, `divider-vs-space`, `status-dot`, `muted-text`, `relative-time`, `hanging-indent`, `key-value-alignment`, `middle-truncation`, `drag-lift` | `01`, `02`, `03` |
| **Form / Input** (表單／輸入) | `proximity`, `proportional-inputs`, `inline-validation`, `combobox`, `input-affix`, `switch-vs-checkbox`, `otp-input`, `secret-field`, `character-counter`, `dropzone`, `range-slider`, `disabled-state`, `inline-edit`, `selection-card`, `step-indicator` | `01`, `02`, `04` |
| **Card / Dashboard** (卡片／儀表板) | `padding`, `gap`, `whitespace`, `nested-cards`, `border-radius`, `concentric-radius`, `hairline-border`, `layered-shadow`, `bottom-aligned-cta`, `bento-grid`, `sparkline`, `segmented-bar`, `aspect-ratio`, `line-clamp`, `text-balance`, `baseline-alignment`, `card-stack`, `number-ticker` | `01`, `02`, `03`, `04` |
| **Nav / Overlay / Toolbar** (導航／浮層／工具列) | `tabs-vs-segmented`, `modal-vs-drawer`, `popover-vs-tooltip`, `viewport-flip`, `scrim`, `breadcrumb`, `command-palette`, `shortcut-hint`, `progressive-disclosure`, `split-pane`, `edge-fade`, `scroll-snap`, `origin-aware-motion`, `directional-motion`, `shared-element`, `badge-counter`, `avatar-stack`, `icon-container` | `01`, `02`, `03`, `04` |
| **Action / Feedback** (按鈕／狀態回饋) | `button-hierarchy`, `accent`, `contrast`, `semantic-color`, `tint-and-shade`, `split-button`, `destructive-action`, `hold-to-confirm`, `loading-button`, `press-state`, `touch-target`, `empty-state`, `skeleton`, `exit-motion`, `easing`, `spring`, `stagger`, `optical-alignment`, `hierarchy`, `font-weight`, `tracking`, `line-height`, `inline-code` | `01`, `02`, `03`, `04` |
| **AI Surface** (AI 對話／輔助) | `prompt-composer`, `streaming-text`, `thinking-disclosure`, `citation-pill`, `slash-command`, `diff-view`, `undo-toast`, `suggested-prompts`, `tool-call-steps`, `context-chips`, `approval-gate`, `structured-output`, `ghost-text`, `response-versions`, `voice-input`, `selection-toolbar` | `05` |

### Axis B: Plain-Language Symptom → Impeccable Mode

| Plain-Language Symptom | Tag | Recommended Impeccable Mode | Primary Ref File(s) |
| :--- | :--- | :--- | :--- |
| 太擠、貼邊、喘不過氣 (Crowded / tight) | `cramped` | `Layout` / `Distill` | `01`, `04` |
| 髒髒糊糊、框線多、數字不齊 (Noisy / misaligned) | `muddy` | `Distill` / `Polish` / `Typeset` | `01`, `02` |
| 沒層級、分不出重點 (Flat / unclear priority) | `no-hierarchy` | `Typeset` / `Colorize` / `Layout` | `01`, `02`, `04` |
| 死板、缺回饋、操作生硬 (Static / abrupt) | `stiff` | `Animate` / `Delight` | `03` |
| 知道要某種互動但叫不出名字 (Hard to name) | `hard-to-name` | `Layout` / `Polish` | `04`, `02` |
| AI 介面模式 / 消除 AI 味 (AI UX patterns) | `ai-ui` | `Distill` / `Freeform` | `05` |

## 3. Reference Files & Fast Fallback

- `01` → `references/01-spacing-typography.md` (Spacing #1–10, Typography #11–22)
- `02` → `references/02-color-shape-depth.md` (Color #23–30, Shape #31–42, Depth #43–51)
- `03` → `references/03-motion.md` (Motion #52–64)
- `04` → `references/04-layout-ui.md` (Layout & UI #65–89)
- `05` → `references/05-ai-patterns.md` (AI Patterns #90–105)

For niche or unfamiliar intents, grep `references/` by keyword before opening multiple markdown files.

## 4. Reporting Requirement

Whenever this skill is used during a UI refinement or redesign pass, include an `Applied Vocabulary IDs` list (1–3 exact IDs) in the completion summary. For each ID, give:

- the quoted implementation guidance from the reference file,
- the file and line (or element) that applies it,
- how tokens were inherited from `DESIGN.md`,
- any deviation from the guidance, with its reason.

An ID with no quote and no location cannot be checked against the code.
