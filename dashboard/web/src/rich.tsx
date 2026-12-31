import type { JSX } from "@solidjs/web";
import { postUrl } from "./data";

/* 留言是不可信的文字：只組出固定幾種元素，內容一律當文字放入。 */

const TOKEN =
  /(`[^`]+`|\*\*[^*]+\*\*|https?:\/\/[^\s)<>「」，。、）]+|\[[^\]\n]+\]\([^)\s]+\)|@[a-z][\w-]+|#\d+)/;

export type Refs = { project: string; has: (seq: number) => boolean };

export function inline(text: string, refs: Refs): JSX.Element[] {
  return text
    .split(TOKEN)
    .filter(Boolean)
    .map((x) => {
      const link = /^\[(.+)\]\((.+)\)$/.exec(x);
      if (link) return <span title={link[2]}>{link[1]}</span>;
      if (/^`.+`$/.test(x)) return <code>{x.slice(1, -1)}</code>;
      if (/^\*\*.+\*\*$/.test(x)) return <b>{inline(x.slice(2, -2), refs)}</b>;
      if (/^https?:\/\//.test(x))
        return (
          <a href={x} target="_blank" rel="noreferrer">
            {x}
          </a>
        );
      if (/^@[a-z]/.test(x)) return <b>{x === "@router" ? "@coordinator" : x}</b>;
      if (/^#\d+$/.test(x) && refs.has(Number(x.slice(1))))
        return <a href={postUrl(refs.project, Number(x.slice(1)))}>{x}</a>;
      return x;
    });
}

const cells = (line: string) =>
  line
    .trim()
    .replace(/^\||\|$/g, "")
    .split(/(?<!\\)\|/)
    .map((x) => x.trim().replaceAll("\\|", "|"));

export function rich(text: string, refs: Refs): JSX.Element[] {
  const out: JSX.Element[] = [];
  const lines = text.split("\n");
  const item = (l: string) => /^\s*(?:[-*]|(\d+)[.)])\s+(.*)/.exec(l);
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i]!;
    if (/^\s*```/.test(line)) {
      const code: string[] = [];
      while (++i < lines.length && !/^\s*```/.test(lines[i]!)) code.push(lines[i]!);
      out.push(
        <pre tabindex="0">
          <code>{code.join("\n")}</code>
        </pre>,
      );
    } else if (/^\s*\|/.test(line) && /^\s*\|[\s:|-]+\|?\s*$/.test(lines[i + 1] ?? "")) {
      const head = cells(line);
      const rows: string[][] = [];
      i++;
      while (/^\s*\|/.test(lines[i + 1] ?? "")) rows.push(cells(lines[++i]!));
      out.push(
        <div class="scroll" tabindex="0">
          <table>
            <thead>
              <tr>
                {head.map((c) => (
                  <th>{inline(c, refs)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr>
                  {r.map((c) => (
                    <td>{inline(c, refs)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
    } else if (item(line)) {
      const start = item(line)![1];
      const items = [item(line)![2]!];
      for (let next; (next = item(lines[i + 1] ?? "")); i++) items.push(next[2]!);
      const list = items.map((x) => <li>{inline(x, refs)}</li>);
      out.push(start ? <ol start={Number(start)}>{list}</ol> : <ul>{list}</ul>);
    } else if (/^#{1,6} /.test(line)) {
      out.push(<p class="h">{inline(line.replace(/^#+ /, ""), refs)}</p>);
    } else if (line.trim()) {
      out.push(<p>{inline(line, refs)}</p>);
    }
  }
  return out;
}
