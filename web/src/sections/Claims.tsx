import { ChevronDown, ChevronRight } from "lucide-react";
import { useState } from "react";
import { api } from "../api/client";
import type { ClaimsView, SubclaimCard } from "../api/types";
import { Chips } from "../components/Chip";
import { Query } from "../components/Query";
import { ConfidenceMeter, percent, StatusBadge } from "../components/status";
import { useCaseView } from "../hooks";
import { useCaseContext } from "./CaseLayout";

const BEARING: Record<string, string> = {
  against: "against the accused",
  for: "for the accused: tests an innocent explanation",
  neutral: "context",
};

/** "How this was concluded": written from computed values only. */
function Reasoning({ s, view }: { s: SubclaimCard; view: ClaimsView }) {
  const decides = (view.depends_on ?? []).filter((d) => d.changes.some((c) => c.startsWith(`${s.id} `)));
  return (
    <div className="reasoning-box stack" style={{ gap: 5 }}>
      <div>
        Support <span className="mono">{s.support.toFixed(2)}</span> from {s.independent_origins.for} independent origin(s);
        contradiction <span className="mono">{s.contradiction.toFixed(2)}</span> from {s.independent_origins.against}.
        Documents sharing an origin count once.
      </div>
      <div>
        Likelihood that it is true: <b>{s.likelihood_term}</b>{s.likelihood != null && ` (${percent(s.likelihood)})`}, computed.
      </div>
      {decides.map((d) => (
        <div key={d.origin.join()}>
          Without <span className="mono">{d.origin.join(", ")}</span>:{" "}
          {d.changes.filter((c) => c.startsWith(`${s.id} `)).join("; ").replaceAll(" -> ", " → ")}
        </div>
      ))}
      {!s.challenged && s.status === "supported" && <div>Nobody has yet looked for evidence against it.</div>}
    </div>
  );
}

export function ClaimCard({ s, view }: { s: SubclaimCard; view: ClaimsView }) {
  const [open, setOpen] = useState(false);
  return (
    <article className="claim-card" data-claim-status={s.status} data-testid={`claim-${s.id}`}>
      <div className="row">
        <span className="case-id-tag">{s.id}</span>
        {s.core && <span className="badge s-neutral">core</span>}
        <StatusBadge status={s.status} />
        {!s.challenged && s.status === "supported" && <span className="badge s-unknown">never challenged</span>}
        <span className="spacer" />
        <span className="faint">{BEARING[s.bearing]}</span>
      </div>

      <div className="claim-statement" dir="auto">{s.statement}</div>

      <div className="row small muted" style={{ gap: 14 }}>
        <span style={{ color: "var(--text)", fontWeight: 500 }}>{s.likelihood_term} true</span>
        <ConfidenceMeter level={s.confidence} />
      </div>

      {s.confidence !== "high" && s.confidence_reasons.length > 0 && (
        <div className="faint">
          Confidence capped by: {s.confidence_reasons.join("; ").replaceAll(" -> ", " → ")}
        </div>
      )}

      <div className="evidence-tray">
        <div className="evidence-col">
          <div className="faint">For ({s.independent_origins.for} origin{s.independent_origins.for === 1 ? "" : "s"})</div>
          <Chips ids={s.evidence.supports} />
        </div>
        <div className="evidence-col">
          <div className="faint">Against ({s.independent_origins.against} origin{s.independent_origins.against === 1 ? "" : "s"})</div>
          <Chips ids={s.evidence.contradicts} />
        </div>
        <div className="evidence-col">
          <div className="faint">Qualifying</div>
          <Chips ids={s.evidence.qualifies} />
        </div>
      </div>

      {s.expected_records.length > 0 && (
        <div className="small stack" style={{ gap: 6 }}>
          <div className="faint">Expected records</div>
          <div className="expected-list">
            {s.expected_records.map((r, i) => (
              <div key={i} className="expected-item">
                <div dir="auto">{r.description}</div>
                <div className="faint">
                  <span className="mono">{r.register_id}</span> — if absent it {r.absence_means === "supports" ? "supports" : "contradicts"} {s.id}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      <button
        className="btn ghost small"
        style={{ alignSelf: "flex-start", padding: "3px 6px", marginInlineStart: -6 }}
        onClick={() => setOpen(!open)}
        aria-expanded={open}
      >
        {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />} How this was concluded
      </button>
      {open && <Reasoning s={s} view={view} />}
    </article>
  );
}

const ORDER = ["supported", "contested", "partially_supported", "unverified", "contradicted"];

export function Claims() {
  const c = useCaseContext();
  const q = useCaseView(c.id, "claims", api.claims);
  const [coreOnly, setCoreOnly] = useState(false);
  const [bearing, setBearing] = useState("all");
  const [unchallenged, setUnchallenged] = useState(false);
  const [layout, setLayout] = useState<"cards" | "board">("cards");

  return (
    <Query q={q}>
      {(view) => {
        const shown = view.subclaims.filter(
          (s) => (!coreOnly || s.core)
            && (bearing === "all" || s.bearing === bearing)
            && (!unchallenged || (!s.challenged && s.status === "supported")),
        );
        return (
          <div className="stack">
            <div className="filter-bar">
              <label>
                <input type="checkbox" checked={coreOnly} onChange={(e) => setCoreOnly(e.target.checked)} /> core only
              </label>
              <label>
                bearing
                <select className="input" style={{ width: "auto" }} value={bearing} onChange={(e) => setBearing(e.target.value)}>
                  <option value="all">all</option>
                  <option value="against">against the accused</option>
                  <option value="for">innocent explanations</option>
                  <option value="neutral">context</option>
                </select>
              </label>
              <label>
                <input type="checkbox" checked={unchallenged} onChange={(e) => setUnchallenged(e.target.checked)} /> never challenged
              </label>
              <span className="faint">{shown.length} of {view.subclaims.length}</span>
              <span className="spacer" />
              <div className="segmented" role="group" aria-label="View layout">
                <button className={`btn ${layout === "cards" ? "primary" : ""}`} onClick={() => setLayout("cards")}>Cards</button>
                <button className={`btn ${layout === "board" ? "primary" : ""}`} onClick={() => setLayout("board")}>Board</button>
              </div>
            </div>

            {layout === "cards" ? (
              <div className="stack">{shown.map((s) => <ClaimCard key={s.id} s={s} view={view} />)}</div>
            ) : (
              <div className="board-grid">
                {ORDER.map((status) => {
                  const col = shown.filter((s) => s.status === status);
                  return (
                    <div key={status} className="board-col">
                      <div className="board-col-head">
                        <StatusBadge status={status} />
                        <span className="faint mono">{col.length}</span>
                      </div>
                      {col.map((s) => (
                        <div key={s.id} className="card small stack" style={{ gap: 6, padding: 10 }}>
                          <div className="row" style={{ gap: 6 }}>
                            <span className="mono">{s.id}</span>
                            {s.core && <span className="badge s-neutral">core</span>}
                          </div>
                          <div className="serif" style={{ fontSize: 14.5 }} dir="auto">{s.statement}</div>
                          <div className="row faint" style={{ gap: 8 }}>
                            <span>{s.likelihood_term}</span>
                            <span>{s.confidence} confidence</span>
                          </div>
                        </div>
                      ))}
                    </div>
                  );
                })}
              </div>
            )}
            {shown.length === 0 && <div className="empty">No sub-claim matches these filters.</div>}
          </div>
        );
      }}
    </Query>
  );
}
