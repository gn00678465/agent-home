import { createSignal, createStore, reconcile, untrack } from "solid-js";

export type State =
  | "human"
  | "error"
  | "stopped"
  | "working"
  | "standby"
  | "unknown"
  | "tomerge"
  | "idle"
  | "closed";
export type Kind = "write" | "review" | "ui" | "coordinator" | "watch";
export type Member = {
  id: string;
  cli: string;
  kind: "write" | "review" | "ui";
  s: State;
  doing: string;
  round: number;
  model: string;
  start: number | null;
  end: number | null;
  done: number | null;
  ask: number | null;
  result: "PASS" | "FAIL" | "DONE" | null;
};
export type Stage = {
  id: string;
  goal: string;
  round: number;
  attempt: number;
  live: Member[];
  closed: Member[];
  s: State;
  why: string;
  scope: string[];
  clash: string[];
  gate: { pass: boolean; commit: string | null } | null;
  dirs: string[];
};
export type Last = { seq: number; text: string } | null;
export type Ask = { seq: number; from: string; stage: string; text: string };
export type Project = {
  id: string;
  name: string;
  error?: string;
  stages: Stage[];
  asks: Ask[];
  posts: number;
  /** ref：所在的 terminal。同一位 Coordinator 帶幾個專案時，各專案的 ref 相同。 */
  lead: { s: State; doing: string; last: Last; ref: string | null };
  watch: { s: "on" | "off" | "unknown"; every: number; last: Last };
};
export type Post = {
  seq: number;
  kind: string;
  from: string;
  by: string | null;
  to: string[];
  at: number;
  stage: string;
  round: number;
  attempt: number;
  text: string;
  clipped: boolean;
  refs: number[];
};
/** 留言板已載入的一段。older／newer：前後還有沒載入的留言。 */
export type Page = {
  posts: Post[];
  older: boolean;
  newer: boolean;
  last: number;
  total: number;
  stages: Record<string, number>;
  authors: Record<string, number>;
};
export type Filter = { stage: string | null; from: string | null; word: string };

export const LABEL: Record<State, string> = {
  human: "等人處理",
  error: "異常",
  stopped: "停下未回報",
  working: "工作中",
  standby: "待命",
  unknown: "未知",
  tomerge: "待合併",
  idle: "閒置",
  closed: "已關閉",
};
export const MEMBER_STATES: State[] = [
  "human",
  "error",
  "stopped",
  "working",
  "standby",
  "unknown",
];
const RANK: State[] = [...MEMBER_STATES, "idle", "tomerge"];
export const byRank = (a: { s: State }, b: { s: State }) => RANK.indexOf(a.s) - RANK.indexOf(b.s);
export const ROLE = { write: "實作", review: "審查", ui: "畫面驗收" };
export const POST_KIND: Record<string, string> = {
  brief: "派工",
  done: "回報",
  ask: "提問",
  answer: "答覆",
  note: "進度",
  alert: "警報",
  ruling: "裁定",
  objection: "異議",
};

/* ---- 伺服器狀態：每 2 秒取一次，內容沒變就不更新，畫面上的節點與捲動位置才不會動 ---- */

const [state, setState] = createStore<{ ready: boolean; hc: boolean; projs: Project[] }>({
  ready: false,
  hc: true,
  projs: [],
});
const [down, setDown] = createSignal(false);
const [page, setPage] = createSignal<Page | null>(null);
export { down, page, state };

let lastState = "";
let running: Promise<void> | null = null;

async function get(url: string) {
  const res = await fetch(url, { signal: AbortSignal.timeout(8000) });
  if (!res.ok) throw new Error(String(res.status));
  return res.text();
}

async function load() {
  try {
    const text = await get("/api/state");
    if (lastState !== text) {
      lastState = text;
      const next = JSON.parse(text) as { hc: boolean; projs: Project[] };
      setState((s) => {
        reconcile({ ready: true, ...next }, "id")(s);
      });
    }
    await loadBoard();
    setDown(false);
  } catch {
    setDown(true);
  }
}

export function poll(): Promise<void> {
  return (running ??= load().finally(() => (running = null)));
}

/* ---- 留言板：只載入看得到的一段，前後捲到了再讀 ---- */

let query: string | null = null; // 專案與篩選條件；null 是留言板沒開
let opening: string | null = null; // 還沒讀到的第一段。連不上時由下一次更新重試
let lastTail = "";

async function part(range: string) {
  const asked = query;
  const text = await get(`/api/board?${asked}${range}`);
  return asked === query ? text : null; // 條件在等待時換掉了，結果作廢
}

async function loadBoard() {
  if (query === null) return;
  if (opening !== null) {
    const range = opening;
    const text = await part(range);
    if (text === null || range !== opening) return;
    opening = null;
    lastTail = "";
    setPage(JSON.parse(text) as Page);
  } else if (!untrack(page)!.newer) {
    const text = await part(`&after=${untrack(page)!.posts.at(-1)?.seq ?? 0}`);
    if (text === null || text === lastTail || opening !== null) return;
    lastTail = text;
    join(JSON.parse(text) as Page, "newer");
  }
}

export function join(next: Page, side: "older" | "newer") {
  setPage((p) => {
    if (!p) return p;
    const known = new Set(p.posts.map((x) => x.seq));
    const more = next.posts.filter((x) => !known.has(x.seq));
    return side === "older"
      ? { ...p, posts: [...more, ...p.posts], older: next.older }
      : { ...next, posts: more.length ? [...p.posts, ...more] : p.posts, older: p.older };
  });
}

/** 開啟留言板或換條件。at：要直達的留言，沒給就從最新的開始。 */
export function openBoard(id: string, filter: Filter, at: number | null) {
  const q = new URLSearchParams({ p: id });
  if (filter.stage) q.set("stage", filter.stage);
  if (filter.from) q.set("from", filter.from);
  if (filter.word) {
    q.set("q", filter.word);
    for (const [kind, label] of Object.entries(POST_KIND))
      if (label.includes(filter.word)) q.append("kind", kind);
  }
  query = q.toString();
  opening = at ? `&at=${at}` : "";
  loadBoard().catch(() => setDown(true));
}

export function closeBoard() {
  query = opening = null;
  setPage(null);
}

/** before 在畫面更新前一刻執行，用來記住捲動位置。 */
export async function extend(side: "older" | "newer", before: () => void) {
  const p = untrack(page);
  if (!p?.[side] || opening !== null) return;
  const range = side === "older" ? `&before=${p.posts[0]!.seq}` : `&after=${p.posts.at(-1)!.seq}`;
  try {
    const text = await part(range);
    if (text === null || opening !== null) return;
    before();
    join(JSON.parse(text) as Page, side);
  } catch {
    setDown(true);
  }
}

export async function fullText(project: string, seq: number) {
  const q = new URLSearchParams({ p: project, seq: String(seq) });
  try {
    const post = JSON.parse(await get(`/api/post?${q}`)) as Post;
    setPage((p) => p && { ...p, posts: p.posts.map((x) => (x.seq === seq ? post : x)) });
  } catch {
    setDown(true);
  }
}

export const active = () => state.projs.filter((p) => p.stages.length > 0 || p.error);
export const members = (p: Project) => p.stages.flatMap((s) => s.live);

export function summary(stages: Stage[]) {
  const n: Record<string, number> = {};
  for (const s of stages) {
    const key = s.live.length ? "進行中" : LABEL[s.s];
    n[key] = (n[key] ?? 0) + 1;
  }
  return ["進行中", "等人處理", "異常", "待合併", "閒置"]
    .filter((k) => n[k])
    .map((k) => `${n[k]} 個${k}`)
    .join("，");
}

/** 同時有成員在做、File Scope 又重疊的 Stage。 */
export function overlapping(p: Project) {
  const run = p.stages.filter((s) => s.live.length);
  return run.filter((s) => s.clash.some((id) => run.some((x) => x.id === id))).map((s) => s.id);
}

/* ---- 時間 ---- */

const [now, setNow] = createSignal(Date.now());
export { now };

export function duration(ms: number) {
  const s = Math.max(0, ms / 1000);
  if (s < 60) return "不到 1 分";
  if (s < 3600) return `${Math.floor(s / 60)} 分`;
  if (s < 86400) return `${Math.floor(s / 3600)} 小時 ${Math.floor((s % 3600) / 60)} 分`;
  return `${Math.floor(s / 86400)} 天`;
}

// toLocaleString 每次都重建格式器，留言一多就占掉可觀的時間
const FULL = new Intl.DateTimeFormat("zh-TW", { dateStyle: "short", timeStyle: "medium" });
const CLOCK = new Intl.DateTimeFormat("zh-TW", {
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});
export const fullTime = (ms: number) => FULL.format(ms);

export function clock(ms: number) {
  const d = new Date(ms);
  const t = CLOCK.format(ms);
  return d.toDateString() === new Date().toDateString()
    ? t
    : `${d.getMonth() + 1}/${d.getDate()} ${t}`;
}

export function start() {
  void poll();
  setInterval(() => !document.hidden && void poll(), 2000);
  setInterval(() => setNow(Date.now()), 1000);
  document.addEventListener("visibilitychange", () => !document.hidden && void poll());
}

/* ---- 網址 ---- */

const enc = encodeURIComponent;
export const projectUrl = (id: string) => `/p/${enc(id)}`;
export const stageUrl = (id: string, stage: string) => `/p/${enc(id)}/${enc(stage)}`;
export const postUrl = (id: string, seq: number) => `/p/${enc(id)}/board#${seq}`;
export function boardUrl(id: string, stage?: string | null, from?: string | null) {
  const q = new URLSearchParams();
  if (stage) q.set("stage", stage);
  if (from) q.set("from", from);
  return `/p/${enc(id)}/board${q.size ? `?${q}` : ""}`;
}
