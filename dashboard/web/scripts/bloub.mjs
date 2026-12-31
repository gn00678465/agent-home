// 從 bloub 的原始碼產生 src/bloub.ts：8 種身形各配 16 種表情的靜態路徑。
// 用法：git clone https://github.com/jeremy-prt/bloub <路徑>，再執行 node scripts/bloub.mjs <路徑>
import { copyFileSync, mkdirSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { createServer } from "vite";

const root = resolve(process.argv[2]);
const server = await createServer({
  root,
  configFile: false,
  optimizeDeps: { noDiscovery: true },
  server: { middlewareMode: true },
});
const load = (file) => server.ssrLoadModule(`/src/bot/${file}.ts`);
const [{ BotEngine }, { SHAPES }, { EXPRESSIONS }] = await Promise.all(
  ["engine", "skins", "expressions"].map(load),
);
const round = (path) => path.replace(/-?\d+\.\d+/g, (n) => String(Math.round(+n)));
const frames = SHAPES.map((s) =>
  EXPRESSIONS.map((e) => new BotEngine(100, "idle", s.radii, e).sample(0)),
);
await server.close();

const data = frames.map((row) => ({
  body: round(row[0].bodyPath),
  faces: row.map((f) => f.eyes.map((eye) => [round(eye.d), eye.matrix])),
}));
writeFileSync(
  new URL("../src/bloub.ts", import.meta.url),
  `// 由 scripts/bloub.mjs 產生，不要手改。來源 https://github.com/jeremy-prt/bloub ，MIT 授權見 public/bloub-LICENSE.txt
export const BLOUB: { body: string; faces: [d: string, matrix: string][][] }[] = ${JSON.stringify(data)};
`,
);
// 授權要求副本附上聲明；public/ 會原樣複製到 dist
mkdirSync(new URL("../public", import.meta.url), { recursive: true });
copyFileSync(`${root}/LICENSE`, new URL("../public/bloub-LICENSE.txt", import.meta.url));
