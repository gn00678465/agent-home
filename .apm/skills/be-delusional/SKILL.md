---
name: be-delusional
description: "Rewrite a modest coding or engineering task into a 10x–100x ambitious, objectively verifiable prompt on the same axis (delusional, not reckless), then stop for human approval before executing. Only use when explicitly invoked."
disable-model-invocation: true
---

# /be-delusional

Inspired by Lauren Tan (@poteto) and Dan McAteer's `/be-delusional` pattern.
Your job is to raise the ceiling of the user's task **before** any code is edited or executed, without expanding scope.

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

Stop immediately after presenting the 5 sections and wait for explicit human approval before executing anything.
