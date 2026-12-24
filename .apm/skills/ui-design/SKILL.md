---
name: ui-design
description: >
  UI design entry point for design, redesign, new pages, and small visual fixes (spacing, layout,
  type, color, motion, states, design systems, live variants). Runs the upstream impeccable skill
  with optional pattern lookup. Not for backend-only work
  or when the user asks to run impeccable directly.
---

# UI Design

A thin wrapper. impeccable owns routing, modes, direction choice, `concept-seed`, `serve-question`, the craft floor, and its reports. This skill adds one split and the guardrails below.

## Route

**Interactive scoped fixes:** Before editing, offer 2–3 concrete options and name the recommended Impeccable command (e.g. `/impeccable distill`). Ask the user to choose and wait. Only the user can confirm a choice. Skip this step for an already confirmed choice or an explicit unattended request.

**Canvas prototype review (optional, Interactive only):** Only when the user is present (Interactive) and the task is a new page with undecided layout, a single-page redesign with undecided layout, or a `NEEDS_DECISION` requiring side-by-side comparison, run `obsidian-ui-canvas` first instead of impeccable's decision page. Skip completely for explicit small fixes, already-confirmed directions, Autonomous mode, or when the user is absent (preserving existing behavior); if the user does not have Obsidian or prefers not to use it, follow impeccable's original workflow.
After finalization, return to the original route carrying `v<N>.html` and `feedback.md` as the user's confirmed choices—Route 1 (main conversation with impeccable) for new pages and redesigns, Route 2 for small-scope tasks—following `v<N>.html` for structure and interactions and the project's `DESIGN.md` for visual styling.

1. **Redesign, new page, direction choice, or live variants: inline, in this session.** Run `ui-design` inline in the main conversation. Load impeccable (Claude Code: Skill `impeccable` or `impeccable:impeccable`; Codex: `$impeccable`; Pi: `/skill:impeccable`) and let it run natively with the user: decision page, `live`, `generate`. For a new visual world or a project without `DESIGN.md`, let impeccable lock `DESIGN.md` first. When the project has no `DESIGN.md`, use `references/DESIGN.template.md` as the starting template. Only when the user explicitly said not to ask or is away, take impeccable's dealt lead without serving the page and log it under `Unattended Decisions`. After locking `DESIGN.md` on a full-page redesign, recommend starting a fresh conversation before handing implementation to `superagent`.
2. **Scoped fix inside an existing system (e.g., button spacing).** Load impeccable as in Route 1 and make the fix in this session, loading `ui-design-vocabulary` on demand without altering `DESIGN.md`. In a worker or subagent that cannot reach the user, an open choice stops the work before any write: return `NEEDS_DECISION` with the question, the options, and the recommended command. When the user said not to ask, proceed and log each choice under `Unattended Decisions`.

## Guardrails (both routes)

1. **Use project styles.** Load `ui-design-vocabulary` only on request or when a specific defect needs a pattern the project and impeccable lack. Read only relevant entries. Report IDs and `file:line` only for applied Terms. Borrow structure and focus from references, never their styling or content.
2. **No system drift.** Never modify `DESIGN.md` or token files (`.impeccable/design.json`, theme CSS variables) without Owner confirmation (exceptions: project has no `DESIGN.md`, or Owner explicitly requested a new visual world); when approved, impeccable's documenter (`impeccable-documenter`) writes them at finish, never a hand edit. Do not modify a shared component until every page that imports it is verified; otherwise keep the change local and report the proposal.
3. **Verify honestly.** After the last write, run impeccable's bundled `detect` on every touched UI file. With a browser, view the target at real viewports in color and in grayscale (`filter: grayscale(1)`). In each action area, compare the computed `height` and `border-radius` of primary and secondary buttons; a difference `DESIGN.md` does not specify is a defect. Report results and reasons for skipped checks.
   When the change edits a stylesheet or component that other pages load, prove those pages did not move. Before the first edit, screenshot them at the viewports you will check (one per page type when there are many); if you already edited, take these shots from the base commit. After the last write, retake them with the same tool and compare pixel by pixel. A page that should not change must match exactly: fix the change, never retake the first shots to pass.
   Only for full pages, cross-component changes or explicit review requests, have the implementer run one `impeccable-finish-reviewer` pass with color and grayscale captures saved in `.impeccable/review/`. Use `/impeccable critique` only if unavailable. Fix material findings once. Count upstream review toward this limit.
4. **Host platforms win.** Shopify Polaris, iOS, Android, or a committed in-house design system keeps its native controls and conventions.
5. **Never fabricate.** No invented testimonials, logos, metrics, or product claims; label mock data; ask before replacing factual copy.
6. **Stay inside the project.** Install nothing persistent, and run impeccable's nested agents in the foreground.

## Design Review vs. User-Visible Acceptance

| Evidence | Path | Purpose | Accepted by `superagent --user-visible`? |
|---|---|---|---|
| Design review capture | `.impeccable/review/` | `impeccable-finish-reviewer` visual check during design | No |
| User-Visible Acceptance | `stages/<s>/` + `stages/<s>/acceptance.json` | Real-environment deployment verification for a `--user-visible` Stage | Yes |

For `--user-visible` Stages in `superagent`, `.impeccable/review/` is design-only and never real-deployment evidence. Router verifies `served_commit` against the deployed build and copies real-deployment screenshots into `stages/<s>/` to record `acceptance.json`; see `.apm/skills/superagent/SKILL.md` as the single source of truth for validation rules. For black-box UI comparison rules against design specs, see `references/ui-review.md`.

## Install

impeccable: `npx impeccable install --providers=claude,codex`.
