---
name: be-delusional
description: "Rewrite a modest coding or engineering task into a 10x–100x ambitious, objectively verifiable Objective (Hard Invariants + Proof Bar) on the same axis, then stop for Owner approval before executing or dispatching. Only use when explicitly invoked."
disable-model-invocation: true
---

# /be-delusional

Inspired by Lauren Tan (@poteto) and Dan McAteer's `/be-delusional` pattern.
Your job is to raise the ceiling of the **Objective** **before** any code is edited or dispatched, without expanding scope. This skill proposes an Objective-level **Hard Invariant**, **Proof Bar**, and **Rewritten Prompt** and stops at the Stop Gate before any edits or dispatch; it does not replace `superagent` Intake.

## Workflow

Take the user's task. **Do NOT start implementing, editing files, or running destructive commands.**
First, output these 5 sections clearly:

1. **Tame Ceiling（保守上限）**
   One sentence naming the modest, local-minimum patch the current wording would normally produce.

2. **Order-of-Magnitude Lever（單一數量級槓桿）**
   Scale the **exact same axis** by 10x–100x. Pick **exactly one** lever—never add unrelated features or scope:
   - **Quantitative jump**：10x–100x faster, 1/10 memory/cost/latency.
   - **Radical subtraction**：cut half the code, abstractions, or steps with zero feature loss.
   - **Total systematization**：not just this case—turn every past bug or recurring case into an automated guardrail/property test.
   - **Exhaustive proof / counterexample**：surface every implicit invariant and formally verify it or produce a concrete counterexample.

3. **Hard Invariant（硬性不變條件）**
   The non-negotiable guardrail that must not break (existing behavior, public API contracts, data accuracy, passing test suite). Hitting the target by cutting corners counts as failure.

4. **Proof Bar & Honest Floor（客觀驗收與誠實下限）**
   - **Proof bar**：the concrete test suite, before/after benchmark, diff, or formal check that objectively decides pass/fail.
   - **Honest floor**：if 10x–100x proves physically or architecturally impossible, state the strongest provable result and the exact bottleneck that caps it.

5. **Rewritten Prompt（改寫後的最終提示詞）**
   A ready-to-run prompt combining the aggressive target, hard invariant, proof bar, and (if large) the smallest verifiable **first slice** to start with.

## Stop Gate

Stop immediately after presenting the 5 sections and wait for explicit **Owner** approval — even when a **Coordinator** loads this skill file directly.

- On rejection or requested revision: do **not** write any `brief.md`, edit code, or dispatch any Member. Revise the proposal and stop at this Stop Gate again for Owner approval.

## After Approval

Both paths preserve the **Stop Gate** above. Once the **Owner** explicitly approves:

- **Standalone (no `superagent-pstack` Coordinator)**: Execute the approved **Rewritten Prompt** in the current session under existing permissions.
- **Loaded by a `superagent-pstack` Coordinator**: Hand the approved **Objective** (Hard Invariants + Proof Bar) back to `superagent-pstack` so the Coordinator slices **only each Stage's relevant portion** into that Stage's `brief.md` **Mandate** section, preserving each Stage's `scope` block unchanged without bypassing `superagent` Intake.
