import { useState } from "react";
import { api } from "../api/client";
import type { EvidenceItem } from "../api/types";
import { Chip } from "../components/Chip";
import { Query } from "../components/Query";
import { formatTnd, SourceIcon } from "../components/sources";
import { StatusBadge } from "../components/status";
import { useCaseView } from "../hooks";
import { useCaseContext } from "./CaseLayout";

function what(e: EvidenceItem): string {
  if (e.type === "quote") return `« ${e.quote} »`;
  if (e.type === "amount") return `${formatTnd(e.amount_tnd!)} (${e.role})`;
  return `nothing in ${e.register_name?.split(":")[0]} for « ${e.query} »`;
}

export function Evidence() {
  const c = useCaseContext();
  const q = useCaseView(c.id, "evidence", api.evidence);
  const [filter, setFilter] = useState("all");
  return (
    <Query q={q}>
      {({ items }) => {
        const shown = items.filter((e) => filter === "all" || (filter === "counts" ? e.counts : e.status === filter));
        return (
          <div className="stack">
            <div className="filter-bar">
              <span className="muted">
                <b style={{ color: "var(--text)" }}>{items.filter((e) => e.counts).length}</b> item(s) count;{" "}
                {items.filter((e) => e.status === "pending").length} pending review
              </span>
              <span className="spacer" />
              <select className="input" style={{ width: "auto" }} value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Filter">
                <option value="all">all ({items.length})</option>
                <option value="counts">counts</option>
                <option value="pending">pending review</option>
                <option value="disputed">disputed</option>
              </select>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Id</th>
                    <th>Sub-claim</th>
                    <th>Evidence</th>
                    <th>Source</th>
                    <th className="num">Weight</th>
                    <th>Review</th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((e, i) => (
                    <tr key={e.evidence_id ?? e.proposal_id ?? i}>
                      <td className="nowrap">
                        {e.evidence_id ? <Chip id={e.evidence_id} /> : <span className="chip missing">{e.proposal_id}</span>}
                      </td>
                      <td className="small nowrap">
                        {e.subclaim_id && (
                          <>
                            <span className="mono">{e.subclaim_id}</span>{" "}
                            <span className="muted">{e.relation}</span>
                          </>
                        )}
                      </td>
                      <td style={{ maxWidth: 440 }} dir="auto">
                        <span className={e.type === "quote" ? "serif" : ""}>{what(e)}</span>
                        {e.publisher_interest === "self_serving" && <span className="badge s-neutral" style={{ marginLeft: 6 }}>party</span>}
                        {e.publisher_interest === "against_interest" && <span className="badge s-neutral" style={{ marginLeft: 6 }}>concession</span>}
                      </td>
                      <td className="small">
                        <div className="row" style={{ gap: 6 }}>
                          <SourceIcon kind={e.source?.kind ?? e.type} />
                          <span style={{ fontWeight: 500 }}>{e.source ? e.source.publisher : e.register}</span>
                        </div>
                        {e.source && <div className="faint">{e.source.reliability}</div>}
                      </td>
                      <td className="small mono num">{e.weight != null ? e.weight.toFixed(2) : "–"}</td>
                      <td className="small">
                        <StatusBadge status={e.status} />
                        {e.review_note && <div className="faint" style={{ marginTop: 3 }}>{e.review_note}</div>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {shown.length === 0 && <div className="empty">No evidence matches this filter.</div>}
          </div>
        );
      }}
    </Query>
  );
}
