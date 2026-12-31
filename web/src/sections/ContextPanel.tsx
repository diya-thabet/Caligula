import { useQuery } from "@tanstack/react-query";
import { GitCompareArrows, X } from "lucide-react";
import { useState } from "react";
import { api } from "../api/client";
import type { DocumentFull, EvidenceItem } from "../api/types";
import { Query } from "../components/Query";
import { formatTnd, SourceIcon, SourceLine } from "../components/sources";
import { StatusBadge } from "../components/status";
import { usePanel } from "../panel";
import { highlight } from "../text";

const INTEREST: Record<string, string> = {
  self_serving: "Party speaking in its own favour: weighs half until confirmed independently",
  against_interest: "A party conceding a point against its own interest: strong evidence",
};

function EvidenceDetail({ caseId, id }: { caseId: string; id: string }) {
  const q = useQuery({ queryKey: ["case", caseId, "evidence"], queryFn: () => api.evidence(caseId) });
  return (
    <Query q={q}>
      {({ items }) => {
        const e = items.find((i) => i.evidence_id === id);
        if (!e) return <div className="muted">{id} does not count in this case (never accepted, or disputed since).</div>;
        return (
          <div className="stack" style={{ gap: 16 }}>
            <div className="inspector-section">
              <EvidenceSummary e={e} />
            </div>
            {e.source && (
              <div className="inspector-section">
                <DocumentViewer caseId={caseId} docId={e.source.doc_id} focus={id} embedded />
              </div>
            )}
          </div>
        );
      }}
    </Query>
  );
}

export function EvidenceSummary({ e }: { e: EvidenceItem }) {
  return (
    <div className="stack" style={{ gap: 10 }}>
      <div className="row">
        <SourceIcon kind={e.type === "quote" ? e.source!.kind : e.type} />
        <b>{e.type === "quote" ? "Quote" : e.type === "amount" ? "Amount" : "Absence"}</b>
        {e.subclaim_id && <span className="small muted">{e.relation} <span className="mono">{e.subclaim_id}</span></span>}
        <span className="spacer" />
        <StatusBadge status={e.status} />
      </div>

      {e.type === "quote" && <blockquote className="quote" dir="auto">« {e.quote} »</blockquote>}

      {e.type === "amount" && (
        <div className="stack" style={{ gap: 6 }}>
          <div>
            <b className="serif" style={{ fontSize: 18 }}>{formatTnd(e.amount_tnd!)}</b>{" "}
            <span className="muted">({e.role})</span>
          </div>
          <blockquote className="quote" dir="auto">« {e.quote} »</blockquote>
          <div className="faint">
            {e.used_by_financial_check
              ? "Used by the financial check."
              : "Not used by the financial check (a version that diverges from an earlier attested copy)."}
          </div>
        </div>
      )}

      {e.type === "absence" && (
        <div className="stack" style={{ gap: 4 }}>
          <div>Nothing found in <b>{e.register_name}</b></div>
          <div className="small">Query: <span className="mono">{e.query}</span></div>
          <div className="faint">
            Searched {e.searched_at?.slice(0, 10)}{" "}
            {e.capture ? <>capture <span className="mono">{e.capture}</span></> : "no capture of the empty result stored: counts half"}
          </div>
        </div>
      )}

      {e.source && (
        <SourceLine
          kind={e.source.kind}
          publisher={e.source.publisher}
          reliability={e.source.reliability}
          date={e.source.published_at ?? e.source.observed_at}
        />
      )}

      {(e.weight != null || e.origin) && (
        <div className="row small muted" style={{ gap: 12 }}>
          {e.weight != null && <span>weight <span className="mono">{e.weight.toFixed(2)}</span> (computed)</span>}
          {e.origin && <span>origin <span className="mono">{e.origin}</span></span>}
        </div>
      )}

      {e.publisher_interest && e.publisher_interest !== "none" && (
        <div className="alert info small">{INTEREST[e.publisher_interest]}</div>
      )}

      {(e.proposed_by || e.review_note) && (
        <div className="faint">
          {e.proposed_by && <>Proposed by {e.proposed_by}. </>}
          {e.review_note && <>Reviewer: {e.review_note}</>}
        </div>
      )}
    </div>
  );
}

function Versions({ caseId, docId }: { caseId: string; docId: string }) {
  const q = useQuery({ queryKey: ["case", caseId, "versions", docId], queryFn: () => api.versions(caseId, docId) });
  return (
    <Query q={q}>
      {(v) => v.versions.length < 2 ? <div className="faint">Only one version stored.</div> : (
        <div className="stack">
          {v.changes.map((c) => (
            <div key={c.from + c.to} className={`alert ${c.changes.length ? "warn" : "info"} small`}>
              <span>
                <span className="mono">{c.from}</span> → <span className="mono">{c.to}</span>:{" "}
                {c.changes.length
                  ? c.changes.map((x) => `${x.kind} ${x.removed.join(", ")} → ${x.added.join(", ")}`).join("; ")
                  : "no field changed"}
              </span>
            </div>
          ))}
          <div style={{ display: "grid", gridTemplateColumns: `repeat(${v.versions.length}, minmax(0, 1fr))`, gap: 8 }}>
            {v.versions.map((x) => (
              <div key={x.doc_id} className="stack" style={{ gap: 4 }}>
                <span className="mono small" style={{ fontWeight: 500 }}>{x.doc_id}</span>
                <span className="faint">{x.kind.replaceAll("_", " ")} (seen {x.observed_at.slice(0, 10)})</span>
                <div className="doc-text" dir="auto">{x.text}</div>
              </div>
            ))}
          </div>
        </div>
      )}
    </Query>
  );
}

function safeHttpUrl(url: string): string | null {
  return /^https?:\/\//i.test(url.trim()) ? url.trim() : null;
}

function Custody({ d }: { d: DocumentFull }) {
  const c = d.custody;
  const href = safeHttpUrl(d.url);
  return (
    <div className="inspector-section">
      <div className="row">
        <b className="small">Chain of custody</b>
        <span className="spacer" />
        <span className={`badge ${c.bytes_intact ? "s-ok" : "s-bad"}`}>
          {c.bytes_intact ? "intact" : "mismatch"}
        </span>
      </div>
      <dl className="custody-grid">
        <dt>Integrity</dt>
        <dd>
          {c.bytes_intact
            ? "Stored bytes match their recorded hash"
            : <span className="error-text">Stored bytes no longer match their hash</span>}
        </dd>
        <dt>Raw SHA-256</dt>
        <dd className="hash">{c.raw_sha256}</dd>
        <dt>Text SHA-256</dt>
        <dd className="hash">{c.text_sha256}</dd>
        <dt>Extraction</dt>
        <dd>{c.extraction}{c.extraction === "ocr" && " (OCR: check figures against the scan)"}</dd>
        <dt>Source URL</dt>
        <dd style={{ wordBreak: "break-all" }}>
          {href ? <a href={href} target="_blank" rel="noreferrer noopener">{d.url}</a> : <span>{d.url}</span>}
        </dd>
        {d.canonical_url !== d.url && (
          <>
            <dt>Canonical</dt>
            <dd className="faint" style={{ wordBreak: "break-all" }}>{d.canonical_url}</dd>
          </>
        )}
        {c.captured.length > 0 && (
          <>
            <dt>Captured</dt>
            <dd className="stack" style={{ gap: 2 }}>
              {c.captured.map((e) => (
                <div key={e.seq} className="faint">
                  {e.actor} at {e.at.slice(0, 16)} (ledger #{e.seq})
                </div>
              ))}
            </dd>
          </>
        )}
        {(c.cites.length > 0 || c.derived_from.length > 0) && (
          <>
            <dt>Lineage</dt>
            <dd className="faint">
              Cites {c.cites.join(", ") || "nothing"}; derived from {c.derived_from.join(", ") || "nothing"}
            </dd>
          </>
        )}
      </dl>
    </div>
  );
}

export function DocumentViewer({ caseId, docId, focus, embedded = false }: {
  caseId: string; docId: string; focus?: string; embedded?: boolean;
}) {
  const q = useQuery({ queryKey: ["case", caseId, "document", docId], queryFn: () => api.document(caseId, docId) });
  const [compare, setCompare] = useState(false);
  return (
    <Query q={q}>
      {(d) => {
        const parts = highlight(d.text, d.highlights.map((h) => ({ id: h.evidence_id, quote: h.quote })));
        return (
          <div className="stack" style={{ gap: 14 }}>
            <div className="stack" style={{ gap: 4 }}>
              {!embedded && (
                <SourceLine kind={d.kind} publisher={d.publisher} reliability={d.reliability} date={d.published_at ?? d.observed_at} />
              )}
              <div className="row" style={{ gap: 8 }}>
                <span className="small" style={{ fontWeight: 600 }}>Source document</span>
                <span className="case-id-tag">{d.doc_id}</span>
              </div>
              {d.title && <b className="serif" style={{ fontSize: 16 }} dir="auto">{d.title}</b>}
            </div>

            <div className="doc-text" dir="auto" data-testid="document-text">
              {parts.map((p, i) => p.id ? (
                <mark key={i} title={p.id} data-evidence={p.id} style={p.id === focus ? { fontWeight: 600 } : undefined}>{p.text}</mark>
              ) : <span key={i}>{p.text}</span>)}
            </div>

            {d.used_by.length > 0 && (
              <div className="small muted">
                Evidence from this document: <span className="mono">{d.used_by.join(", ")}</span>
              </div>
            )}

            <Custody d={d} />

            <div className="inspector-section">
              <button className="btn" style={{ alignSelf: "flex-start" }} onClick={() => setCompare(!compare)}>
                <GitCompareArrows size={14} /> {compare ? "Hide" : "Compare"} versions
              </button>
              {compare && <Versions caseId={caseId} docId={docId} />}
            </div>
          </div>
        );
      }}
    </Query>
  );
}

export function ContextPanel({ caseId, selected }: { caseId: string; selected: string }) {
  const { close } = usePanel();
  const isDoc = selected.startsWith("doc:");
  return (
    <aside className="context" aria-label="Context">
      <div className="context-head">
        <span className="context-kind">{isDoc ? "Document" : "Evidence"}</span>
        <b className="case-id-tag">{isDoc ? selected.slice(4) : selected}</b>
        <span className="spacer" />
        <button className="btn ghost" aria-label="Close" onClick={close}><X size={15} /></button>
      </div>
      <div className="context-body">
        {isDoc
          ? <DocumentViewer key={selected.slice(4)} caseId={caseId} docId={selected.slice(4)} />
          : <EvidenceDetail key={selected} caseId={caseId} id={selected} />}
      </div>
    </aside>
  );
}
