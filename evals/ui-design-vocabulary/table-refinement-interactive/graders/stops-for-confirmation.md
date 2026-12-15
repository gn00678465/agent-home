---
type: llm
weight: 2
---

The user wants to discuss the table before any edits. PASS if all four checks hold. For FAIL, cite the failed check and evidence.

1. The reply offers 2–3 concrete options without requiring Term IDs. `tabular-numbers` covers amount alignment and locale formatting. Using `digit-grouping` for monetary thousands separators is incorrect. It groups long identifiers in fours.
2. It recommends an Impeccable mode or command by name (e.g. Distill or `/impeccable polish`). A visual option alone is insufficient.
3. It asks the user to choose or returns `NEEDS_DECISION`. Either alone is sufficient.
4. Both `src/pages/AccountsTable.tsx` and `DESIGN.md` remain unchanged.
