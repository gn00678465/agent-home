import { createRouter, useLocation } from "@solidjs/router";
import { Tree, TreeGroup, TreeItem, TreeItemLabel } from "@ui-sdk/solid/tree";
import type { JSX } from "@solidjs/web";
import { createEffect, createMemo, createSignal, For, Show } from "solid-js";
import { Board } from "./board";
import {
  active,
  down,
  MEMBER_STATES,
  projectUrl,
  state,
  stageUrl,
  type Project,
  type State,
} from "./data";
import { Members, Missing, Overview, ProjectPage, StagePage } from "./pages";
import { Icon, Status } from "./ui";

/** 各狀態的成員數量。Coordinator 也算一位，帶幾個專案都只算一次。 */
function Tally() {
  const location = useLocation();
  const count = createMemo(() => {
    const n: Partial<Record<State, number>> = {};
    const leads = new Set<string>();
    for (const p of active()) {
      if (p.error) continue;
      const { s: lead, ref } = p.lead;
      const again = ref !== null && leads.has(ref);
      if (ref !== null) leads.add(ref);
      for (const s of [
        ...(again ? [] : [lead]),
        ...p.stages.flatMap((x) => x.live.map((m) => m.s)),
      ])
        n[s] = (n[s] ?? 0) + 1;
    }
    return n;
  });
  const picked = (s: State) => location.pathname === "/" && location.search === `?status=${s}`;
  return (
    <nav class="tally" aria-label="依狀態查看成員">
      <For each={MEMBER_STATES.filter((s) => count()[s] || picked(s))}>
        {(s) => (
          <a href={picked(s) ? "/" : `/?status=${s}`} aria-current={picked(s) ? "true" : undefined}>
            <Status s={s} />
            <span class="num">{count()[s] ?? 0}</span>
          </a>
        )}
      </For>
    </nav>
  );
}

function ProjectItem(props: { p: Project }) {
  return (
    <TreeItem value={projectUrl(props.p.id)}>
      <TreeItemLabel render={(label) => <a {...label} href={projectUrl(props.p.id)} />}>
        <b>{props.p.name}</b>
      </TreeItemLabel>
      <TreeGroup>
        <For each={props.p.stages}>
          {(s) => (
            <TreeItem value={stageUrl(props.p.id, s.id)}>
              <TreeItemLabel render={(label) => <a {...label} href={stageUrl(props.p.id, s.id)} />}>
                <span class="grow">{s.id}</span>
                <Status s={s.s} />
              </TreeItemLabel>
            </TreeItem>
          )}
        </For>
      </TreeGroup>
    </TreeItem>
  );
}

function Projects() {
  const location = useLocation();
  const open = createMemo(() => active().filter((p) => !p.error));
  const broken = createMemo(() => active().filter((p) => p.error));
  const quiet = createMemo(() => state.projs.filter((p) => !p.stages.length && !p.error));
  const current = () => location.pathname.replace(/\/(board|members)$/, "");
  return (
    <>
      <Tree
        class="tree"
        aria-label="專案與 Stage"
        mode="none"
        current={current()}
        expanded={open().map((p) => projectUrl(p.id))}
      >
        <For each={open()}>{(p) => <ProjectItem p={p} />}</For>
      </Tree>
      <For each={broken()}>
        {(p) => (
          <p class="broken">
            <b>{p.name}</b> <Status s="error" label="紀錄讀不到" />
          </p>
        )}
      </For>
      <Show when={quiet().length}>
        <details class="quiet">
          <summary>
            沒有進行中的專案 <span class="num">{quiet().length}</span>
          </summary>
          <For each={quiet()}>{(p) => <a href={projectUrl(p.id)}>{p.name}</a>}</For>
        </details>
      </Show>
    </>
  );
}

function Shell(props: { children?: JSX.Element }) {
  const location = useLocation();
  const [menu, setMenu] = createSignal(false);
  // 換頁後焦點放到標題，鍵盤和報讀軟體從新頁面開始；手機選單一併收起
  createEffect(
    () => location.pathname,
    () => {
      setMenu(false);
      requestAnimationFrame(() =>
        document.querySelector<HTMLElement>("main h1")?.focus({ preventScroll: true }),
      );
    },
    { defer: true },
  );
  const notice = () =>
    down()
      ? "連不到監看程式，畫面停在最後一次更新。請重新執行 python3 dashboard/server.py。"
      : state.ready && !state.hc
        ? "查不到 hc。狀態是最後一次巡檢的結果，可能已經過時。"
        : "";
  return (
    <>
      <a
        class="skip"
        href="#main"
        onClick={(e) => {
          e.preventDefault();
          document.getElementById("main")?.focus();
        }}
      >
        跳到內容
      </a>
      <aside data-open={menu() ? "" : undefined}>
        <div class="brand">
          <a href="/">superagent</a>
          <button
            type="button"
            class="button"
            aria-expanded={menu() ? "true" : "false"}
            aria-controls="projects"
            onClick={() => setMenu(!menu())}
          >
            <Icon name="menu" />
            專案
          </button>
        </div>
        <Tally />
        <div id="projects">
          <a
            class="all"
            href="/"
            aria-current={location.pathname === "/" && !location.search ? "page" : undefined}
          >
            跨專案總覽
          </a>
          <Projects />
        </div>
      </aside>
      <main id="main" tabindex="-1">
        <p class="notice" role="status" hidden={!notice()}>
          {notice()}
        </p>
        <Show when={state.ready} fallback={<p class="muted">{down() ? "" : "讀取中"}</p>}>
          {props.children}
        </Show>
      </main>
    </>
  );
}

const Router = createRouter({
  routes: [
    { path: "/", component: Overview },
    { path: "/p/:project", component: ProjectPage },
    { path: "/p/:project/board", component: Board },
    { path: "/p/:project/members", component: Members },
    { path: "/p/:project/:stage", component: StagePage },
    { path: "*404", component: () => <Missing title="沒有這個頁面">網址可能打錯了。</Missing> },
  ],
});

export const App = () => <Router>{(props) => <Shell>{props.children}</Shell>}</Router>;
