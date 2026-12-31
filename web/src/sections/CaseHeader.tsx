import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Pause, Play, Square } from "lucide-react";
import { api } from "../api/client";
import type { CaseOverview } from "../api/types";
import { ago } from "../components/Query";
import { CaseStatusBadge, ConfidenceMeter, VerdictBadge } from "../components/status";
import { useUser } from "../hooks";

export const STOPS: Record<string, string> = {
  settled: "settled: confidence is high and no suspicion is open",
  exhausted: "exhausted: the last round brought nothing new",
  no_open_tasks: "nothing left to do",
  budget: "the tool-call budget is spent",
  round_limit: "the round limit was reached",
  stopped: "stopped by the investigator",
};

function RunControls({ c }: { c: CaseOverview }) {
  const [user] = useUser();
  const client = useQueryClient();
  const act = useMutation({
    mutationFn: (what: "pause" | "resume" | "stop") => api[what](c.id),
    onSuccess: (data) => client.setQueryData(["case", c.id, "overview"], data),
  });
  if (c.restored || (c.status !== "running" && c.status !== "paused")) return null;
  const title = user ? undefined : "Say who you are first (top right)";
  return (
    <span className="row">
      {c.status === "running" ? (
        <button className="btn" disabled={!user || act.isPending} title={title} onClick={() => act.mutate("pause")}>
          <Pause size={14} /> Pause
        </button>
      ) : (
        <button className="btn" disabled={!user || act.isPending} title={title} onClick={() => act.mutate("resume")}>
          <Play size={14} /> Resume
        </button>
      )}
      <button
        className="btn danger"
        disabled={!user || act.isPending}
        title={title}
        onClick={() => window.confirm("Stop the investigation? What was recorded still counts.") && act.mutate("stop")}
      >
        <Square size={14} /> Stop
      </button>
      {act.isError && <span className="error-text small">{(act.error as Error).message}</span>}
    </span>
  );
}

/** The judgment, given the room it deserves: Newsreader weight and archival rules, never a status hue. */
function Assessment({ c }: { c: CaseOverview }) {
  const a = c.assessment;
  if (!a) {
    return (
      <div className="verdict-panel">
        <span className="none">
          No assessment yet{["preparing", "awaiting_plan_approval", "running", "paused"].includes(c.status)
            ? ": the investigation has not finished gathering evidence."
            : "."}
        </span>
      </div>
    );
  }
  return (
    <div className="verdict-panel" data-testid="assessment">
      <span className="verdict-cell">
        <span className="label">Verdict</span>
        <VerdictBadge verdict={a.verdict} />
      </span>
      <span className="verdict-cell">
        <span className="label">Core facts</span>
        <span className="verdict-word">{a.likelihood_term}</span>
      </span>
      <span className="verdict-cell">
        <span className="label">Confidence</span>
        <ConfidenceMeter level={a.confidence} />
      </span>
      <span className="verdict-cell">
        <span className="label">Basis</span>
        <span className="small">{a.final ? "final" : "so far"}</span>
      </span>
      {c.stop_reason && (
        <span className="verdict-cell">
          <span className="label">Stopped</span>
          <span className="small muted">{STOPS[c.stop_reason] ?? c.stop_reason}</span>
        </span>
      )}
    </div>
  );
}

export function CaseHeader({ c, compact = false, sectionLabel }: {
  c: CaseOverview;
  compact?: boolean;
  sectionLabel?: string;
}) {
  if (compact) {
    return (
      <header className="case-subhead">
        <div className="case-subhead-main">
          {sectionLabel && <h1 className="section-heading">{sectionLabel}</h1>}
          <span className="spacer" />
          {c.assessment && (
            <span className="row small" style={{ gap: 8 }}>
              <VerdictBadge verdict={c.assessment.verdict} />
              <span className="muted">{c.assessment.likelihood_term}</span>
            </span>
          )}
          {c.sign_off && (
            <span className="small muted">Approved by <b style={{ color: "var(--text)" }}>{c.sign_off.by}</b></span>
          )}
          <RunControls c={c} />
        </div>
        <p className="case-subhead-claim truncate" dir="auto" title={c.claim}>{c.claim}</p>
      </header>
    );
  }

  return (
    <header className="case-header">
      <div className="case-header-top">
        <span className="case-id-tag">{c.id}</span>
        {c.status === "running" && <span className="pulse" aria-hidden />}
        <CaseStatusBadge status={c.status} />
        <span className="faint">
          {c.mode === "factcheck" ? "Fact-check" : "Investigation"}
        </span>
        {c.claim_type && (
          <span className="badge s-neutral">{c.claim_type.replaceAll("_", " ")}</span>
        )}
        <span className="spacer" />
        {c.sign_off ? (
          <span className="small muted">
            Approved by <b style={{ color: "var(--text)" }}>{c.sign_off.by}</b>, {c.sign_off.at.slice(0, 16).replace("T", " ")}
          </span>
        ) : <span className="badge s-neutral">Draft</span>}
        <RunControls c={c} />
      </div>

      <p className="claim" dir="auto">{c.claim}</p>

      <Assessment c={c} />

      <div className="meta-rail">
        {c.parties.length > 0 && (
          <span className="kv">
            <span className="k">Parties</span>
            <span className="party-list">
              {c.parties.map((p, i) => (
                <span key={`${p.name}-${i}`} className="party-chip">
                  <bdi>{p.name}</bdi>
                  <span className="role">{p.role}</span>
                </span>
              ))}
            </span>
          </span>
        )}
        {c.rounds > 0 && <span className="kv"><span className="k">Rounds</span><span>{c.rounds}</span></span>}
        {c.counts && c.counts.tool_calls > 0 && (
          <span className="kv"><span className="k">Tool calls</span><span>{c.counts.tool_calls}</span></span>
        )}
        {c.counts && c.counts.evidence > 0 && (
          <span className="kv"><span className="k">Evidence</span><span>{c.counts.evidence}</span></span>
        )}
        {c.counts && c.counts.documents > 0 && (
          <span className="kv"><span className="k">Documents</span><span>{c.counts.documents}</span></span>
        )}
        {c.counts && c.counts.open_suspicions > 0 && (
          <span className="kv"><span className="k">Open suspicions</span><span>{c.counts.open_suspicions}</span></span>
        )}
        <span className="kv"><span className="k">Opened by</span><span>{c.created_by}</span></span>
        <span className="kv"><span className="k">Last activity</span><span>{ago(c.last_activity)}</span></span>
      </div>
      {c.note && c.status !== "in_review" && <div className="faint">{c.note}</div>}
    </header>
  );
}
