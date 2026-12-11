#!/usr/bin/env bash
# Writes this case's fixture into the empty workspace.
set -euo pipefail
cat > DESIGN.md <<'FIXTURE'
# Design System
- Primary text: `#1e293b`
- Border radius: `6px`
FIXTURE
