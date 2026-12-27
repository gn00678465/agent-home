---
name: obsidian-ui-canvas
description: Run a 4-phase interactive UI prototype review workflow in Obsidian Canvas using JSON Canvas, Advanced Canvas, Embed HTML, and Canvas Authoring. Starts from base review before generating targeted single-decision variants, safely merges board.canvas JSON, and synthesizes full-page iterations.
---

# Obsidian UI Canvas Workflow

Load each reference file only when entering its phase. If a separate `json-canvas` skill is installed, delegate schema checks to it; otherwise follow the minimum JSON Canvas 1.0 rules in `references/phase-3-board-and-verify.md`.

## Folder Layout
```text
UI-Review/
├── 總覽.canvas            # One latest preview card per page (embedded PNG + 狀態/畫布/內容/路由)
├── previews/             # Rendered PNG previews (headless Chrome/Edge)
├── 01-foundation/        # Layer 1: foundation → layout → shared components (topbar, sidebar)
│   ├── board.canvas
│   ├── feedback.md
│   └── prototypes/
├── 02-main/              # Layer 2: primary content view
├── 03-<detail>/          # Layer 3: detail / pre-playback view
└── 04-player/            # Layer 4: optional downstream view (e.g., player OSD)
```
For single-page tasks, use `<task-slug>/` with `board.canvas`, `feedback.md`, and `prototypes/`.

## Core Rules
- **Reserve `A / B / C` for Phase 1 variants only** (`① A / ① B / ① C`). Name layers by role (`Layer 1 · Foundation`, `Layer 3 · Pre-Playback`), iterations by `v2` / `v3`, and omit redundant tags like `（完整版）`.
- **Full-page synthesis**: `v<N>.html` must render the complete page context with changes highlighted—never an isolated diff snippet.
- **Minimal overview**: `總覽.canvas` keeps only one latest preview card per page; history and slices live in each layer's `board.canvas`.
- **Extract real interactions from live references**: When referencing an interactive web page or app, open it in a browser and actually trigger each state (hover, dropdowns, popovers, modals, click flows) to extract real features, DOM, and computed styles—never guess.
- **Self-verify before handoff**: Never ask the user to catch clipping or stacking bugs—inspect both default and open-overlay screenshots.

## Four-Phase Loop
1. **Phase 0 — Base Review** *(read `references/phase-0-setup-and-base.md`)*: Check `.obsidian/` plugins and `canvas-review.css` first, build strict layered baselines, render PNG previews for `總覽.canvas`, and stop for review.
2. **Phase 1 — Targeted Variants** *(read `references/phase-1-html-and-cards.md`)*: Turn sticky notes into single-decision variant groups without overlapping user nodes, and self-check before delivery.
3. **Phase 2 — User Review**: User reviews cards, marks states via **審查**, adds notes, or replies in chat (wait ~2s after marking for Obsidian to flush).
4. **Phase 3 — Synthesize & Merge** *(read `references/phase-3-board-and-verify.md`)*: Resolve notes, build full-page `v<N>.html`, safely merge `board.canvas`, archive notes, sync `總覽.canvas` in place, and run verification checks.
