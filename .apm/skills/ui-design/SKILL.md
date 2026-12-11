---
name: ui-design
description: >
  Frontend UI design workflow backed by the impeccable skill and ui-design-vocabulary (105-term
  micro-pattern router). Use for any request to design, redesign, build, review, or refine a user
  interface, including small visual fixes such as spacing, layout, typography, color, motion, or
  states (landing page, dashboard, table, form, settings page, onboarding, empty state, native
  screen, AI surface), for creating or documenting a design system (PRODUCT.md, DESIGN.md, tokens),
  and for seeing or comparing UI variants. Runs the impeccable-ui-designer agent as a subagent
  where the harness supports it, or inline otherwise. Do not use for backend-only work, or when
  the user explicitly asks to run impeccable directly.
---

# UI Design (Intent-First Delegation & Vocabulary Router)

This skill does not design or edit UI code in the main thread. It aligns **user intent first**, frames both plain-language visual complaints and new UI feature requests with **ui-design-vocabulary**, and sends the work to the **impeccable-ui-designer** subagent, which runs the impeccable skill in an isolated context. This session talks to the user: it passes the subagent's questions (`NEEDS_DECISION`) on and sends the answers back.

## 1. Find the subagent

| Harness | How to start it |
|---|---|
| Claude Code | Agent tool, `subagent_type: "impeccable-ui-designer"`. With a plugin install the type is `skills:impeccable-ui-designer`. Use the one listed as available. |
| Codex | Spawn the custom agent `impeccable-ui-designer` (defined in `.codex/agents/impeccable-ui-designer.toml`) and wait for it. |
| Pi with the `@tintinweb/pi-subagents` extension | Agent tool with `subagent_type: "impeccable-ui-designer"` and **`run_in_background: false`** (the default is background; always pass `false` so this session waits for the report). The Pi package of this repository declares the agent. Use it only when it is listed as an available agent type. |
| Pi without that extension, a harness without subagents, or any harness where `impeccable-ui-designer` is not an available agent type | Use **inline mode** (below), and say in the final summary that the work ran inline. |

### Inline mode (no subagents)

Read the agent definition with the read tool. Resolve each path from the skill location you were given, and use the first one that exists:

1. `<this skill's directory>/../../agents/impeccable-ui-designer.md`: the source, when the skill loads from the `skills` plugin (Claude Code plugin, Pi package of this repository) or was copied to `.claude/skills/`.
2. `<this skill's directory>/../../../.claude/agents/impeccable-ui-designer.md`: when the skill was copied to `.agents/skills/`.
3. `<this skill's directory>/../../../.codex/agents/impeccable-ui-designer.toml`: same, for a Codex-only setup. Follow its `developer_instructions` value.

Do not search the filesystem for it. If the read fails, tell the user and offer `/skill:impeccable <request>` instead. Otherwise, follow the agent definition in this session, with these changes:

- **Ask at gates.** Wherever the definition says to return `NEEDS_DECISION`, ask the user the same question with the same options, then stop and wait for the answer. Write no files before the user answers.
- **Live and generate are allowed here.** The user is in this session, so you may run `/impeccable live` or `generate` with them, on web projects with a dev server on `localhost` or `https`.
- **Keep everything else.** Preflight, routing tree, craft floor, bounded verification, detector after the last write, no files outside the project, and the final report format all still apply.
- **Skip the parts about a parent agent.** Steps 2 and 3 below do not apply. End with the final report from the agent definition.

## 2. Lock intent & write the brief

Before delegating, capture the user's intent and classify the run without doing design work in this session:

- **Track**:
  - **Refinement** (`polish`, `layout`, `typeset`, `distill`, `colorize`, `animate`, etc.): Preserve existing identity, behavior, and Must-Keep features. Always `Design System: Preserve`; any needed token deviation must be reported as an open decision.
  - **Redesign**: Record and freeze existing page functionality and user intent (Must-Keep Inventory) first.
- **Design System** (whether `DESIGN.md` may change; independent of `Phase`):
  - **Preserve** (Micro-Fix, or a single-page Redesign / New Page inside an existing system): keep the existing `DESIGN.md` palette and font families; change only layout skeleton and structure. Do not modify `DESIGN.md` or token files (e.g., `.impeccable/design.json`).
  - **Replace (New World)** (no `DESIGN.md` yet, or the user explicitly asks for a full-site redesign or a new visual world): `DESIGN.md` may be created or rewritten.
- **Scale**:
  - **Micro-Fix** (one component tweak): fast path, one dispatch; no contract or anchor.
  - **Redesign** (a section, a page, or the full site): two-phase dispatch; `Direction Contract` required in Phase 2; `Reference Anchor` recommended (a current-state screenshot may serve as a negative reference).
  - **New Page** (a new page or core first screen): two-phase dispatch; `Reference Anchor` required (or `none` if greenfield), `Direction Contract` required in Phase 2.
- **Execution Mode**:
  - **Interactive (default when the user is present or asks to discuss/confirm)**: If vocabulary candidates or design direction are ambiguous, the subagent must stop before writing files and return `STATUS: NEEDS_DECISION` with 2–3 candidate Term IDs from `ui-design-vocabulary` and options; this parent session relays the question to the user.
  - **Autonomous / Unattended (only when the user explicitly delegates unattended execution, e.g. "go ahead / I'm going to sleep / do not ask")**: Never pause waiting for term confirmation; the subagent autonomously selects 1–3 best-fit terms from `ui-design-vocabulary`, executes, and logs every autonomous choice under `Unattended Decisions`.

**Two-phase dispatch (Redesign, New Page, and full-site redesign; either `Design System`).** The direction stops at the user before any code:

1. **Phase 1 (`Phase: Propose-Only`)**: dispatch with `Reference Anchor` (or `none`) and no `Direction Contract`. The subagent only explores directions and runs impeccable's 7-candidate blind roll: complete visual worlds under `Replace (New World)`, spatial skeletons under `Preserve`. It adds or changes no code files.
2. On its `PROPOSED` report, show the user the proposal block verbatim: the rolled lead with its 3 lines, then the 6 one-line alternates. The user answers 「照做」 (take the lead), 「換 #N」, or a skeleton tweak. Do not choose for the user.
3. **Phase 2 (`Phase: Build`)**: write the confirmed direction into `Direction Contract` and dispatch again with the same `Design System`.

Send the user's request as close to verbatim as you can, adding only facts the user gave or the repository makes obvious:

```text
Task: <the user's request, verbatim>
Track: <Refinement | Redesign (single-page | full-site)>
Design System: <Preserve | Replace (New World)>
Scale: <Micro-Fix | Redesign | New Page>
Phase: <Propose-Only | Build>  (Redesign and New Page only)
Execution Mode: <Interactive | Autonomous>
Target: <files, routes, or components the user named, if any>
Page Intent & Must-Keep: <core user job + fields/filters/actions that must remain>
Surface & Symptoms: <e.g. Table/List x muddy — consult ui-design-vocabulary Dual-Axis Routing Table>
Candidate Terms: <term-id: "quoted implementation guidance">, 1–3 entries
User-stated constraints: <stack, brand, fonts, palette, deadlines, "code it directly", etc.>
Answers to earlier questions: <from previous NEEDS_DECISION rounds, quoted>
Reference Anchor: Source <URL or screenshot path> · Borrow Skeleton <proportions, focus, rhythm> · Do NOT Copy <palette, type, radii, borders, content>
Direction Contract:  (Phase: Build only)
  Direction: <#N name from Phase 1, plus any tweak the user gave>
  Register: <visitor mode + tone>
  Thesis & Reject: <one-line thesis · what it refuses>
  First Viewport: <what the first screen shows and its focal point>
  Rhythm & Optical: <density, whitespace rhythm, optical alignment>
```

Rules for the brief:
- **Pick candidate Terms before you delegate.** Load `ui-design-vocabulary` (Claude Code: Skill tool; other harnesses: read `ui-design-vocabulary/SKILL.md`), and fill `Candidate Terms` for visual complaints and for new UI features alike (a view toggle, an upload flow, a new table). Quote each Term's implementation guidance from its reference file. Exclude any Term that conflicts with constraints already known from the user or `DESIGN.md`—do not read `DESIGN.md` solely for this check; the subagent verifies full `DESIGN.md` compatibility via `impeccable context`. If no Term fits, write `none found` and the keywords you searched. In Interactive mode these are the candidates the subagent proposes. In Autonomous mode the subagent applies them.
- **Keep `Reference Anchor` and `Direction Contract` within 10 lines together**, filled per Scale and the user's Phase 1 answer; omit both for Micro-Fix.
- **Do not answer the subagent's decision gates for the user.** Do not invent a direction, a mode, product facts, or "Autonomous / do not ask" unless the user said so.
- **Do not narrow or expand the scope.** A request to "fix the spacing" must not become "redesign the page".
- **Do not do design work in this session.** No CSS edits, no impeccable commands, no screenshots before the subagent reports.

## 3. Act on the report

The subagent always ends with a report whose first field is `Status`:

| Status | What this session does |
|---|---|
| `PROPOSED` (Phase 1) | Show the proposal block verbatim and ask the user (AskUserQuestion where available): 「照做」, 「換 #N」, or a skeleton tweak. Then dispatch Phase 2 with the confirmed direction in `Direction Contract`. |
| `NEEDS_DECISION` | Ask the user each question with its options (including candidate `ui-design-vocabulary` Term IDs when applicable). In Claude Code, use AskUserQuestion when available; elsewhere, ask in plain text and stop. Keep impeccable's pick and the category standard visible. When the user answers, resume the same subagent or start it again with the answers in the brief. |
| `DONE` | First, spot-check the result yourself. For each Term in the brief's `Candidate Terms`, compare the quoted guidance with the reported `file:line` or a screenshot. Treat a documented intentional deviation (e.g., `DESIGN.md` override with a clear reason in `Applied Vocabulary IDs`) as passing. If an undocumented mismatch remains, send it back to the subagent **at most once** before reporting `DONE`; if it still does not match after one retry, report the remaining discrepancy explicitly to the user rather than looping. Then summarize for the user: what changed (file paths), **Applied Vocabulary IDs**, key design & intent decisions, **Verification** (listing both checks run and any checks skipped with reasons), waivers, assumptions, unattended decisions, and context notices. Do not drop disclosures. Show screenshot paths from `.impeccable/review/` if listed, then offer the report's **Next** steps. |
| `BLOCKED` | Report the reason and the subagent's proposed fix. Ask the user how to proceed. |
| `SKILL_MISSING` | Tell the user that impeccable is not installed and give the install commands from the report. Stop. |
| Interim status, or no `Status` field | The subagent stopped early. Ask it once to finish and return its full final report. If it still does not, tell the user what is missing. |

## 4. Live preview and variants

The subagent never starts `live` or `generate`, because those need the user in the browser. When its report recommends them, or when the user wants to see variants:

1. Make sure a dev server runs on `localhost` or `https` (not a LAN IP). Web projects only: live and generate do not work on iOS, Android, or adaptive native projects.
2. Run it in **this** session with the user: `/impeccable live`, or `/impeccable generate <n> <action> <element>` (Codex: `$impeccable ...`; Pi: `/skill:impeccable ...`).
3. After the user accepts a variant, go back to delegation for further work.

## Install

- Subagent: `/plugin install skills@coding-agent-toolkit` in Claude Code. For Codex, copy `plugins/skills/.codex/agents/impeccable-ui-designer.toml` from this repository into the project's `.codex/agents/`.
- impeccable skill (required by the subagent): `npx impeccable install --providers=claude,codex`.
