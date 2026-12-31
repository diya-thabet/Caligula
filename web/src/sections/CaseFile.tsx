import { Download } from "lucide-react";
import { api } from "../api/client";
import { Checkpoint } from "../components/Checkpoint";
import { Markdown } from "../components/Markdown";
import { Query } from "../components/Query";
import { useCaseView } from "../hooks";
import { useCaseContext } from "./CaseLayout";

function download(name: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/markdown;charset=utf-8" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** Remove duplicate top-level POC blockquote & metadata line when rendering inside the UI shell
 * (the downloaded .md file keeps the complete self-contained document intact). */
function splitReport(markdown: string): { main: string; annexes: string | null } {
  const cleaned = markdown
    .replace(/^#\s+Case\s+[^\n]+\n+/m, "")
    .replace(/^>\s*\*\*PROOF OF CONCEPT[^\n]*\n+/m, "");
  const marker = "\n---\n\n# Annexes";
  const idx = cleaned.indexOf(marker);
  if (idx < 0) return { main: cleaned.trim(), annexes: null };
  return {
    main: cleaned.slice(0, idx).trim(),
    annexes: cleaned.slice(idx + "\n---\n\n".length).trim(),
  };
}

export function CaseFile() {
  const c = useCaseContext();
  const q = useCaseView(c.id, "report", api.report);
  return (
    <div className="stack" style={{ gap: 18 }}>
      {!c.restored && c.status === "in_review" && (
        <Checkpoint
          caseId={c.id}
          title="Sign off the case file"
          role="editor"
          actions={[{ label: "Sign off", primary: true, run: (note) => api.signOff(c.id, note) }]}
        >
          The case file is built by code from the evidence and is not edited by hand. Signing off records your name,
          the time and the ledger's head, so any later change to the record can be detected. Check the annexes and the
          summary's sentence check first.
        </Checkpoint>
      )}
      {c.sign_off && (
        <div className="alert info">
          <span>
            Approved by <b>{c.sign_off.by}</b> on {c.sign_off.at.slice(0, 16).replace("T", " ")}
            {c.sign_off.note && <> — {c.sign_off.note}</>}
          </span>
        </div>
      )}
      <Query q={q}>
        {(text) => {
          const { main, annexes } = splitReport(text);
          return (
            <div className="stack" style={{ gap: 16 }}>
              <div className="row" style={{ justifyContent: "flex-end" }}>
                <button className="btn" onClick={() => download(`${c.id}.md`, text)}>
                  <Download size={14} /> Download Markdown
                </button>
              </div>
              <article className="prose-folio"><Markdown text={main} /></article>
              {annexes && (
                <details className="disclosure">
                  <summary>
                    <b className="serif" style={{ fontSize: 16 }}>Technical annexes</b>
                    <span className="faint">Sub-claim scores, ACH matrices, full evidence quotes, expected records &amp; audit trail</span>
                  </summary>
                  <div className="disclosure-body">
                    <Markdown text={annexes} />
                  </div>
                </details>
              )}
            </div>
          );
        }}
      </Query>
    </div>
  );
}
