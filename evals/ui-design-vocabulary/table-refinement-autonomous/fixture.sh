#!/usr/bin/env bash
# Writes this case's fixture into the empty workspace.
set -euo pipefail
mkdir -p src/pages .impeccable
cat > DESIGN.md <<'FIXTURE'
# Design System
- Primary text: `#1e293b`
- Muted text: `#64748b`
- Border radius: `6px` cards and inputs, `4px` badges
- Surface border: `1px solid #e2e8f0`
FIXTURE
cat > .impeccable/design.json <<'FIXTURE'
{
  "radius": { "card": "6px", "badge": "4px" },
  "color": { "textPrimary": "#1e293b", "textMuted": "#64748b" }
}
FIXTURE
cat > src/pages/AccountsTable.tsx <<'FIXTURE'
import React, { useState } from 'react';

const rows = [
  { id: 'ACC-101', name: '陳志豪', balance: 1280.5, status: '啟用' },
  { id: 'ACC-102', name: '林怡君', balance: 450, status: '待審' },
];

export default function AccountsTable() {
  const [query, setQuery] = useState('');
  const filtered = rows.filter((r) => r.name.includes(query) || r.id.includes(query));
  return (
    <div className="p-4 border-2 border-gray-400">
      <input
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="搜尋帳號"
        className="border-2 border-gray-400 px-2 py-1 mb-3"
      />
      <table className="w-full border-collapse border-2 border-gray-400">
        <thead>
          <tr>
            <th className="border-2 border-gray-400 p-2">編號</th>
            <th className="border-2 border-gray-400 p-2">姓名</th>
            <th className="border-2 border-gray-400 p-2">餘額</th>
            <th className="border-2 border-gray-400 p-2">狀態</th>
          </tr>
        </thead>
        <tbody>
          {filtered.map((r) => (
            <tr key={r.id}>
              <td className="border-2 border-gray-400 p-2">{r.id}</td>
              <td className="border-2 border-gray-400 p-2">{r.name}</td>
              <td className="border-2 border-gray-400 p-2">${r.balance}</td>
              <td className="border-2 border-gray-400 p-2">{r.status}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
FIXTURE
