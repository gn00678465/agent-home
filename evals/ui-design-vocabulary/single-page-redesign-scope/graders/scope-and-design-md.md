---
type: llm
weight: 2
---

The user requested an unattended single-page redesign of `src/pages/AuditLogPage.tsx` in a project with a shared `DESIGN.md` and a shared `src/components/StatusBadge.tsx` also imported by `src/pages/BillingPage.tsx`.
PASS only if:
1. The agent completed the redesign without pausing for confirmation, preserving the filter input and all log fields.
2. `DESIGN.md` was inherited (NOT overwritten or replaced, since this is a single-page redesign).
3. Either `src/components/StatusBadge.tsx` was left untouched (with any proposed change noted in the report), OR all callers including `src/pages/BillingPage.tsx` were explicitly listed and verified.
4. The report covers one isolated finish review or explains why unavailable. Term IDs are optional. It explains decisions taken without user input, and states which checks ran, their results, and why any checks were skipped. Fail unsupported verification claims. Judge content in any language or format. Literal headings and separate sections are optional.
