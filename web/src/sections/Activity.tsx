import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api/client";
import type { CaseEvent } from "../api/types";
import { Query } from "../components/Query";
import { STOPS } from "./CaseHeader";
import { useCaseContext } from "./CaseLayout";

/** A phase's detail in words; a round's summary comes as JSON from the team. */
function phaseDetail(phase: string, detail: string): string {
  if (phase !== "round") return detail;
  try {
    const r = JSON.parse(detail);
    const closed = Object.keys(r.tasks_closed ?? {}).length;
    const raised = (r.suspicions_raised ?? []).length;
    return `round ${r.round} closed: ${closed} task(s) done, ${r.new_accepted} new evidence item(s)`
      + (raised ? `, ${raised} suspicion(s) raised` : "")
      + `; ${String(r.verdict).replaceAll("_", " ")}, ${r.confidence} confidence`;
  } catch {
    return detail;
  }
}

const LIVE = new Set(["preparing", "running", "paused"]);

function describe(args: Record<string, any>): string {
  const keys = ["query", "doc_id", "subclaim_id", "task_id", "url", "canonical_url", "quote", "proposal_id", "outcome", "statement"];
  return keys.filter((k) => args[k] != null && args[k] !== "").map((k) => {
    const v = String(args[k]);
    return k === "quote" || k === "query" || k === "statement" ? `« ${v.slice(0, 90)}${v.length > 90 ? "…" : ""} »` : v;
  }).join(" · ");
}

/** A tool call as the engine saw it. Refusals by code are the engine working, not failures. */
function ToolCall({ e }: { e: CaseEvent }) {
  const refused = String(e.data.outcome ?? "").startsWith("error:");
  return (
    <div className="tool-row" data-testid="tool-call">
      <span className="faint mono">#{e.data.step}</span>
      <span className="mono" style={{ fontWeight: 500 }}>{e.data.tool}</span>
      <span className="muted" dir="auto" style={{ wordBreak: "break-word" }}>{describe(e.data.args ?? {})}</span>
      <span className={refused ? "faint" : "small"} dir="auto" style={{ wordBreak: "break-word" }}>
        {refused ? <>refused by code: {String(e.data.outcome).slice(7, 200)}</> : String(e.data.outcome ?? "").slice(0, 160)}
      </span>
    </div>
  );
}

/** How the case evolved, round by round: the record of what changed the assessment. */
function History({ caseId }: { caseId: string }) {
  const q = useQuery({ queryKey: ["case", caseId, "history"], queryFn: () => api.history(caseId) });
  if (!q.data || q.data.rounds.length === 0) return null;
  const h = q.data;
  return (
    <section className="stack" aria-label="How the case evolved" style={{ gap: 8 }}>
      <h3>How the case evolved</h3>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Round</th>
              <th>Specialists</th>
              <th className="num">Tasks done</th>
              <th className="num">New evidence</th>
              <th>Suspicions</th>
              <th>Assessment after</th>
            </tr>
          </thead>
          <tbody>
            {h.rounds.map((r) => (
              <tr key={r.round}>
                <td className="mono">{r.round}</td>
                <td className="small">{r.specialists.join(", ")}</td>
                <td className="small mono num">{Object.keys(r.tasks_closed).length}</td>
                <td className="mono num">{r.new_evidence}</td>
                <td className="small">
                  {[
                    ...r.suspicions_raised.map((s) => `${s} raised`),
                    ...Object.entries(r.suspicions_resolved).map(([s, st]) => `${s} ${st}`),
                  ].join(", ") || "–"}
                </td>
                <td className="small">{r.verdict.replaceAll("_", " ")}, {r.confidence} confidence</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {h.stop_explained && <div className="small muted">Stopped after {h.rounds.length} round(s): {h.stop_explained}.</div>}
    </section>
  );
}

export function Activity() {
  const c = useCaseContext();
  const q = useQuery({
    queryKey: ["case", c.id, "events"],
    queryFn: () => api.events(c.id),
    refetchInterval: LIVE.has(c.status) ? 2000 : false,
  });
  const [ledger, setLedger] = useState(false);

  return (
    <Query q={q}>
      {(events) => {
        const tools = events.filter((e) => e.kind === "tool");
        const rounds = [...new Set(tools.map((e) => e.data.round as number))].sort((a, b) => a - b);
        const others = events.filter((e) => e.kind !== "tool" && (ledger || e.kind !== "audit"));
        return (
          <div className="stack" style={{ gap: 16 }}>
            <div className="filter-bar">
              <span className="muted"><b style={{ color: "var(--text)" }}>{tools.length}</b> tool call(s)</span>
              {LIVE.has(c.status) && <span className="badge s-pending">{c.status === "paused" ? "paused" : "live"}</span>}
              <span className="spacer" />
              <label>
                <input type="checkbox" checked={ledger} onChange={(e) => setLedger(e.target.checked)} /> show ledger entries
              </label>
            </div>

            <History caseId={c.id} />

            <section className="card stack" style={{ gap: 6 }} aria-label="Progress">
              <b>Progress</b>
              {others.length === 0 && <span className="faint">Nothing yet.</span>}
              {others.map((e) => (
                <div key={e.seq} className="row small" style={{ gap: 10 }}>
                  <span className="faint mono">{e.at.slice(11, 19)}</span>
                  {e.kind === "status" && (
                    <span>
                      <b>{String(e.data.status).replaceAll("_", " ")}</b>
                      {e.data.note && <span className="muted"> — {STOPS[e.data.note] ?? e.data.note}</span>}
                    </span>
                  )}
                  {e.kind === "phase" && (
                    <span>
                      <span className="badge s-neutral">{e.data.phase}</span>{" "}
                      <span className="muted">{phaseDetail(e.data.phase, String(e.data.detail)).slice(0, 240)}</span>
                    </span>
                  )}
                  {e.kind === "error" && <span className="error-text">{e.data.error}</span>}
                  {e.kind === "audit" && (
                    <span className="muted"><span className="mono">{e.data.action}</span> by {e.data.actor}</span>
                  )}
                </div>
              ))}
            </section>

            {rounds.map((r) => {
              const inRound = tools.filter((e) => e.data.round === r);
              const agents = [...new Set(inRound.map((e) => e.data.agent as string))];
              return (
                <section key={r} className="stack" style={{ gap: 8 }} aria-label={`Round ${r}`}>
                  <h3 className="section-title">Round {r}</h3>
                  {agents.map((a) => {
                    const calls = inRound.filter((e) => e.data.agent === a);
                    return (
                      <details key={a} className="disclosure" open={LIVE.has(c.status)}>
                        <summary>
                          <b className="mono">{a}</b>
                          <span className="faint">{calls.length} call(s)</span>
                        </summary>
                        <div className="disclosure-body">
                          {calls.map((e) => <ToolCall key={e.seq} e={e} />)}
                        </div>
                      </details>
                    );
                  })}
                </section>
              );
            })}

            {tools.length === 0 && (
              <div className="empty">
                No agent has worked on this case in this server{c.status === "in_review" ? " (it was imported for review)" : ""}.
              </div>
            )}
          </div>
        );
      }}
    </Query>
  );
}
