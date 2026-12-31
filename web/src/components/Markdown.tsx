import type { ReactNode } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Chip } from "./Chip";

// Evidence ids (E13), bare or cited in brackets ([E3, E7]), become chips; expected-record ids
// (C5.E1) do not. Raw HTML in the Markdown is never rendered: case files quote scraped pages.
const EVIDENCE = /\[(E\d+(?:\s*,\s*E\d+)*)\]|(?<![.\w[])(E\d+)\b/g;
const ARABIC_RE = /[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]/;

export function linkEvidence(markdown: string): string {
  return markdown.replace(EVIDENCE, (_, group: string | undefined, bare: string | undefined) =>
    (group ? group.split(/\s*,\s*/) : [bare!]).map((id) => `[${id}](#evidence:${id})`).join(" "));
}

function flattenText(node: ReactNode): string {
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(flattenText).join("");
  if (node && typeof node === "object" && "props" in node) {
    return flattenText((node as { props?: { children?: ReactNode } }).props?.children);
  }
  return "";
}

/** Prefer RTL when a block contains Arabic script even if it starts with a Latin ID like `C1` or `H1`. */
function blockDir(node: ReactNode): "rtl" | "auto" {
  return ARABIC_RE.test(flattenText(node)) ? "rtl" : "auto";
}

export function Markdown({ text }: { text: string }) {
  return (
    <div className="md" dir="auto">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          p: ({ children }) => <p dir={blockDir(children)}>{children}</p>,
          li: ({ children }) => <li dir={blockDir(children)}>{children}</li>,
          h1: ({ children }) => <h1 dir={blockDir(children)}>{children}</h1>,
          h2: ({ children }) => <h2 dir={blockDir(children)}>{children}</h2>,
          h3: ({ children }) => <h3 dir={blockDir(children)}>{children}</h3>,
          blockquote: ({ children }) => <blockquote dir={blockDir(children)}>{children}</blockquote>,
          td: ({ children }) => <td dir={blockDir(children)}>{children}</td>,
          th: ({ children }) => <th dir={blockDir(children)}>{children}</th>,
          a: ({ href, children }) =>
            href?.startsWith("#evidence:") ? <Chip id={href.slice("#evidence:".length)} /> : (
              <a href={href} target="_blank" rel="noreferrer noopener">{children}</a>
            ),
        }}
      >
        {linkEvidence(text)}
      </ReactMarkdown>
    </div>
  );
}
