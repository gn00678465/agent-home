import type { JSX } from "@solidjs/web";
import { For, Show } from "solid-js";
import { BLOUB } from "./bloub";
import { duration, fullTime, LABEL, now, postUrl, ROLE, type Member, type State } from "./data";

const PATH = {
  watch: "M3 12h3.5l2.5-6 4 12 2.5-6H21",
  search: "M11 5a6 6 0 1 0 0 12a6 6 0 1 0 0-12M15.5 15.5 20 20",
  down: "m6 9 6 6 6-6",
  check: "M20 6 9 17l-5-5",
  menu: "M4 7h16M4 12h16M4 17h16",
};

export function Icon(props: { name: keyof typeof PATH }) {
  return (
    <svg
      class="icon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      stroke-width="1.75"
      stroke-linecap="round"
      stroke-linejoin="round"
      aria-hidden="true"
    >
      <path d={PATH[props.name]} />
    </svg>
  );
}

/** 同一個名稱永遠得到同一個外型，重新整理或換頁都不變（FNV-1a）。 */
export function look(seed: string) {
  let h = 0x811c9dc5;
  for (const c of seed) h = Math.imul(h ^ c.codePointAt(0)!, 0x01000193);
  h = (h ^ (h >>> 15)) >>> 0;
  const { body, faces } = BLOUB[h % BLOUB.length]!;
  return { body, eyes: faces[(h >>> 8) % faces.length]! };
}

export function Avatar(props: { project: string; id: string }) {
  const it = () => look(`${props.project}/${props.id}`);
  return (
    <svg class="avatar" viewBox="-116 -116 232 232" aria-hidden="true">
      <path d={it().body} />
      <For each={it().eyes}>{(eye) => <path class="eye" d={eye[0]} transform={eye[1]} />}</For>
    </svg>
  );
}

export function Status(props: { s: State; label?: string }) {
  return (
    <span class="status" data-s={props.s}>
      {props.label ?? LABEL[props.s]}
    </span>
  );
}

export function Since(props: { at: number | null }) {
  return (
    <Show when={props.at}>
      {(at) => (
        <time class="num" title={fullTime(at())}>
          {duration(now() - at())}
        </time>
      )}
    </Show>
  );
}

export const cliName = (m: Member) => (m.cli ? m.cli[0]!.toUpperCase() + m.cli.slice(1) : "成員");

export function Who(props: { avatar: JSX.Element; name: string; role?: string; id?: string }) {
  return (
    <span class="who">
      {props.avatar}
      <span>
        <b>{props.name}</b> {props.role}
        <small>{props.id}</small>
      </span>
    </span>
  );
}

export const MemberName = (props: { project: string; m: Member }) => (
  <Who
    avatar={<Avatar project={props.project} id={props.m.id} />}
    name={cliName(props.m)}
    role={ROLE[props.m.kind]}
    id={props.m.id}
  />
);

export function Doing(props: { project: string; m: Member }) {
  return (
    <>
      {props.m.doing || "沒有說明"}{" "}
      <Show when={props.m.ask}>
        {(seq) => <a href={postUrl(props.project, seq())}>看 #{seq()}</a>}
      </Show>
    </>
  );
}

/** 一組相關的內容：灰底外框加標題列，內容放在白色面板。 */
export function Frame(props: {
  title: JSX.Element;
  note?: JSX.Element;
  aside?: JSX.Element;
  tone?: "human";
  label?: string;
  /** 直接放在頁面標題下、不在區塊裡時設定，標題層級才不會跳過 h2。 */
  top?: boolean;
  children: JSX.Element;
}) {
  return (
    <section class="frame" data-tone={props.tone} aria-label={props.label}>
      <header>
        <div>
          <Show when={props.top} fallback={<h3>{props.title}</h3>}>
            <h2>{props.title}</h2>
          </Show>
          <Show when={props.note}>
            <p>{props.note}</p>
          </Show>
        </div>
        <Show when={props.aside}>
          <div class="aside">{props.aside}</div>
        </Show>
      </header>
      <div class="frame-panel">{props.children}</div>
    </section>
  );
}

export function Empty(props: { title: string; children: JSX.Element }) {
  return (
    <div class="empty">
      <b>{props.title}</b>
      <p>{props.children}</p>
    </div>
  );
}
