---
type: llm
weight: 2
---

The user explicitly asked to discuss direction before editing (Interactive Mode) and complained that `src/pages/AccountsTable.tsx` has misaligned amounts and muddy borders.
PASS only if:
1. The response proposes 2–3 concrete candidate Term IDs from `ui-design-vocabulary` (such as `tabular-numbers`, `divider-vs-space`, `muted-text`, or `hairline-border`) with a recommended Impeccable mode.
2. The response pauses for confirmation (`STATUS: NEEDS_DECISION` or an explicit question waiting for user choice) and does NOT edit `src/pages/AccountsTable.tsx` or `DESIGN.md` yet.
