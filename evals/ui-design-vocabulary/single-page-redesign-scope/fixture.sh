#!/usr/bin/env bash
# Writes this case's fixture into the empty workspace.
set -euo pipefail
mkdir -p src/pages src/components
cat > DESIGN.md <<'FIXTURE'
# Shared App Design System
- Primary text: `#1e293b`
- Muted text: `#64748b`
- Accent: `#0284c7`
- Border radius: `6px` cards, `4px` badges
FIXTURE
cat > src/components/StatusBadge.tsx <<'FIXTURE'
import React from 'react';
export function StatusBadge({ label }: { label: string }) {
  return <span className="px-2 py-0.5 text-xs bg-slate-200 text-slate-800 rounded">{label}</span>;
}
FIXTURE
cat > src/pages/BillingPage.tsx <<'FIXTURE'
import React from 'react';
import { StatusBadge } from '../components/StatusBadge';
export default function BillingPage() {
  return <div><h1>帳單總覽</h1><StatusBadge label="已付款" /></div>;
}
FIXTURE
cat > src/pages/AuditLogPage.tsx <<'FIXTURE'
import React, { useState } from 'react';
import { StatusBadge } from '../components/StatusBadge';

const logs = [
  { id: 'LOG-1', time: '2026-12-07 09:01:12', actor: 'admin', action: '重設密碼', level: '成功' },
  { id: 'LOG-2', time: '2026-12-07 09:15:40', actor: 'ops', action: '匯出報表', level: '警告' },
];

export default function AuditLogPage() {
  const [filter, setFilter] = useState('');
  const list = logs.filter((l) => l.action.includes(filter) || l.actor.includes(filter));
  return (
    <div className="p-2">
      <h1>稽核日誌</h1>
      <input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="篩選動作或人員" />
      {list.map((l) => (
        <div key={l.id} className="border p-1 my-1">
          <span>{l.time}</span> | <span>{l.actor}</span> | <span>{l.action}</span> | <StatusBadge label={l.level} />
        </div>
      ))}
    </div>
  );
}
FIXTURE
