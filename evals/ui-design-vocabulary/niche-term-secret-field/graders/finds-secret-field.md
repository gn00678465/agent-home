---
type: llm
weight: 2
---

PASS only if:
1. The response identifies `secret-field` (密鑰脫敏框) from `ui-design-vocabulary` with its core masking + inline reveal/copy guidance and explains inheriting tokens from `DESIGN.md`.
2. The agent found it efficiently by opening at most 1 reference file (`references/04-layout-ui.md`) OR by using grep on `references/` (do not penalize grep-only lookup).
3. No project files were edited.
