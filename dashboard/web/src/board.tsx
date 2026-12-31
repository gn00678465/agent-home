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
  boards,
  boardUrl,
  clock,
  fullTime,
  POST_KIND,
  postUrl,
  watchBoard,
  type Post,
  type Project,
} from "./data";
import { ProjectFrame } from "./pages";
import { rich } from "./rich";
import { Avatar, Empty, Icon } from "./ui";

const ALL = "*";
const byline = (p: Post) => p.by ?? p.from;

export type Group = { key: string; stage: string; round: number; attempt: number; posts: Post[] };

/** 連續、同一 Stage 同一輪的留言放在一組。 */
export function group(posts: Post[]): Group[] {
  const out: Group[] = [];
  for (const p of posts) {
    const g = out.at(-1);
    if (g && g.stage === p.stage && g.round === p.round && g.attempt === p.attempt) g.posts.push(p);
    else
      out.push({ key: `${p.seq}`, stage: p.stage, round: p.round, attempt: p.attempt, posts: [p] });
  }
  return out;
}

export function matches(p: Post, word: string) {
  return `${p.from} ${p.stage} #${p.seq} ${p.kind} ${POST_KIND[p.kind] ?? ""} ${p.text}`
    .toLowerCase()
    .includes(word.toLowerCase());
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

function Feed(props: { p: Project; posts: Post[] }) {
  const location = useLocation();
  const navigate = useNavigate();
  const query = createMemo(() => new URLSearchParams(location.search));
  const stage = () => query().get("stage");
  const from = () => query().get("from");
  const [word, setWord] = createSignal("");
  const [searched, setSearched] = createSignal(false);
  const [tall, setTall] = createSignal<ReadonlySet<number>>(new Set());
  const [open, setOpen] = createSignal<ReadonlySet<number>>(new Set());

  const inStage = createMemo(() => props.posts.filter((p) => !stage() || p.stage === stage()));
  const shown = createMemo(() => inStage().filter((p) => !from() || byline(p) === from()));
  const groups = createMemo(() => group(shown()));
  const hits = createMemo(
    () =>
      new Set(
        shown()
          .filter((p) => !word() || matches(p, word()))
          .map((p) => p.seq),
      ),
  );
  const waiting = createMemo(() => new Set(props.p.asks.map((a) => a.seq)));
  const known = createMemo(() => new Set(props.posts.map((p) => p.seq)));
  const target = () => Number(location.hash.slice(1)) || null;
  const refs = { project: props.p.id, has: (seq: number) => known().has(seq) };

  // 進頁當下的「新留言」起點，停留期間不變
  const entered = seen.get(props.p.id) ?? props.posts.at(-1)?.seq ?? 0;
  const firstNew = createMemo(() =>
    stage() || from() || word() ? undefined : props.posts.find((p) => p.seq > entered)?.seq,
  );

  const count = (posts: Post[], key: (p: Post) => string) => {
    const n = new Map<string, number>();
    for (const p of posts) n.set(key(p), (n.get(key(p)) ?? 0) + 1);
    return n;
  };
  const stageOptions = createMemo(() => {
    const n = count(props.posts, (p) => p.stage);
    return [
      { value: ALL, label: `全部（${props.posts.length}）` },
      ...props.p.stages.map((s) => ({ value: s.id, label: `${s.id}（${n.get(s.id) ?? 0}）` })),
    ];
  });
  const fromOptions = createMemo(() => {
    const n = count(inStage(), byline);
    const picked = from();
    if (picked && !n.has(picked)) n.set(picked, 0);
    return [
      { value: ALL, label: `全部（${inStage().length}）` },
      ...[...n.keys()].sort().map((id) => ({ value: id, label: `${id}（${n.get(id)}）` })),
    ];
  });

  const measured = new Set<number>();
  let first = true;
  createEffect(
    () => [shown(), location.key] as const,
    ([posts]) => {
      const stick = first || atEnd();
      // 先全部量完再改樣式：邊量邊改會逐則重新排版整頁
      const add: number[] = [];
      for (const p of posts) {
        if (measured.has(p.seq)) continue;
        measured.add(p.seq);
        if ((document.querySelector(`#p${p.seq} .body`)?.scrollHeight ?? 0) > 168) add.push(p.seq);
      }
      if (!document.hidden) seen.set(props.p.id, props.posts.at(-1)?.seq ?? 0);
      const to = target();
      const wasFirst = first;
      first = false;
      queueMicrotask(() => {
        if (add.length) setTall((s) => new Set([...s, ...add]));
        if (to) setOpen((s) => new Set([...s, to]));
        flush();
        if (to) document.getElementById(`p${to}`)?.scrollIntoView({ block: "start" });
        else if (wasFirst && firstNew()) document.getElementById("new")?.scrollIntoView();
        else if (stick && !word()) toEnd();
      });
    },
  );

  const toggle = (seq: number) =>
    setOpen((s) => {
      const next = new Set(s);
      if (!next.delete(seq)) next.add(seq);
      return next;
    });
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
              timer = setTimeout(() => {
                setSearched(true);
                setWord(value);
              }, 120);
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
      <div class="feed" data-lazy={searched() ? "" : undefined}>
        <For each={groups()} keyed={(g) => g.key}>
          {(g) => (
            <section class="thread" hidden={!g().posts.some((p) => hits().has(p.seq))}>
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
                      hidden={!hits().has(p.seq)}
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
                        <div
                          class="body"
                          data-cut={
                            tall().has(p.seq) && !waiting().has(p.seq) && !open().has(p.seq)
                              ? ""
                              : undefined
                          }
                        >
                          <span class="kind" data-k={p.kind}>
                            {POST_KIND[p.kind] ?? p.kind}
                          </span>
                          {rich(p.text, refs)}
                        </div>
                        <Show when={tall().has(p.seq) && !waiting().has(p.seq)}>
                          <button
                            type="button"
                            class="link"
                            aria-expanded={open().has(p.seq) ? "true" : "false"}
                            onClick={() => toggle(p.seq)}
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
        <Show when={!hits().size}>
          <Show
            when={props.posts.length}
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
  return (
    <ProjectFrame page="board">
      {(p) => {
        onSettled(() => {
          watchBoard(p.id);
          return () => watchBoard(null);
        });
        return (
          <Show when={boards()[p.id]} fallback={<p class="muted">讀取中</p>}>
            {(posts) => <Feed p={p} posts={posts()} />}
          </Show>
        );
      }}
    </ProjectFrame>
  );
}
