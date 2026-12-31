import { render } from "@solidjs/web";
import { afterEach, expect, test, vi } from "vite-plus/test";
import { App } from "./app";
import { group } from "./board";
import { poll, type Post } from "./data";
import { rich } from "./rich";
import { CALL, look, nextMove, WORK } from "./avatar";

const post = (seq: number, stage = "a", round = 1): Post => ({
  seq,
  stage,
  round,
  attempt: 1,
  kind: "note",
  from: "impl",
  by: null,
  to: [],
  at: 0,
  text: `第 ${seq} 則`,
  clipped: false,
  refs: [],
});

afterEach(() => vi.unstubAllGlobals());

test("連續、同一 Stage 同一輪的留言放在一組", () => {
  const groups = group([post(1), post(2), post(3, "b"), post(4), post(5, "a", 2)]);
  expect(groups.map((g) => g.posts.map((p) => p.seq))).toEqual([[1, 2], [3], [4], [5]]);
});

const ids = Array.from({ length: 2000 }, (_, i) => look("p", `impl-${i}`));

test("成員外型固定，名稱不同時會散開", () => {
  expect(look("p", "impl-a")).toEqual(look("p", "impl-a"));
  expect(new Set(ids.map((l) => l.shape.id + l.face.id)).size).toBe(7 * 15);
});

test("Coordinator 的外型固定，其他成員不會用到", () => {
  const lead = look("p", "coordinator");
  expect(look("q", "coordinator")).toEqual(lead);
  expect(ids.some((l) => l.shape === lead.shape)).toBe(false);
});

test("頭像的動作由狀態決定，做完回到原樣", () => {
  expect(nextMove("human", "idle")[0]).toBe("alert");
  expect(nextMove("error", "idle")[0]).toBe("exclaim");
  expect(nextMove("stopped", "idle")[0]).toBe("notify");
  for (const s of ["standby", "unknown", "closed"] as const)
    expect(nextMove(s, "idle")[0]).toBe("idle");
  expect(nextMove("working", "orbit")[0]).toBe("idle");
});

test("工作中隨機輪流，不連續重複，也不會出現其他狀態的動作", () => {
  const seen = new Set<string>();
  for (let i = 0; i < 500; i++) {
    const [move] = nextMove("working", "idle", "orbit");
    expect(move).not.toBe("orbit");
    seen.add(move);
  }
  expect([...seen, "orbit"].sort()).toEqual([...WORK].sort());
  expect(WORK.filter((m) => Object.values(CALL).includes(m))).toEqual([]);
});

test("前面補進更早的留言時，同一組沿用原本的 key", () => {
  const keys = new Map<number, string>();
  const [before] = group([post(3), post(4)], keys);
  const after = group([post(1, "b"), post(2), post(3), post(4), post(5)], keys);
  expect(after.map((g) => g.posts.length)).toEqual([1, 4]);
  expect(after[1]!.key).toBe(before!.key);
});

test("留言內容只當文字顯示", () => {
  const root = document.createElement("div");
  const text =
    "<img src=x onerror=alert(1)> [x](javascript:alert(1)) **<b>粗</b>** #1 #9\n\n| a |\n|---|\n| `<i>` |";
  render(() => <>{rich(text, { project: "p", has: (n) => n === 1 })}</>, root);
  expect(root.querySelector("img, script, i")).toBeNull();
  expect([...root.querySelectorAll("a")].map((a) => a.getAttribute("href"))).toEqual([
    "/p/p/board#1",
  ]);
  expect(root.querySelector("td code")?.textContent).toBe("<i>");
});

test("狀態改變時只換文字，不重建該列", async () => {
  const reply = (s: string) => {
    const member = {
      id: "impl-1",
      cli: "claude",
      kind: "write",
      s,
      doing: "",
      round: 1,
      model: "",
      start: 1,
    };
    const stage = {
      id: "s1",
      goal: "g",
      round: 1,
      attempt: 1,
      live: [member],
      closed: [],
      s,
      why: "",
      scope: [],
      clash: [],
      dirs: [],
    };
    const lead = { s: "standby", doing: "", last: null, ref: null };
    const project = {
      id: "p",
      name: "P",
      stages: [stage],
      asks: [],
      posts: 0,
      lead,
      watch: { s: "off", every: 1, last: null },
    };
    vi.stubGlobal("fetch", async () => Response.json({ hc: true, projs: [project] }));
    return poll();
  };
  const root = document.body.appendChild(document.createElement("div"));
  render(() => <App />, root);
  await reply("working");
  await vi.waitFor(() => expect(root.querySelector(".row .status")?.textContent).toBe("工作中"));
  const row = root.querySelector(".row");
  await reply("human");
  await vi.waitFor(() => expect(root.querySelector(".row .status")?.textContent).toBe("等人處理"));
  expect(root.querySelector(".row")).toBe(row);
});

test("Stage 頁只突出使用中的成員，已關閉的收合，並說明上一輪為什麼沒通過", async () => {
  const member = (id: string, s: string, round: number, extra = {}) => ({
    id,
    cli: "claude",
    kind: "write",
    s,
    doing: "",
    model: "",
    start: 1,
    round,
    ...extra,
  });
  const closed = [member("rev", "closed", 1, { kind: "review", result: "FAIL", done: 7, end: 2 })];
  const stage = (id: string, live: object[], more: object[] = []) => ({
    id,
    goal: "g",
    round: 2,
    attempt: 1,
    live,
    closed: [...more, ...closed],
    s: live.length ? "working" : "idle",
    why: "",
    scope: [],
    clash: [],
    dirs: ["/a", "/b"],
  });
  const project = {
    id: "p",
    name: "P",
    asks: [],
    posts: 0,
    lead: {
      s: "standby",
      doing: "",
      last: null,
      ref: null,
    },
    watch: {
      s: "off",
      every: 1,
      last: null,
    },
    stages: [
      stage("busy", [member("impl", "working", 2)]),
      stage(
        "fixed",
        [member("impl2", "working", 2)],
        [member("rev2", "closed", 2, { kind: "review", result: "PASS", done: 9, end: 3 })],
      ),
      stage("done", []),
    ],
  };
  vi.stubGlobal("fetch", async () => Response.json({ hc: true, projs: [project] }));
  await poll();
  for (const [id, frames, open, why] of [
    ["busy", 1, false, "/p/p/board#7"],
    ["fixed", 1, false, undefined],
    ["done", 0, true, undefined],
  ] as const) {
    history.replaceState(null, "", `/p/p/${id}`);
    const root = document.body.appendChild(document.createElement("div"));
    const stop = render(() => <App />, root);
    await vi.waitFor(() => expect(root.querySelector("main h1")?.textContent).toBe(id));
    const main = root.querySelector("main")!;
    expect(main.querySelectorAll(".frame").length).toBe(frames);
    expect(main.querySelector("details")!.open).toBe(open);
    expect(main.querySelector(".state")!.textContent).toContain("第 2 輪");
    expect(main.querySelector(".state a")?.getAttribute("href")).toBe(why);
    expect([...main.querySelectorAll(".facts code")].map((c) => c.textContent)).toEqual([
      "/a",
      "/b",
    ]);
    stop();
    root.remove();
  }
});

test("同一位 Coordinator 帶幾個專案都只算一次，沒登記 terminal 的分開算", async () => {
  const project = (id: string, ref: string | null) => ({
    id,
    name: id,
    asks: [],
    posts: 0,
    lead: { s: "standby", doing: "", last: null, ref },
    watch: { s: "off", every: 1, last: null },
    stages: [
      {
        id: "s",
        goal: "",
        live: [],
        closed: [],
        s: "idle",
        why: "",
        scope: [],
        clash: [],
        dirs: [],
      },
    ],
  });
  const projs = [
    project("a", "hc:t1"),
    project("b", "hc:t1"),
    project("c", "hc:t2"),
    project("d", null),
    project("e", null),
  ];
  vi.stubGlobal("fetch", async () => Response.json({ hc: true, projs }));
  await poll();
  const root = document.body.appendChild(document.createElement("div"));
  const stop = render(() => <App />, root);
  await vi.waitFor(() => expect(root.querySelector(".tally")?.textContent).toBe("待命4"));
  stop();
  root.remove();
});
