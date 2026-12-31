import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileUp, Inbox, Paperclip, Plus, X } from "lucide-react";
import { useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, ApiError } from "../api/client";
import type { QueueItem } from "../api/types";
import { ago, Query } from "../components/Query";
import { CaseStatusBadge, ConfidenceMeter, VerdictBadge } from "../components/status";
import { useUser } from "../hooks";

const ACCEPT_FILES = ".pdf,.png,.jpg,.jpeg,.webp,.tif,.tiff,.txt,.md,.csv,.json,.html,.htm";

export const APPROVAL_TARGET: Record<QueueItem["kind"], string> = {
  legal_review: "",
  plan_approval: "plan",
  scope: "suspicions",
  sign_off: "casefile",
};

const APPROVAL_LABEL: Record<QueueItem["kind"], string> = {
  legal_review: "Legal review of the claim",
  plan_approval: "Plan approval",
  scope: "Wider scope",
  sign_off: "Sign-off",
};

function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

function NewCase({ canInvestigate }: { canInvestigate: boolean }) {
  const [user] = useUser();
  const [claim, setClaim] = useState("");
  const [mode, setMode] = useState("investigate");
  const [poc, setPoc] = useState(true);
  const [files, setFiles] = useState<File[]>([]);
  const [dragging, setDragging] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();
  const client = useQueryClient();

  const open = useMutation({
    mutationFn: () =>
      files.length > 0
        ? api.openCaseWithAttachments(claim, mode, poc, files)
        : api.openCase(claim, mode, poc),
    onSuccess: (c) => {
      client.invalidateQueries({ queryKey: ["cases"] });
      navigate(`/cases/${encodeURIComponent(c.id)}`);
    },
  });

  const addFiles = (incoming: FileList | File[]) => {
    const next = [...files];
    for (const f of Array.from(incoming)) {
      if (!next.some((x) => x.name === f.name && x.size === f.size)) next.push(f);
    }
    setFiles(next.slice(0, 10));
  };

  const blocked = !canInvestigate
    ? "No model is configured on the server: new cases cannot be investigated. Replayed cases on the desk stay open for review."
    : !user
      ? "Say who you are (top right) first: it goes to the ledger."
      : null;

  const canSubmit = !blocked && (claim.trim().length > 0 || files.length > 0) && !open.isPending;
  const err = open.error instanceof ApiError ? open.error : null;

  return (
    <form className="intake-sticky stack" style={{ gap: 18 }} onSubmit={(e) => { e.preventDefault(); open.mutate(); }}>
      <div className="intake-lead stack" style={{ gap: 4 }}>
        <h2>New case</h2>
        <span className="faint">Every decision and source capture is recorded in the case ledger.</span>
      </div>
      <label className="field">
        <span className="small muted">Describe the claim to investigate (French, English or Arabic)</span>
        <textarea
          rows={4}
          dir="auto"
          value={claim}
          onChange={(e) => setClaim(e.target.value)}
          disabled={!canInvestigate}
          placeholder="تم إسناد الصفقة عدد 2026-017 بالتفاوض المباشر... / Le marché 2026-017..."
        />
      </label>

      <div className="stack" style={{ gap: 8 }}>
        <span className="small muted">Attach source documents (optional — parsed or OCR&apos;d automatically)</span>
        <div
          className={`dropzone ${dragging ? "is-dragging" : ""}`}
          onDragOver={(e) => { e.preventDefault(); if (canInvestigate) setDragging(true); }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            if (canInvestigate && e.dataTransfer.files.length) addFiles(e.dataTransfer.files);
          }}
        >
          <input
            ref={fileInputRef}
            type="file"
            multiple
            accept={ACCEPT_FILES}
            aria-label="Attach documents"
            disabled={!canInvestigate}
            style={{ display: "none" }}
            onChange={(e) => {
              if (e.target.files?.length) addFiles(e.target.files);
              e.target.value = "";
            }}
          />
          <button
            type="button"
            className="btn ghost small"
            disabled={!canInvestigate}
            onClick={() => fileInputRef.current?.click()}
          >
            <FileUp size={14} /> Drop or choose files
          </button>
          <span className="faint" style={{ fontSize: 11.5 }}>
            PDF, PNG/JPG/WEBP/TIFF (OCR: AR/FR/EN), TXT, CSV, JSON, HTML — max 15 MB
          </span>
        </div>

        {files.length > 0 && (
          <ul className="attached-list" aria-label="Attached files">
            {files.map((f, idx) => (
              <li key={`${f.name}-${idx}`} className="attached-item">
                <Paperclip size={13} style={{ color: "var(--accent)", flex: "none" }} />
                <span className="truncate small" title={f.name}>{f.name}</span>
                <span className="faint mono nowrap" style={{ fontSize: 11.5 }}>{formatBytes(f.size)}</span>
                <button
                  type="button"
                  className="btn ghost"
                  style={{ padding: "2px 4px" }}
                  aria-label={`Remove ${f.name}`}
                  onClick={() => setFiles(files.filter((_, i) => i !== idx))}
                >
                  <X size={13} />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="stack" style={{ gap: 12 }}>
        <label className="field small">
          <span className="muted">Mode</span>
          <select className="input" value={mode} onChange={(e) => setMode(e.target.value)}>
            <option value="investigate">Investigation</option>
            <option value="factcheck">Fact-check</option>
          </select>
        </label>
        <label
          className="row small muted"
          style={{ alignItems: "flex-start", gap: 8, cursor: "pointer" }}
          title="Cases needing legal review proceed, marked internal and not for publication"
        >
          <input
            type="checkbox"
            checked={poc}
            onChange={(e) => setPoc(e.target.checked)}
            style={{ marginTop: 3, accentColor: "var(--accent)" }}
          />
          <span>Proof of concept (internal only)</span>
        </label>
      </div>
      <div className="row">
        <button className="btn primary" type="submit" disabled={!canSubmit}>
          <Plus size={14} /> {open.isPending ? "Ingesting…" : "Open case"}
        </button>
      </div>
      {blocked && <div className="faint">{blocked}</div>}
      {open.isError && (
        <div className="alert bad stack" role="alert" style={{ gap: 6 }}>
          {err?.errors && err.errors.length > 0 ? (
            <>
              <b className="small">Attachment rejected</b>
              {err.errors.map((item, i) => (
                <div key={i} className="small">
                  <span className="mono">{item.filename}</span>{" "}
                  <span className="badge s-bad">{item.code.replaceAll("_", " ")}</span>{" "}
                  <span>{item.detail}</span>
                </div>
              ))}
            </>
          ) : (
            <span className="error-text small">{(open.error as Error).message}</span>
          )}
        </div>
      )}
    </form>
  );
}

export function Home() {
  const health = useQuery({ queryKey: ["health"], queryFn: api.health });
  const cases = useQuery({ queryKey: ["cases"], queryFn: api.cases, refetchInterval: 5000 });
  const approvals = useQuery({ queryKey: ["approvals"], queryFn: api.approvals, refetchInterval: 5000 });
  const caseCount = cases.data?.length ?? 0;
  const pendingCount = approvals.data?.length ?? 0;

  return (
    <main className="centre">
      <div className="home-shell">
        <div className="home-main">
          <header className="desk-head">
            <div>
              <h1>Investigation desk</h1>
              <div className="desk-sub">Evidence-first dossiers with chain-of-custody records and human checkpoints.</div>
            </div>
            <div className="desk-counts">
              <span><span className="stat-num">{caseCount}</span>{caseCount === 1 ? "case" : "cases"}</span>
              <span><span className="stat-num">{pendingCount}</span>awaiting review</span>
            </div>
          </header>

          <section className="stack" aria-labelledby="attention" style={{ gap: 10 }}>
            <h2 id="attention" className="desk-section-head">
              <Inbox size={16} style={{ color: "var(--accent)" }} /> Needs attention
              {pendingCount > 0 && <span className="badge s-pending">{pendingCount}</span>}
            </h2>
            <Query q={approvals}>
              {(items) => items.length === 0 ? (
                <div className="quiet-empty">Nothing waits for a person.</div>
              ) : (
                <div className="ledger-table-wrap">
                  <table>
                    <thead><tr><th>Case</th><th>Waiting for</th><th>Role</th><th>About</th></tr></thead>
                    <tbody>
                      {items.map((a, i) => (
                        <tr key={i}>
                          <td className="nowrap">
                            <Link className="mono" to={`/cases/${encodeURIComponent(a.case_id)}/${APPROVAL_TARGET[a.kind]}`}>
                              {a.case_id}
                            </Link>
                          </td>
                          <td style={{ fontWeight: 500 }}>{APPROVAL_LABEL[a.kind]}</td>
                          <td><span className="badge s-neutral">{a.role}</span></td>
                          <td className="muted">{a.about}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Query>
          </section>

          <section className="stack" aria-labelledby="cases" style={{ gap: 10 }}>
            <h2 id="cases" className="desk-section-head">Cases</h2>
            <Query q={cases}>
              {(list) => list.length === 0 ? (
                <div className="empty">
                  No case yet. Describe a claim on the right, or start the server with{" "}
                  <span className="mono">--replay fixtures/steg_synthetic</span> to review the synthetic case.
                </div>
              ) : (
                <div className="ledger-table-wrap">
                  <table>
                    <thead><tr><th>Case</th><th>Claim</th><th>Status</th><th>Assessment</th><th>Last activity</th></tr></thead>
                    <tbody>
                      {list.map((c) => (
                        <tr key={c.id}>
                          <td className="nowrap">
                            <Link className="mono" to={`/cases/${encodeURIComponent(c.id)}`}>{c.id}</Link>
                          </td>
                          <td className="case-title-cell" dir="auto">{c.claim || c.title}</td>
                          <td><CaseStatusBadge status={c.status} /></td>
                          <td>
                            {c.assessment ? (
                              <span className="stack" style={{ gap: 5 }}>
                                <VerdictBadge verdict={c.assessment.verdict} />
                                <span className="row small muted" style={{ gap: 8 }}>
                                  <span>{c.assessment.likelihood_term}</span>
                                  <ConfidenceMeter level={c.assessment.confidence} />
                                </span>
                              </span>
                            ) : <span className="faint">not yet</span>}
                          </td>
                          <td className="small muted nowrap">{ago(c.last_activity)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Query>
          </section>
        </div>

        <aside className="home-intake" aria-label="Open a new case">
          <NewCase canInvestigate={health.data?.can_investigate ?? false} />
        </aside>
      </div>
    </main>
  );
}
