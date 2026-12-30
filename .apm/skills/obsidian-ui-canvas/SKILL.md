---
name: obsidian-ui-canvas
description: Run a 4-phase interactive UI prototype review workflow in Obsidian Canvas using JSON Canvas, Advanced Canvas, Embed HTML, and Canvas Authoring. Maps page flow, starts from base review before generating targeted single-decision variants, safely merges board.canvas JSON, and synthesizes full-page iterations.
---

# Obsidian UI Canvas Workflow

Read all three references before drawing; the HTML, card, board, and self-check rules apply in every phase.

## Folder Layout
```text
UI-Review/
├── 總覽.canvas            # Flow map: one latest preview card per page, edges = user actions
├── previews/<page>.png
├── 01-foundation/        # foundation.css (shared styles), shell.js (shell markup)
├── shell/                # The shell as its own page, with its states
└── <page>/               # One folder per page
    ├── board.canvas      # All versions, states, variants, notes
    ├── feedback.md       # Decisions per round
    └── prototypes/       # base.html, base-<state>.html, 01-<decision>/A.html, v<N>.html, v<N>-<state>.html
```
For one page built up in layers, use `01-foundation/`, `02-main/`, `03-<detail>/` as the folders. Keep the layout a vault already uses. A single-page task needs no `總覽.canvas`, `shell.js`, or `shell/`.

## Core Rules
- **Names**: `A / B / C` only for Phase 1 variants (`① A`); iterations are `v2`, `v3`; layers are named by role.
- **Immutable designs**: never overwrite the design of `base` or an earlier `v<N>`.
- **Shell first**: the shell is everything that surrounds the content on more than one page: sidebar, top bar, global status, global notice. Build and review it as its own page before any page's `base`. `01-foundation/shell.js` owns its markup; a page prototype holds only `<main>`.
- **Shared component changes do not raise a version**: a page gets a new `v<N>` only when its own design changes (layout, content, states). When only a shared component changes, every current prototype follows in place under the same name.
- **Flow drives pages**: `總覽.canvas` edges decide which pages and states exist and which neighbors a change affects.
- **Live references**: open the referenced page or app in a browser and trigger every state (hover, dropdown, popover, modal, click flow). Take DOM, computed styles, and screenshots from it; never guess.

## Four-Phase Loop
Each page moves through the phases on its own; one page can have variants while another is at `v2`.

1. **Phase 0 — Base Review** (`references/phase-0-setup-and-base.md`): check the vault, map the flow, build `base` for every page, then stop for review.
2. **Phase 1 — Targeted Variants** (`references/phase-1-html-and-cards.md`): turn sticky notes into single-decision variant groups.
3. **Phase 2 — User Review**: the user marks cards via **審查**, adds notes, or replies in chat. Wait ~2s after marking so Obsidian saves.
4. **Phase 3 — Synthesize & Merge** (`references/phase-3-board-and-verify.md`): build `v<N>.html`, merge the board, sync the flow map, verify.
