---
name: obsidian-ui-canvas
description: Run a 4-phase interactive UI prototype review workflow in Obsidian Canvas using JSON Canvas, Advanced Canvas, Embed HTML, and Canvas Authoring. Starts from base review before generating targeted single-decision variants, safely merges board.canvas JSON, and synthesizes diff-first iterations. Do not use for small-scope fixes or autonomous/unattended execution when the user is absent.
---

# Obsidian UI Canvas Workflow (`obsidian-ui-canvas`)

Delegate JSON Canvas 1.0 escaping, z-index ordering, and schema checks to the official `json-canvas` skill. Load each reference file below only when entering its phase.

## Folder Layout
```text
<task-slug>/
├── board.canvas          # Layout, reviewState, edges, sticky notes
├── feedback.md           # Decision & note resolution log per round
└── prototypes/
    ├── base.html         # Phase 0 baseline (plus optional base-<state>.html)
    ├── 01-<decision>/    # Phase 1 targeted variants (A.html, B.html, ...)
    └── v2.html           # Phase 3 synthesized iterations (v2, v3, ...)
```

## Four-Phase Loop

1. **Phase 0 — Base Review** *(read `references/phase-0-setup-and-base.md`)*: Verify `assets/canvas-review.css` is enabled on first run, build `base` (and sibling states), place **only** `base` on `board.canvas`, and stop for user review. Only invent exploratory dimensions if the user explicitly asks.
2. **Phase 1 — Targeted Variants** *(read `references/phase-1-html-and-cards.md`)*: Turn user sticky notes into single-decision variant groups, place them dynamically without overlapping user nodes, and run pre-delivery checks.
3. **Phase 2 — User Review**: User tests interactive cards, marks states via the **審查** toolbar button, adds sticky notes, or gives decisions in chat (wait ~2s after marking for Obsidian to flush saves).
4. **Phase 3 — Synthesize & Merge** *(read `references/phase-3-board-and-verify.md`)*: Resolve notes and review states, generate `v<N>.html`, safely merge `board.canvas`, archive processed notes, and run verification checks.
