---
name: ui-design
description: >
  Frontend UI design workflow backed by the impeccable skill and ui-design-vocabulary (100-term
  micro-pattern router). Use for any request to design, redesign, build, review, or refine a user
  interface, including visual fixes for spacing, layout, typography, color, motion, or states
  (landing page, dashboard, table, form, settings page, onboarding, empty state, AI surface),
  and for creating or documenting a design system (PRODUCT.md, DESIGN.md, tokens). Runs the
  impeccable-ui-designer agent as a subagent where the harness supports it, or inline otherwise.
  Do not use for backend-only work, or when the user explicitly asks to run impeccable directly.
---

# UI Design (Intent-First Delegation & Vocabulary Router)

This skill does not write UI code in the main thread. It aligns **user intent first**, maps plain-language visual complaints to **ui-design-vocabulary** micro-patterns, and delegates execution to the **impeccable-ui-designer** subagent in an isolated context.

## Step 1 — Lock User Intent & Page Truth (Always First)

Before touching aesthetics, establish what the page must accomplish and faithfully render:

1. **Primary Job**: What core task is the user trying to complete on this surface?
2. **Must-Keep Inventory**: Which fields, filters, statuses, and actions MUST remain visible and functional (never beautified away)?
3. **Track Selection**:
   - **Track A — Refinement (`polish`, `layout`, `typeset`, `distill`, `colorize`, `animate`)**: Keep existing identity, `DESIGN.md`, and functional behavior; fix scoped visual or interaction defects.
   - **Track B — Redesign**: First record and freeze the existing page's functionality and user intent (Product Truth), establish or replace `DESIGN.md`, then redesign the surface from that foundation.

## Step 2 — Context-Adaptive Vocabulary Selection (Never Block Unattended Runs)

Translate vague visual intuition ("too cramped", "looks muddy", "no hierarchy", "feels stiff") using the **Dual-Axis Routing Table** (Target Surface × Symptom Tag) in the standalone `ui-design-vocabulary` skill (`SKILL.md` → load only the 1–2 matching `references/0x-*.md` files; cap at **1–3 terms** per pass):

- **Interactive Mode** (user is actively collaborating or asks to discuss options):
  - Confirm the page intent and briefly propose **2–3 candidate Term IDs** + the recommended Impeccable mode before delegating.
- **Autonomous / Unattended Mode** (user delegates a batch, says "go ahead", or may be away/asleep):
  - **Never pause or block waiting for term confirmation.**
  - Extract and freeze the page intent from existing code/screenshots, delegate directly to `impeccable-ui-designer` to autonomously select 1–3 best-fit terms from `ui-design-vocabulary`, execute, and log every choice under `Applied Vocabulary IDs` and `Unattended Decisions` in the final report.

## Step 3 — Delegate to `impeccable-ui-designer` & Verify

Pass a structured brief to **impeccable-ui-designer** (as a subagent if supported, or inline otherwise) containing:

- **Track**: `Refinement` or `Redesign`
- **Mode**: `Interactive` or `Autonomous`
- **Page Intent & Must-Keep Inventory**
- **Target Surface & Symptom Tag(s)** (plus any user-approved Term IDs from `ui-design-vocabulary`)
- **Design System Constraint**: Inherit colors, radii, typography, and spacing tokens from project `DESIGN.md` (structure from vocabulary, tokens from `DESIGN.md`).

### Completion Checklist (Before Reporting Back)
1. Every item in the **Must-Keep Inventory** is visibly and functionally preserved on the page.
2. `impeccable` native verification (`audit` / `critique` and `npx impeccable detect` where available) has run on the modified surface.
3. The final report lists: changed files, **`Applied Vocabulary IDs`**, **`Unattended Decisions`** (if autonomous), and verification evidence.
