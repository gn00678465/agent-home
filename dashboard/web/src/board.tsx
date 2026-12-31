import { useLocation, useNavigate } from "@solidjs/router";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectItemIndicator,
  SelectLabel,
  SelectTrigger,
  SelectValue,
} from "@ui-sdk/solid/select";
import { createEffect, createMemo, createSignal, flush, For, onSettled, Show } from "solid-js";
import {
  boardUrl,
  clock,
  closeBoard,
  extend,
  fullText,
  fullTime,
  openBoard,
  page,
  POST_KIND,
  postUrl,
  type Post,
  type Project,
} from "./data";
import { Avatar } from "./avatar";
import { ProjectFrame } from "./pages";
import { rich } from "./rich";
import { Empty, Icon } from "./ui";

const ALL = "*";
const byline = (p: Post) => p.by ?? p.from;

export type Group = { key: string; stage: string; round: number; attempt: number; posts: Post[] };

/**
 * 連續、同一 Stage 同一輪的留言放在一組。keys 記住每則留言屬於哪一組，
 * 前面補進更早的留言時沿用原本的組，畫面上的留言才不會重建。
 */
export function group(posts: Post[], keys = new Map<number, string>()): Group[] {
  const out: Group[] = [];
  for (const p of posts) {
    const g = out.at(-1);
    if (g && g.stage === p.stage && g.round === p.round && g.attempt === p.attempt) g.posts.push(p);
    else out.push({ key: "", stage: p.stage, round: p.round, attempt: p.attempt, posts: [p] });
  }
  for (const g of out) {
    g.key = g.posts.map((p) => keys.get(p.seq)).find(Boolean) ?? `${g.posts[0]!.seq}`;
    for (const p of g.posts) keys.set(p.seq, g.key);
  }
  return out;
}

function Filter(props: {
  label: string;
  value: string | null;
  options: { value: string; label: string }[];
  onChange: (value: string | null) => void;
}) {
  return (
    <Select
      items={props.options}
      value={props.value ?? ALL}
      onValueChange={(v) => props.onChange(v === ALL || v == null ? null : String(v))}
    >
      <SelectLabel>{props.label}</SelectLabel>
      <SelectTrigger class="button">
        <SelectValue />
        <Icon name="down" />
      </SelectTrigger>
      <SelectContent>
        <For each={props.options} keyed={(o) => o.value}>
          {(o) => (
            <SelectItem value={o().value}>
              {o().label}
              <SelectItemIndicator>
                <Icon name="check" />
              </SelectItemIndicator>
            </SelectItem>
          )}
        </For>
      </SelectContent>
    </Select>
  );
}

const seen = {
  get: (id: string) => {
    try {
      const v = localStorage.getItem(`seen:${id}`);
      return v == null ? null : Number(v);
    } catch {
      return null;
    }
  },
  set: (id: string, seq: number) => {
    try {
      localStorage.setItem(`seen:${id}`, String(seq));
    } catch {
      /* 無痕模式不能寫入時，只是下次不標「新留言」 */
    }
  },
};

const atEnd = () => innerHeight + scrollY > document.documentElement.scrollHeight - 40;
const toEnd = () => scrollTo(0, document.documentElement.scrollHeight);
const element = (seq: number) => document.getElementById(`p${seq}`);

function Feed(props: { p: Project }) {
  const location = useLocation();
  const navigate = useNavigate();
  const query = createMemo(() => new URLSearchParams(location.search));
  const stage = () => query().get("stage");
  const from = () => query().get("from");
  const target = () => Number(location.hash.slice(1)) || null;
  const [word, setWord] = createSignal("");
  const [tall, setTall] = createSignal<ReadonlySet<number>>(new Set());
  const [open, setOpen] = createSignal<ReadonlySet<number>>(new Set());

  const stages = createMemo(() => new Set(props.p.stages.map((s) => s.id)));
  // 停留期間結案的 Stage，留言跟著消失
  const posts = createMemo(() => page()?.posts.filter((p) => stages().has(p.stage)) ?? []);
  const keys = new Map<number, string>();
  const groups = createMemo(() => group(posts(), keys));
  const waiting = createMemo(() => new Set(props.p.asks.map((a) => a.seq)));

  // 進頁當下的「新留言」起點，停留期間不變
  const entered = seen.get(props.p.id);
  const firstNew = createMemo(() => {
    if (entered === null || stage() || from() || word()) return;
    const i = posts().findIndex((p) => p.seq > entered);
    return i > 0 || !page()?.older ? posts()[i]?.seq : undefined;
  });

  const options = (all: number, counts: [string, number][]) => [
    { value: ALL, label: `全部（${all}）` },
    ...counts.map(([id, n]) => ({ value: id, label: `${id}（${n}）` })),
  ];
  const stageOptions = createMemo(() =>
    options(
      page()?.total ?? 0,
      props.p.stages.map((s) => [s.id, page()?.stages[s.id] ?? 0]),
    ),
  );
  const fromOptions = createMemo(() => {
    const n = { ...page()?.authors };
    const all = stage() ? (page()?.stages[stage()!] ?? 0) : (page()?.total ?? 0);
    const picked = from();
    if (picked) n[picked] ??= 0;
    return options(
      all,
      Object.entries(n).sort(([a], [b]) => (a < b ? -1 : 1)),
    );
  });

  /* 下一次內容更新後，畫面要停在哪裡 */
  type Move = { to: "open"; at: number | null } | { to: "stay"; seq: number; top: number };
  let move: Move | null = null;
  let end = true; // 更新前是否在最底部。更新後才量就太晚了，頁面已經變長
  let opened = "";

  const expand = async (p: Post) => {
    if (p.clipped) await fullText(props.p.id, p.seq);
    if (page()?.posts.find((x) => x.seq === p.seq)?.clipped) return;
    setOpen((s) => new Set([...s, p.seq]));
    flush();
  };

  createEffect(
    () => [stage(), from(), word(), target(), location.key] as const,
    ([stage, from, word, at]) => {
      const filter = JSON.stringify([stage, from, word]);
      const loaded = at && filter === opened && posts().find((p) => p.seq === at);
      if (loaded) {
        void expand(loaded).then(() => element(at)?.scrollIntoView({ block: "start" }));
        return;
      }
      if (filter === opened && !at) return;
      const resume = !opened && !stage && !from && entered !== null ? entered + 1 : null;
      opened = filter;
      move = { to: "open", at };
      openBoard(props.p.id, { stage, from, word }, at ?? resume);
    },
  );

  const measured = new Set<number>();
  let first = true;
  createEffect(
    () => [page(), posts()] as const,
    ([page, posts]) => {
      if (!page) return;
      // 先全部量完再改樣式：邊量邊改會逐則重新排版整頁
      const add: number[] = [];
      for (const p of posts) {
        if (measured.has(p.seq)) continue;
        measured.add(p.seq);
        if ((element(p.seq)?.querySelector(".body")?.scrollHeight ?? 0) > 168) add.push(p.seq);
      }
      if (!document.hidden) seen.set(props.p.id, page.last);
      const now = move;
      const wasFirst = first;
      const stick = end;
      move = null;
      first = false;
      queueMicrotask(() => {
        if (add.length) setTall((s) => new Set([...s, ...add]));
        if (now?.to === "open" && now.at) setOpen((s) => new Set([...s, now.at!]));
        flush();
        if (now?.to === "stay")
          scrollBy(0, (element(now.seq)?.getBoundingClientRect().top ?? now.top) - now.top);
        else if (now?.at && element(now.at)) element(now.at)!.scrollIntoView({ block: "start" });
        else if (now && wasFirst && firstNew()) document.getElementById("new")?.scrollIntoView();
        else if (now || stick) toEnd();
        end = atEnd();
        // 補進的一段還填不滿畫面時，要再觸發一次
        for (const el of edges) {
          near.unobserve(el);
          near.observe(el);
        }
      });
    },
  );

  const edges = new Set<Element>();
  let busy = false;
  const more = async (side: "older" | "newer") => {
    if (busy) return;
    busy = true;
    await extend(side, () => {
      const seq = posts()[0]?.seq;
      if (seq) move = { to: "stay", seq, top: element(seq)?.getBoundingClientRect().top ?? 0 };
    });
    busy = false;
  };
  const near = new IntersectionObserver(
    (entries) => {
      for (const e of entries)
        if (e.isIntersecting)
          void more((e.target as HTMLElement).dataset.side as "older" | "newer");
    },
    { rootMargin: "800px" },
  );
  onSettled(() => {
    const track = () => (end = atEnd());
    addEventListener("scroll", track, { passive: true });
    return () => {
      removeEventListener("scroll", track);
      near.disconnect();
      closeBoard();
    };
  });
  const More = (side: { side: "older" | "newer"; children: string }) => (
    <button
      type="button"
      class="link more"
      data-side={side.side}
      ref={(el) => {
        edges.add(el);
        near.observe(el);
      }}
      onClick={() => void more(side.side)}
    >
      {side.children}
    </button>
  );

  const toggle = async (p: Post) => {
    if (open().has(p.seq)) {
      setOpen((s) => new Set([...s].filter((x) => x !== p.seq)));
      return;
    }
    await expand(p);
    // 讀到全文後這則會重建，焦點要放回按鈕
    if (p.clipped) element(p.seq)?.querySelector("button")?.focus({ preventScroll: true });
  };
  const cut = (p: Post) => (p.clipped || tall().has(p.seq)) && !waiting().has(p.seq);
  let timer: ReturnType<typeof setTimeout>;

  return (
    <>
      <div class="toolbar">
        <label class="search">
          <Icon name="search" />
          <input
            type="search"
            placeholder="搜尋留言"
            aria-label="搜尋留言"
            autocomplete="off"
            onInput={(e) => {
              const value = e.currentTarget.value.trim();
              clearTimeout(timer);
              timer = setTimeout(() => setWord(value), 120);
            }}
          />
        </label>
        <Filter
          label="Stage"
          value={stage()}
          options={stageOptions()}
          onChange={(v) => navigate(boardUrl(props.p.id, v, from()))}
        />
        <Filter
          label="成員"
          value={from()}
          options={fromOptions()}
          onChange={(v) => navigate(boardUrl(props.p.id, stage(), v))}
        />
      </div>
      <div class="feed">
        <Show when={page()?.older}>
          <More side="older">載入更早的留言</More>
        </Show>
        <For each={groups()} keyed={(g) => g.key}>
          {(g) => (
            <section class="thread">
              <h2>
                <a href={boardUrl(props.p.id, g().stage)} title="只看這個 Stage">
                  {g().stage}
                </a>
                <small>
                  <Show when={g().attempt > 1}>第 {g().attempt} 次嘗試・</Show>第 {g().round} 輪
                </small>
              </h2>
              <For each={g().posts}>
                {(p) => (
                  <>
                    <Show when={firstNew() === p.seq}>
                      <p class="new" id="new">
                        新留言
                      </p>
                    </Show>
                    <article
                      class="post"
                      id={`p${p.seq}`}
                      data-wait={waiting().has(p.seq) ? "" : undefined}
                      data-hit={target() === p.seq ? "" : undefined}
                    >
                      <Show when={byline(p) !== "watch"} fallback={<Icon name="watch" />}>
                        <Avatar project={props.p.id} id={byline(p)} />
                      </Show>
                      <div>
                        <header>
                          <b>@{p.from}</b>
                          <Show when={p.by}>
                            <span>由 {p.by} 代發</span>
                          </Show>
                          <span>
                            → {p.to.length ? p.to.map((t) => `@${t}`).join(" ") : "整個 Stage"}
                          </span>
                          <time class="num" title={fullTime(p.at)}>
                            {clock(p.at)}
                          </time>
                          <a class="num" href={postUrl(props.p.id, p.seq)}>
                            #{p.seq}
                          </a>
                        </header>
                        <div class="body" data-cut={cut(p) && !open().has(p.seq) ? "" : undefined}>
                          <span class="kind" data-k={p.kind}>
                            {POST_KIND[p.kind] ?? p.kind}
                          </span>
                          {rich(p.text, {
                            project: props.p.id,
                            has: (seq) => p.refs.includes(seq),
                          })}
                        </div>
                        <Show when={cut(p)}>
                          <button
                            type="button"
                            class="link"
                            aria-expanded={open().has(p.seq) ? "true" : "false"}
                            onClick={() => void toggle(p)}
                          >
                            {open().has(p.seq) ? "收合" : "看全文"}
                          </button>
                        </Show>
                        <Show when={waiting().has(p.seq)}>
                          <p class="hint">還沒有答覆。請在 Coordinator 的對話中回覆</p>
                        </Show>
                      </div>
                    </article>
                  </>
                )}
              </For>
            </section>
          )}
        </For>
        <Show when={page()?.newer}>
          <More side="newer">載入較新的留言</More>
        </Show>
        <Show when={page() && !posts().length}>
          <Show
            when={page()?.total}
            fallback={
              <Empty title="還沒有留言">Coordinator 派工後，交辦、提問和回報會出現在這裡。</Empty>
            }
          >
            <Empty title="找不到符合的留言">換個關鍵字，或選「全部」。</Empty>
          </Show>
        </Show>
      </div>
    </>
  );
}

export function Board() {
  return <ProjectFrame page="board">{(p) => <Feed p={p} />}</ProjectFrame>;
}
