---
name: ui-design
description: >
  UI design entry point for design, redesign, new pages, and small visual fixes (spacing, layout,
  type, color, motion, states, design systems, live variants). Runs the upstream impeccable skill
  with ui-design-vocabulary (105 micro-patterns) under fixed guardrails. Not for backend-only work
  or when the user asks to run impeccable directly.
---

# UI Design

A thin wrapper. impeccable owns routing, modes, direction choice, `concept-seed`, `serve-question`, the craft floor, and its reports. This skill adds one split and the guardrails below.

## Route

**Interactive scoped fixes, inline or delegated:** Before editing, offer 2–3 candidate Term IDs and name the recommended Impeccable command (e.g. `/impeccable distill`). Ask the user to choose and wait. Only the user can confirm a choice. Skip this step for an already confirmed choice or an explicit unattended request.

1. **Redesign, new page, direction choice, or live variants: inline, in this session.** Load impeccable (Claude Code: Skill `impeccable` or `impeccable:impeccable`; Codex: `$impeccable`; Pi: `/skill:impeccable`) and let it run natively with the user: decision page, `live`, `generate`. For a new visual world or a project without `DESIGN.md`, let impeccable lock the world first and add vocabulary Terms only at implementation. Only when the user explicitly said not to ask or is away, take impeccable's dealt lead without serving the page and log it under `Unattended Decisions`. After a full page, suggest a fresh conversation.
2. **Scoped fix inside an existing system: subagent.** Start `impeccable-ui-designer` (Claude Code: Agent tool; Codex: the custom agent; Pi with `@tintinweb/pi-subagents`: `run_in_background: false`). Brief: the request verbatim, target files, Must-Keep features, 1–3 candidate Terms quoted from `ui-design-vocabulary`, and `Interactive` (default) or `Autonomous` (only when the user said not to ask). Relay `NEEDS_DECISION` with the IDs and command intact. Before summarizing, check each applied Term against its reported `file:line`. Without subagents, use route 1 under the same guardrails.

## Guardrails (both routes)

1. **Vocabulary and references give structure; `DESIGN.md` gives style.** Follow `ui-design-vocabulary`'s Guardrails: borrow a Term's structure and interaction, never its example colors, radii, or sizes; 1–3 Terms per pass; report `Applied Vocabulary IDs`. From a reference image or URL the user gives, borrow only skeleton proportions and visual focus, never its palette, type, or content.
2. **No system drift.** Do not modify `DESIGN.md` or token files (`.impeccable/design.json`, theme CSS variables) unless the project has no `DESIGN.md`, the user explicitly asked for a new visual world, or the user approved a specific system change; then impeccable's documenter (`impeccable-documenter`) writes them at finish, never a hand edit. Do not modify a shared component until every page that imports it is verified; otherwise keep the change local and report the proposal.
3. **Verify honestly.** After the last write, run impeccable's bundled `detect` on every touched UI file. With a browser, view the target at real viewports in color and in grayscale (`filter: grayscale(1)`), saving the grayscale capture in `.impeccable/review/` and passing it to `impeccable-finish-reviewer` as a required capture (or running `/impeccable critique` for isolated review when finish-reviewer does not run). In each action area, compare the computed `height` and `border-radius` of primary and secondary buttons; a difference `DESIGN.md` does not specify is a defect. Under `Verification`, give results for checks run and reasons for checks skipped.
4. **Host platforms win.** Shopify Polaris, iOS, Android, or a committed in-house design system keeps its native controls and conventions.
5. **Never fabricate.** No invented testimonials, logos, metrics, or product claims; label mock data; ask before replacing factual copy.

## Install

impeccable: `npx impeccable install --providers=claude,codex`. Subagent: `/plugin install skills@coding-agent-toolkit` in Claude Code; Codex reads `.codex/agents/impeccable-ui-designer.toml`.
