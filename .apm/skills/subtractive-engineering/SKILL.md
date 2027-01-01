---
name: subtractive-engineering
description: Applies Occam's Razor ("do not multiply entities beyond necessity") for Pre-Work Review via the read-only subtractive-brake agent to block additive reflexes, prune dependency paths, and compress verbose text into high-density tables.
disable-model-invocation: true
---

# Occam's Razor & Subtractive Engineering SOP

Core Law: Every new entity (component, proxy, lock, cron job, config, abstraction, or prompt patch) has a non-zero failure rate. Among all structures that solve a problem, choose the one with the **fewest assumptions, fewest entities, and shortest dependency path**. Delete rather than keep; reuse rather than create.

## 1. Pre-Work Review Gate (via `subtractive-brake`)

When performing **Pre-Work Review** on an **Objective**, **Mandate**, or implementation proposal before `superagent` dispatch:

- **Invoke `subtractive-brake`**: Run the read-only `subtractive-brake` agent (`.apm/agents/subtractive-brake.agent.md`, configured with `readonly: true`, `disallowedTools: Edit, Write`).
- **Read-Only & Stop Before Dispatch**: Zero file modifications. Present the audit verdict and stop before dispatch for **Owner** confirmation.
- **Unavailable Fallback**: If `subtractive-brake` cannot be invoked or is unavailable, explicitly report that `subtractive-brake` was **not run**—never silently skip it or declare a pass.
- **Boundary**: This is a **Pre-Work Review** for entity and scope subtraction, **not** a general Code Review. It does not replace `review-forge` (**Standalone Review**) or `superagent` **Cross-Model Check**.

**Read Before Ruling:** Read the code the request touches before ruling. If a search finds nothing, widen it before concluding. Never give a verdict on code you have not read.

Before generating code, architecture, or rules, audit the request against five additive traps:

| Additive Trap | Reject | Subtractive Rule |
| :--- | :--- | :--- |
| **Band-Aid Middleware** | Proxy, wrapper, or retry layer | Fix the root contract directly |
| **Sync Scripts for Bad State** | Reconciliation cron job or dual-write cache | Collapse to a single source of truth |
| **Locks for Bad Data Flow** | Stack locks over shared mutable state | Redesign for statelessness or immutability |
| **Prompt Patching** | Append repetitive "NEVER do X" rules | Delete conflicting context or enforce a deterministic linter |
| **Speculative Scope** | Bundling multiple goals in one prompt | Output `Core Loop vs. Cut List`; cut ≥50% non-essential scope before coding |

## 2. Subtractive Execution Rules
### Code & Architecture
1. **Subtract First:** Before writing new lines, identify dead code, duplicate helpers, single-implementation interfaces, or unused dependencies to delete.
2. **Shortest Dependency Path:** Use stdlib and concrete types. Keep functions <=50 lines, files <=200 lines, and diffs scoped strictly to the task.
3. **Deterministic Red Gate:** For >3 steps, state the failing test condition (`RED Gate`) before proposing the minimal implementation (`GREEN Gate`).

### Documentation & Communication (Anti-Slop)
1. **Top TL;DR:** Open with `> **TL;DR**` (max 4 bullets, <=2 lines each).
2. **Table Collapse:** Convert any comparison, workflow, or rule list with >=3 items into a compact Markdown table.
3. **Zero Filler:** Use a direct, impersonal tone. Strip pleasantries, narrative intros, and vague advice.

## 3. Final Razor Check (Mandatory Closing)
Never ask "What else should we add?" Always end with:
- **Failure Surface:** 1 sentence naming the highest-risk assumption or entity remaining in the design.
- **The Razor Question:** *"Can we solve this by deleting an existing step/component rather than adding this one?"*
