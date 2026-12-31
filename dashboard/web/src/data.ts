import { createSignal, createStore, reconcile } from "solid-js";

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
  dir: string | null;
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
  lead: { s: State; doing: string; last: Last };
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
};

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
const [boards, setBoards] = createSignal<Record<string, Post[]>>({});
export { boards, down, state };

const last: Record<string, string> = {};
let boardOf: string | null = null;
let running: Promise<void> | null = null;

async function get(url: string) {
  const res = await fetch(url, { signal: AbortSignal.timeout(8000) });
  if (!res.ok) throw new Error(String(res.status));
  return res.text();
}

export function mergePosts(old: Post[], next: Post[]) {
  const known = new Map(old.map((p) => [p.seq, p]));
  return next.map((p) => known.get(p.seq) ?? p);
}

async function load() {
  const id = boardOf;
  try {
    const text = await get("/api/state");
    if (last.state !== text) {
      last.state = text;
      const next = JSON.parse(text) as { hc: boolean; projs: Project[] };
      setState((s) => {
        reconcile({ ready: true, ...next }, "id")(s);
      });
    }
    if (id && state.projs.some((p) => p.id === id && !p.error)) {
      const board = await get(`/api/board?p=${encodeURIComponent(id)}`);
      if (last[id] !== board) {
        last[id] = board;
        setBoards((b) => ({ ...b, [id]: mergePosts(b[id] ?? [], JSON.parse(board) as Post[]) }));
      }
    }
    setDown(false);
  } catch {
    setDown(true);
  }
}

export async function poll(): Promise<void> {
  const id = boardOf;
  running ??= load().finally(() => (running = null));
  await running;
  if (id !== boardOf) return poll();
}

/** 留言較多，只有留言板開著的專案才讀。 */
export function watchBoard(id: string | null) {
  boardOf = id;
  if (id) void poll();
}

export const active = () => state.projs.filter((p) => p.stages.length > 0 || p.error);
export const members = (p: Project) => p.stages.flatMap((s) => s.live);

export function summary(stages: Stage[]) {
  const n: Record<string, number> = {};
  for (const s of stages) {
    const key = s.live.length ? "進行中" : LABEL[s.s];
    n[key] = (n[key] ?? 0) + 1;
  }
  return ["進行中", "等人處理", "待合併", "閒置"]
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

export const fullTime = (ms: number) => new Date(ms).toLocaleString("zh-TW");

export function clock(ms: number) {
  const d = new Date(ms);
  const t = d.toLocaleTimeString("zh-TW", { hour: "2-digit", minute: "2-digit", hour12: false });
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
