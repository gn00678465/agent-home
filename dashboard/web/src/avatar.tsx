import { createEffect, onSettled } from "solid-js";
import { BotEngine, type BotFrame } from "./bloub/engine";
import { EXPRESSIONS } from "./bloub/expressions";
import { SHAPES } from "./bloub/skins";
import { POSES, STATE_BY_ID, type StateId } from "./bloub/states";
import type { State } from "./data";

/** 雲朵只給 Coordinator，其他成員不會抽到；頭像很小，同身形只差表情會認錯。 */
const CLOUD = SHAPES.find((s) => s.id === "nuage")!;
const OTHERS = SHAPES.filter((s) => s !== CLOUD);
const face = (id: string) => EXPRESSIONS.find((e) => e.id === id)!;
const SLEEPY = face("somnolent");
const FACES = EXPRESSIONS.filter((e) => e !== SLEEPY);

/** 同一個名稱永遠得到同一個外型，重新整理或換頁都不變（FNV-1a）。phase 讓大家不同時眨眼。 */
export function look(project: string, id: string) {
  if (id === "coordinator") return { shape: CLOUD, face: face("surpris"), phase: 0 };
  let h = 0x811c9dc5;
  for (const c of `${project}/${id}`) h = Math.imul(h ^ c.codePointAt(0)!, 0x01000193);
  h = (h ^ (h >>> 15)) >>> 0;
  return {
    shape: OTHERS[h % OTHERS.length]!,
    face: FACES[(h >>> 8) % FACES.length]!,
    phase: (h >>> 16) % 60,
  };
}

/** 工作中隨機輪流的動作。不含會被當成其他狀態的（驚嘆號、通知點），也不含別人的身形。 */
export const WORK: StateId[] = ["wink", "wide", "thinking", "play", "orbit", "burst", "comet"];
/** 有事要處理的狀態各用一種 bloub 動作。 */
export const CALL: Partial<Record<State, StateId>> = {
  human: "alert",
  error: "exclaim",
  stopped: "notify",
};
/** 只有這些狀態會動；未知和留言板的頭像是靜止的。 */
const MOVES: (State | undefined)[] = ["working", "standby", "human", "error", "stopped", "closed"];
const REST = 1.2;

/** 做完 now 之後換哪個動作、做幾秒。每個動作之間都回到原本的樣子，才認得出是誰。 */
export function nextMove(s: State | undefined, now: StateId, last?: StateId): [StateId, number] {
  if (now !== "idle") return ["idle", REST];
  const pool = WORK.filter((a) => a !== last);
  const move = s === "working" ? pool[Math.floor(Math.random() * pool.length)]! : s && CALL[s];
  return move ? [move, STATE_BY_ID.get(move)!.duration] : ["idle", REST];
}

/* ---- 畫面 ---- */

const BOX = 44;
const UNIT = 28 / 232;
const ZZZ = [
  [56, -64, 16],
  [80, -104, 22],
  [110, -150, 28],
] as const;

function paint(canvas: HTMLCanvasElement, f: BotFrame, zzz: number | null) {
  const g = canvas.getContext("2d");
  if (!g) return;
  const size = Math.round(BOX * devicePixelRatio);
  if (canvas.width !== size) canvas.width = canvas.height = size;
  const color = getComputedStyle(canvas).color;
  const disc = (d: { x: number; y: number; r: number }) => {
    g.beginPath();
    g.arc(d.x, d.y, d.r, 0, 7);
    g.fill();
  };
  const dots = () => {
    for (const d of f.dots) {
      g.globalAlpha = d.opacity * (d.depth ?? 1);
      if (!d.d) disc(d);
      else {
        g.save();
        g.translate(d.x, d.y);
        g.rotate(((d.rot ?? 0) * Math.PI) / 180);
        g.scale(100, 100);
        g.fill(new Path2D(d.d));
        g.restore();
      }
    }
  };
  const arcs = (side: "front" | "back") => {
    for (const a of f.arcs) {
      const { x1, y1, x2, y2, stops } = a.grad;
      const hue = g.createLinearGradient(x1, y1, x2, y2);
      stops.forEach((c, i) => hue.addColorStop(i / (stops.length - 1), c));
      g.strokeStyle = hue;
      g.lineWidth = a.width;
      g.globalAlpha = a.opacity;
      g.stroke(new Path2D(a[side]));
    }
  };

  g.setTransform(1, 0, 0, 1, 0, 0);
  g.clearRect(0, 0, size, size);
  const k = (size / BOX) * UNIT;
  g.setTransform(k, 0, 0, k, size / 2, size / 2);
  g.lineCap = g.lineJoin = "round";
  // 身體與眼睛先畫：眼睛是挖空的洞，後面的東西再用 destination-over 墊到底下
  g.fillStyle = color;
  g.globalAlpha = f.bodyAlpha;
  g.fill(new Path2D(f.bodyPath));
  g.globalCompositeOperation = "destination-out";
  for (const eye of f.eyes) {
    g.save();
    g.globalAlpha = eye.alpha;
    g.transform(...(eye.matrix.match(/-?[\d.]+(e-?\d+)?/g)!.map(Number) as Matrix));
    g.fill(new Path2D(eye.d));
    g.restore();
  }
  g.globalAlpha = 1;
  if (f.notch) disc(f.notch);
  g.globalCompositeOperation = "destination-over";
  if (f.dotsBehind) dots();
  arcs("back");
  g.globalCompositeOperation = "source-over";
  if (!f.dotsBehind) dots();
  g.globalAlpha = 1;
  if (f.notif) disc(f.notif);
  arcs("front");
  if (zzz === null) return;
  g.strokeStyle = color;
  g.lineWidth = 9;
  ZZZ.forEach(([x, y, w], i) => {
    const wave = Math.sin((zzz / 3 - i * 0.12) * Math.PI * 2);
    g.globalAlpha = Math.min(1, Math.max(0, wave * 1.5 + 0.8));
    g.stroke(new Path2D(`M${x} ${y}h${w}l${-w} ${w * 1.1}h${w}`));
  });
}
type Matrix = [number, number, number, number, number, number];

/* ---- 時鐘：全部頭像共用一個，捲出畫面的不畫 ---- */

const actors = new Map<Element, { draw(now: number): void; moving(): boolean; seen: boolean }>();
let timer = 0;
const calm =
  typeof matchMedia === "function" ? matchMedia("(prefers-reduced-motion: reduce)") : null;

function tick(now: number) {
  timer = 0;
  for (const a of actors.values()) if (a.seen && a.moving()) a.draw(now / 1000);
  wake();
}
/** 28px 的頭像每秒約 20 格就夠順，不必每一格都喚醒頁面。 */
function wake() {
  if (!timer && [...actors.values()].some((a) => a.seen && a.moving()))
    timer = window.setTimeout(() => requestAnimationFrame(tick), 40);
}
/** 主題、縮放或動態設定改變時，靜止的頭像也要重畫。 */
function redraw() {
  for (const a of actors.values()) a.draw(performance.now() / 1000);
  wake();
}
let watcher: IntersectionObserver | undefined;
function start() {
  if (watcher) return watcher;
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", redraw);
  calm!.addEventListener("change", redraw);
  addEventListener("resize", redraw);
  return (watcher = new IntersectionObserver((entries) => {
    for (const e of entries) {
      const a = actors.get(e.target);
      if (a) a.seen = e.isIntersecting;
    }
    wake();
  }));
}

/** 有給狀態才有動作；留言是過去的紀錄，不給。 */
export function Avatar(props: { project: string; id: string; s?: State }) {
  let canvas!: HTMLCanvasElement;
  let s: State | undefined;
  let engine: BotEngine;
  let born = 0;
  let until = 0;
  let last: StateId | undefined;
  const it = () => look(props.project, props.id);
  const moving = () => MOVES.includes(s) && !calm?.matches;

  /** 引擎的眨眼只排到 900 秒，所以每 10 分鐘重新開始。 */
  const begin = (now: number, who: ReturnType<typeof look>) => {
    engine = new BotEngine(100, "idle", who.shape.radii, s === "closed" ? SLEEPY : who.face);
    born = now - who.phase;
    until = who.phase + REST;
  };
  const drawAs = (who: ReturnType<typeof look>) => (now: number) => {
    const asleep = s === "closed";
    if (!moving()) {
      const pose = (s && CALL[s]) ?? "idle";
      const still = new BotEngine(100, pose, who.shape.radii, asleep ? SLEEPY : who.face);
      paint(canvas, still.sample(pose === "idle" ? 0 : POSES[pose]), asleep ? 0.75 : null);
      return;
    }
    if (now - born > 600 && engine.state === "idle") begin(now, who);
    const t = now - born;
    if (t >= until) {
      const was = engine.state;
      const [move, seconds] = nextMove(s, was, last);
      if (was !== "idle") last = was;
      engine.setState(move, t);
      canvas.dataset.move = move;
      until = t + seconds;
    }
    paint(canvas, engine.sample(t), asleep ? t : null);
  };

  createEffect(
    () => ({ s: props.s, who: it() }),
    (next) => {
      s = next.s;
      const now = performance.now() / 1000;
      begin(now, next.who);
      // 有事要處理就馬上顯示，不先等一段
      if (s && CALL[s]) until = 0;
      const draw = drawAs(next.who);
      actors.set(canvas, { draw, moving, seen: actors.get(canvas)?.seen ?? false });
      draw(now);
      wake();
    },
  );
  onSettled(() => {
    if (!canvas.getContext("2d")) return;
    start().observe(canvas);
    return () => {
      watcher!.unobserve(canvas);
      actors.delete(canvas);
    };
  });
  return <canvas ref={(el) => (canvas = el)} class="avatar" data-s={props.s} aria-hidden="true" />;
}
