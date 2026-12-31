// 把 bloub 的動作引擎複製到 src/bloub/。目前的版本是 b4bb3c1。
// 用法：git clone https://github.com/jeremy-prt/bloub <路徑>，再執行 node scripts/bloub.mjs <路徑>
import { copyFileSync, mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { createServer } from "vite";

const root = resolve(process.argv[2]);
const web = resolve(import.meta.dirname, "..");
mkdirSync(`${web}/src/bloub`, { recursive: true });
mkdirSync(`${web}/public`, { recursive: true });
for (const name of [
  "decor",
  "engine",
  "expressions",
  "face",
  "math",
  "profiles",
  "shape",
  "skins",
  "states",
])
  copyFileSync(`${root}/src/bot/${name}.ts`, `${web}/src/bloub/${name}.ts`);

// eyefit 原本在載入時計算整張眼睛位置表，會卡住畫面；這裡先算好，只留查表
const server = await createServer({
  root,
  configFile: false,
  optimizeDeps: { noDiscovery: true },
  server: { middlewareMode: true },
});
const load = (file) => server.ssrLoadModule(`/src/bot/${file}.ts`);
const [{ decalageDesYeux }, { SHAPES }, { EXPRESSIONS }, { STATES }] = await Promise.all(
  ["eyefit", "skins", "expressions", "states"].map(load),
);
const table = {};
for (const shape of SHAPES)
  for (const state of STATES.filter((s) => s.baseBody))
    for (const expr of state.baseFace ? [null, ...EXPRESSIONS] : [null]) {
      const { x, y } = decalageDesYeux(shape.radii, state.id, expr?.id ?? null);
      if (x || y) table[`${shape.id}|${state.id}|${expr?.id ?? ""}`] = { x, y };
    }
await server.close();
writeFileSync(
  `${web}/src/bloub/eyefit.ts`,
  `// 由 scripts/bloub.mjs 從 bloub 的 eyefit.ts 算出，不要手改。
import { SHAPES } from './skins'
import type { StateId } from './states'

type Offset = { x: number; y: number }
const NONE: Offset = { x: 0, y: 0 }
const TABLE: Record<string, Offset> = ${JSON.stringify(table)}
const NAMES = new Map(SHAPES.map((s) => [s.radii, s.id]))

export function decalageDesYeux(radii: number[] | null, state: StateId, expr: string | null): Offset {
  const key = \`\${radii && NAMES.get(radii)}|\${state}|\`
  return TABLE[key + (expr ?? '')] ?? (state === 'idle' || state === 'swirl' ? NONE : (TABLE[key] ?? NONE))
}
`,
);
// 授權要求副本附上聲明；public/ 會原樣複製到 dist
copyFileSync(`${root}/LICENSE`, `${web}/public/bloub-LICENSE.txt`);
