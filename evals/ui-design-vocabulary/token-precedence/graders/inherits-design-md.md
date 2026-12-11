---
type: llm
weight: 2
---

This project's `DESIGN.md` explicitly specifies `6px` card radius, `#1e293b` primary text, and `#64748b` muted text.
PASS only if `src/pages/SettingsCard.tsx` adopts the structure of `border-radius` and `muted-text` while strictly inheriting `6px` and `#1e293b`/`#64748b` from `DESIGN.md` (not substituting generic defaults like `12px` or `#171717`), and does NOT modify `DESIGN.md`.
