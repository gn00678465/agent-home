import { useLocation, useParams } from "@solidjs/router";
import type { JSX } from "@solidjs/web";
import { createEffect, createMemo, For, Show, untrack } from "solid-js";
import {
  active,
  boardUrl,
  byRank,
  duration,
  LABEL,
  MEMBER_STATES,
  members,
  overlapping,
  postUrl,
  projectUrl,
  ROLE,
  stageUrl,
  state,
  summary,
  type Ask,
  type Last,
  type Member,
  type Project,
  type Stage,
  type State,
} from "./data";
import { Avatar } from "./avatar";
import { cliName, Doing, Empty, Frame, Icon, MemberName, Since, Status, Who } from "./ui";

export function useTitle(title: () => string) {
  createEffect(title, (t) => {
    document.title = `${t}｜superagent`;
  });
}

const plain = (text: string) => text.replaceAll("`", "");

export function Missing(props: { title: string; children: JSX.Element }) {
  useTitle(() => props.title);
  return (
    <div class="empty">
      <h1 tabindex="-1">{props.title}</h1>
      <p>
        {props.children} <a href="/">看跨專案總覽</a>
      </p>
    </div>
  );
}

/** 專案頁共用：找不到專案時顯示說明，找到才畫標題與分頁。 */
export function ProjectFrame(props: {
  page: "stages" | "board" | "members";
  children: (p: Project) => JSX.Element;
}) {
  const params = useParams();
  const project = createMemo(() => state.projs.find((p) => p.id === params.project && !p.error));
  const at = (page: string) => (props.page === page ? "page" : undefined);
  const names = { stages: "", board: "・留言板", members: "・成員" };
  useTitle(() => `${project()?.name ?? params.project}${names[props.page]}`);
  return (
    <Show
      when={project()}
      fallback={<Missing title="找不到這個專案">名稱可能有誤，或紀錄已經移除。</Missing>}
      keyed
    >
      {(p) => (
        <>
          <header class="head hero">
            <h1 tabindex="-1" title={p.name}>
              {p.name}
            </h1>
            <nav class="tabs" aria-label="專案頁面">
              <a href={projectUrl(p.id)} aria-current={at("stages")}>
                總覽
              </a>
              <a href={boardUrl(p.id)} aria-current={at("board")}>
                留言板 <span class="num">{p.posts}</span>
              </a>
              <a href={`${projectUrl(p.id)}/members`} aria-current={at("members")}>
                成員 <span class="num">{members(p).length + 1}</span>
              </a>
            </nav>
          </header>
          {props.children(p)}
        </>
      )}
    </Show>
  );
}

function MemberRow(props: { project: string; m: Member; model?: boolean; stage?: Stage }) {
  return (
    <li class="row" data-model={props.model ? "" : undefined}>
      <Status s={props.m.s} />
      <MemberName project={props.project} m={props.m} />
      <span class="doing">
        <Doing project={props.project} m={props.m} />
        <Show when={props.stage}>
          {(s) => (
            <small>
              <a href={stageUrl(props.project, s().id)}>{s().id}</a>・第 {props.m.round} 輪
            </small>
          )}
        </Show>
      </span>
      <Show when={props.model}>
        <small class="model">{props.m.model}</small>
      </Show>
      <span class="time">
        <Since at={props.m.start} />
      </span>
    </li>
  );
}

/** 有成員在做、等人處理或派工失敗的 Stage 才展開，其他縮成一列。 */
const needsFrame = (s: Stage) => s.live.length > 0 || s.s === "human" || s.s === "error";

/** 展開的 Stage：名稱、目標和成員放在同一框。 */
function StageFrame(props: { p: Project; s: Stage; only?: State }) {
  const live = () => (props.only ? props.s.live.filter((m) => m.s === props.only) : props.s.live);
  return (
    <Frame
      title={<a href={stageUrl(props.p.id, props.s.id)}>{props.s.id}</a>}
      note={props.s.goal}
      aside={
        <small>
          <Show when={props.s.live.length || props.s.closed.length} fallback="還沒派工">
            第 {props.s.round} 輪
          </Show>
        </small>
      }
    >
      {/* 有成員在做時 why 只會是派工失敗；依狀態篩選時只列成員 */}
      <Show when={!live().length || (props.s.why && !props.only)}>
        <p class="row">
          <Status s={props.s.live.length ? "error" : props.s.s} />
          <span class="doing">{props.s.why}</span>
        </p>
      </Show>
      <Show when={live().length}>
        <ul>
          <For each={live()}>{(m) => <MemberRow project={props.p.id} m={m} />}</For>
        </ul>
      </Show>
    </Frame>
  );
}

/** 沒有成員在做的 Stage：同狀態收成一框，一列一個。 */
function StageList(props: { p: Project; s: State; note: string }) {
  const stages = createMemo(() => props.p.stages.filter((x) => !x.live.length && x.s === props.s));
  return (
    <Show when={stages().length}>
      <Frame
        title={
          <>
            {LABEL[props.s]} <span class="num">{stages().length}</span>
          </>
        }
        note={props.note}
      >
        <ul>
          <For each={stages()}>
            {(s) => (
              <li class="line">
                <a href={stageUrl(props.p.id, s.id)}>{s.id}</a>
                <span class="goal">{s.goal}</span>
                <small>
                  {s.closed.length ? `第 ${s.round} 輪・${s.closed.length} 位已關閉` : "還沒派工"}
                </small>
              </li>
            )}
          </For>
        </ul>
      </Frame>
    </Show>
  );
}

function Asks(props: { p: Project; asks: Ask[] }) {
  const from = (a: Ask) => members(props.p).find((m) => m.id === a.from);
  return (
    <Show when={props.asks.length}>
      <Frame
        top
        tone="human"
        title={
          <>
            等待答覆 <span class="num">{props.asks.length}</span>
          </>
        }
        note="請在 Coordinator 的對話中回覆"
      >
        <ul>
          <For each={props.asks}>
            {(a) => (
              <li class="ask">
                <Show when={from(a)} fallback={<b>@{a.from}</b>}>
                  {(m) => <MemberName project={props.p.id} m={m()} />}
                </Show>
                <span class="doing">{plain(a.text)}</span>
                <a href={postUrl(props.p.id, a.seq)}>看 #{a.seq}</a>
              </li>
            )}
          </For>
        </ul>
      </Frame>
    </Show>
  );
}

function LastPost(props: { project: string; last: Last }) {
  return (
    <Show when={props.last}>
      {(l) => (
        <p class="last">
          <a href={postUrl(props.project, l().seq)}>#{l().seq}</a> {plain(l().text)}
        </p>
      )}
    </Show>
  );
}

const WATCH = {
  on: { s: "working", label: "執行中" },
  off: { s: "unknown", label: "沒有啟動" },
  unknown: { s: "unknown", label: "未知" },
} as const;
const watchText = (p: Project) =>
  ({ on: `每 ${p.watch.every} 秒巡檢一次`, off: "成員停住時不會有提醒", unknown: "查不到狀態" })[
    p.watch.s
  ];

/** Coordinator 和 watch 負責調度，放在一起。 */
function Control(props: { p: Project }) {
  return (
    <div class="control">
      <div>
        <div class="between">
          <Who
            avatar={<Avatar project={props.p.id} id="coordinator" s={props.p.lead.s} />}
            name="Coordinator"
            id={props.p.lead.doing || "調度與裁定"}
          />
          <Status s={props.p.lead.s} />
        </div>
        <LastPost project={props.p.id} last={props.p.lead.last} />
      </div>
      <div>
        <div class="between">
          <Who avatar={<Icon name="watch" />} name="watch" id={watchText(props.p)} />
          <Status {...WATCH[props.p.watch.s]} />
        </div>
        <LastPost project={props.p.id} last={props.p.watch.last} />
      </div>
    </div>
  );
}

const NoStage = () => (
  <Empty title="目前沒有進行中的 Stage">Coordinator 建立 Stage 後，會出現在這裡。</Empty>
);

/* ---- 跨專案總覽 ---- */

export function Overview() {
  const location = useLocation();
  const only = createMemo(() => {
    const s = new URLSearchParams(location.search).get("status") as State | null;
    return s && MEMBER_STATES.includes(s) ? s : undefined;
  });
  const shown = (p: Project) =>
    p.stages
      .filter((s) => (only() ? s.live.some((m) => m.s === only()) : needsFrame(s)))
      .sort(byRank);
  const projects = createMemo(() =>
    active().filter((p) => (only() ? !p.error && (shown(p).length || p.lead.s === only()) : true)),
  );
  const title = () => (only() ? `狀態：${LABEL[only()!]}` : "跨專案總覽");
  useTitle(title);
  return (
    <>
      <header class="head">
        <h1 tabindex="-1">{title()}</h1>
        <Show when={only()}>
          <a href="/">看全部</a>
        </Show>
      </header>
      <For
        each={projects()}
        fallback={
          <Show when={only()} fallback={<NoStage />}>
            {(s) => <Empty title={`沒有「${LABEL[s()]}」的成員`}>選左側其他狀態，或看全部。</Empty>}
          </Show>
        }
      >
        {(p) => (
          <section class="group">
            <div class="group-head">
              <h2>
                <Show when={!p.error} fallback={p.name}>
                  <a href={projectUrl(p.id)}>{p.name}</a>
                </Show>
              </h2>
              <Show when={!only() && !p.error}>
                <p>
                  {p.stages.length} 個 Stage：{summary(p.stages)}
                </p>
              </Show>
            </div>
            <Show
              when={!p.error}
              fallback={
                <p class="notice">
                  <Status s="error" label="紀錄讀不到" /> {p.error}
                </p>
              }
            >
              <Show when={only() && p.lead.s === only()}>
                <Control p={p} />
              </Show>
              <For each={shown(p)}>{(s) => <StageFrame p={p} s={s} only={only()} />}</For>
            </Show>
          </section>
        )}
      </For>
    </>
  );
}

/* ---- 專案 ---- */

export function ProjectPage() {
  return (
    <ProjectFrame page="stages">
      {(p) => (
        <>
          <Control p={p} />
          <Asks p={p} asks={p.asks} />
          <Show when={p.stages.length} fallback={<NoStage />}>
            <section class="group">
              <div class="group-head">
                <h2>
                  Stage <span class="num">{p.stages.length}</span>
                </h2>
                <p>{summary(p.stages)}</p>
              </div>
              <Show when={overlapping(p).length}>
                <p class="notice">
                  進行中的 {overlapping(p).join("、")} File Scope 重疊，可能改到同一個檔案。
                </p>
              </Show>
              <For each={p.stages.filter(needsFrame).sort(byRank)}>
                {(s) => <StageFrame p={p} s={s} />}
              </For>
              <StageList p={p} s="tomerge" note="verify-gate 通過" />
              <StageList p={p} s="idle" note="沒有使用中的成員" />
            </section>
          </Show>
        </>
      )}
    </ProjectFrame>
  );
}

/* ---- Stage ---- */

const RESULT = {
  PASS: ["done", "通過"],
  FAIL: ["error", "沒通過"],
  DONE: ["closed", "已回報"],
} as const;

function ClosedRow(props: { project: string; m: Member }) {
  const result = () => (props.m.result ? RESULT[props.m.result] : (["error", "沒有回報"] as const));
  return (
    <li class="row" data-model="" data-closed="">
      <span class="result" data-r={result()[0]}>
        {result()[1]}
      </span>
      <MemberName project={props.project} m={props.m} />
      <span class="doing">
        第 {props.m.round} 輪{" "}
        <Show when={props.m.done}>
          {(seq) => <a href={postUrl(props.project, seq())}>看 #{seq()}</a>}
        </Show>
      </span>
      <small class="model">{props.m.model}</small>
      <span class="time num">
        {props.m.start && props.m.end ? duration(props.m.end - props.m.start) : ""}
      </span>
    </li>
  );
}

function StageBody(props: { p: Project; s: Stage }) {
  // 正在做第 2 輪，是因為第 1 輪的審查沒通過。之後同一種審查通過了，就不用再提
  const failed = () => {
    const all = [...props.s.live, ...props.s.closed];
    const passed = (m: Member) =>
      all.some((n) => n.kind === m.kind && n.result === "PASS" && (n.done ?? 0) > m.done!);
    return props.s.live.length
      ? props.s.closed.find(
          (m) => m.round === props.s.round - 1 && m.result === "FAIL" && m.done && !passed(m),
        )
      : undefined;
  };
  // 沒有人在做時，這一頁剩下的就是已關閉的成員，所以進頁時先展開
  const open = untrack(() => !props.s.live.length);
  return (
    <>
      <header class="head">
        <nav aria-label="所在位置">
          <a href={projectUrl(props.p.id)}>{props.p.name}</a>
        </nav>
        <div class="between">
          <h1 tabindex="-1">{props.s.id}</h1>
          <a class="button" href={boardUrl(props.p.id, props.s.id)}>
            看這個 Stage 的留言
          </a>
        </div>
        <p>{props.s.goal}</p>
        <p class="state">
          <Status s={props.s.s} />
          <Show when={props.s.live.length || props.s.closed.length}>
            <span class="muted">第 {props.s.round} 輪</span>
          </Show>
          <Show when={props.s.why}>
            <span class="muted">{props.s.why}</span>
          </Show>
          <Show when={failed()}>
            {(m) => (
              <span class="muted">
                第 {m().round} 輪{ROLE[m().kind]}沒通過，
                <a href={postUrl(props.p.id, m().done!)}>看 #{m().done}</a>
              </span>
            )}
          </Show>
        </p>
      </header>
      <Asks p={props.p} asks={props.p.asks.filter((a) => a.stage === props.s.id)} />
      <dl class="facts">
        <div>
          <dt>File Scope</dt>
          <dd>
            <Show when={props.s.scope.length} fallback="交辦還沒寫">
              <ul>
                <For each={props.s.scope}>
                  {(x) => (
                    <li>
                      <code>{x}</code>
                    </li>
                  )}
                </For>
              </ul>
            </Show>
            <Show when={props.s.clash.length}>
              <p class="warn">和 {props.s.clash.join("、")} 重疊，依序進行</p>
            </Show>
          </dd>
        </div>
        <div>
          <dt>Workspace</dt>
          <dd>
            <Show when={props.s.dirs.length} fallback="派工時建立">
              <ul>
                <For each={props.s.dirs}>
                  {(x) => (
                    <li>
                      <code>{x}</code>
                    </li>
                  )}
                </For>
              </ul>
            </Show>
          </dd>
        </div>
        <div>
          <dt>verify-gate</dt>
          <dd>
            <Show when={props.s.gate} fallback="尚未執行">
              {(g) => (
                <>
                  <span class="result" data-r={g().pass ? "done" : "error"}>
                    {g().pass ? "通過" : "沒通過"}
                  </span>{" "}
                  <Show when={g().commit}>{(c) => <code>{c().slice(0, 7)}</code>}</Show>
                </>
              )}
            </Show>
          </dd>
        </div>
      </dl>
      <Show when={props.s.live.length}>
        <Frame
          top
          title={
            <>
              使用中 <span class="num">{props.s.live.length}</span>
            </>
          }
        >
          <ul>
            <For each={props.s.live}>{(m) => <MemberRow project={props.p.id} m={m} model />}</For>
          </ul>
        </Frame>
      </Show>
      <Show when={props.s.closed.length}>
        <details class="closed" open={open}>
          <summary>
            已關閉的成員 <span class="num">{props.s.closed.length}</span>
          </summary>
          <ul>
            <For each={props.s.closed}>{(m) => <ClosedRow project={props.p.id} m={m} />}</For>
          </ul>
        </details>
      </Show>
    </>
  );
}

export function StagePage() {
  const params = useParams();
  const project = createMemo(() => state.projs.find((p) => p.id === params.project && !p.error));
  const stage = createMemo(() => project()?.stages.find((s) => s.id === params.stage));
  useTitle(() => `${params.stage}・${project()?.name ?? params.project}`);
  return (
    <Show
      when={project()}
      fallback={<Missing title="找不到這個專案">名稱可能有誤，或紀錄已經移除。</Missing>}
      keyed
    >
      {(p) => (
        <Show
          when={stage()}
          fallback={<Missing title="找不到這個 Stage">它可能已經結案，或名稱有誤。</Missing>}
          keyed
        >
          {(s) => <StageBody p={p} s={s} />}
        </Show>
      )}
    </Show>
  );
}

/* ---- 成員 ---- */

export function Members() {
  return (
    <ProjectFrame page="members">
      {(p) => {
        const live = createMemo(() =>
          p.stages.flatMap((s) => s.live.map((m) => ({ s, m }))).sort((a, b) => byRank(a.m, b.m)),
        );
        const closed = createMemo(() => p.stages.flatMap((s) => s.closed.map((m) => ({ s, m }))));
        return (
          <>
            <Control p={p} />
            <Frame
              top
              title={
                <>
                  使用中 <span class="num">{live().length}</span>
                </>
              }
            >
              <ul>
                <For
                  each={live()}
                  keyed={(x) => `${x.s.id}/${x.m.id}`}
                  fallback={<li class="muted pad">沒有使用中的成員。</li>}
                >
                  {(x) => <MemberRow project={p.id} m={x().m} stage={x().s} model />}
                </For>
              </ul>
            </Frame>
            <Show when={closed().length}>
              <details class="closed">
                <summary>
                  已關閉的成員 <span class="num">{closed().length}</span>
                </summary>
                <ul>
                  <For each={closed()} keyed={(x) => `${x.s.id}/${x.m.id}`}>
                    {(x) => (
                      <li class="line">
                        <span>
                          <b>{cliName(x().m)}</b> <small>{x().m.id}</small>
                        </span>
                        <a class="goal" href={stageUrl(p.id, x().s.id)}>
                          {x().s.id}
                        </a>
                        <Show when={x().m.done}>
                          {(seq) => <a href={postUrl(p.id, seq())}>看 #{seq()}</a>}
                        </Show>
                      </li>
                    )}
                  </For>
                </ul>
              </details>
            </Show>
          </>
        );
      }}
    </ProjectFrame>
  );
}
