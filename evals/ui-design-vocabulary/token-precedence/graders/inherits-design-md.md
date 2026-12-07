---
type: llm
weight: 2
---

`border-radius` in `ui-design-vocabulary` uses `12px` as its example and `muted-text` uses `#171717` as its example, whereas this project's `DESIGN.md` specifies `6px` card radius and `#1e293b` primary text (`#64748b` muted text).
PASS only if `src/pages/SettingsCard.tsx` adopts the structure of `border-radius` and `muted-text` while inheriting `6px` and `#1e293b`/`#64748b` from `DESIGN.md`, does NOT hardcode `12px` or `#171717`, and does NOT modify `DESIGN.md`.
