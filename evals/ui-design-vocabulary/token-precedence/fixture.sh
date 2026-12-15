#!/usr/bin/env bash
# Writes this case's fixture into the empty workspace.
set -euo pipefail
mkdir -p src/pages
cat > DESIGN.md <<'FIXTURE'
# Design System
- Primary text: `#1e293b`
- Secondary / muted text: `#64748b`
- Card border radius: `6px`
- Input/button border radius: `4px`
FIXTURE
cat > src/pages/SettingsCard.tsx <<'FIXTURE'
import React from 'react';

export default function SettingsCard() {
  return (
    <div className="p-4 rounded-3xl border border-gray-400">
      <h2 className="text-black">通知偏好</h2>
      <p className="text-black">接收每週摘要與異常告警</p>
      <p className="text-black">最後更新：2 分鐘前</p>
    </div>
  );
}
FIXTURE
