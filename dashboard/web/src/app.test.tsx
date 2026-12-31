import { render } from "@solidjs/web";
import { afterEach, expect, test, vi } from "vite-plus/test";
import { App } from "./app";
import { group, matches } from "./board";
import { mergePosts, poll, type Post } from "./data";
import { rich } from "./rich";
import { look } from "./ui";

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
});

afterEach(() => vi.unstubAllGlobals());

test("連續、同一 Stage 同一輪的留言放在一組", () => {
  const groups = group([post(1), post(2), post(3, "b"), post(4), post(5, "a", 2)]);
  expect(groups.map((g) => g.posts.map((p) => p.seq))).toEqual([[1, 2], [3], [4], [5]]);
});

test("成員外型固定，名稱不同時會散開", () => {
  expect(look("p/impl-a")).toEqual(look("p/impl-a"));
  const seen = new Set(Array.from({ length: 200 }, (_, i) => JSON.stringify(look(`p/impl-${i}`))));
  expect(seen.size).toBeGreaterThan(80);
});

test("搜尋涵蓋編號、類型的中文名稱與內容", () => {
  expect(["#7", "進度", "第 7", "IMPL"].every((w) => matches(post(7), w))).toBe(true);
  expect(matches(post(7), "提問")).toBe(false);
});

test("更新留言時沿用舊物件，畫面上的留言才不會重建", () => {
  const old = [post(1)];
  const next = mergePosts(old, [post(1), post(2)]);
  expect(next[0]).toBe(old[0]);
  expect(next).toHaveLength(2);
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
    };
    const lead = { s: "standby", doing: "", last: null };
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
