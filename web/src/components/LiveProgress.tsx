import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, CheckCircle2, Circle, Loader2, RotateCcw } from "lucide-react";
import { useState } from "react";
import { api } from "../api/client";
import type { CaseEvent, CaseOverview } from "../api/types";
import { useUser } from "../hooks";

const ACTIVE = new Set(["preparing", "running", "paused"]);

type StageState = "done" | "active" | "pending" | "failed";

interface Stage {
  id: string;
  label: string;
  detail: string;
  state: StageState;
}

function summarizeToolArgs(args: Record<string, any> | undefined): string {
  if (!args) return "";
  for (const key of ["query", "url", "doc_id", "subclaim_id", "proposal_id", "task_id", "statement"]) {
    const val = args[key];
    if (val != null && String(val).trim()) {
      const s = String(val).trim();
      return s.length > 78 ? `${s.slice(0, 78)}…` : s;
    }
  }
  return "";
}

function computeStages(c: CaseOverview, events: CaseEvent[]): Stage[] {
  const auditActions = new Set(events.filter((e) => e.kind === "audit").map((e) => String(e.data.action ?? "")));
  const phases = events.filter((e) => e.kind === "phase").map((e) => String(e.data.phase ?? ""));
  const lastPhase = phases.at(-1) ?? "";
  const toolEvents = events.filter((e) => e.kind === "tool");

  const intakeDone = auditActions.has("intake") || c.claim_type !== null
    || !["preparing", "failed"].includes(c.status);
  const decompDone = auditActions.has("decomposition") || c.counts !== null;
  const planDone = ["awaiting_plan_approval", "running", "paused", "in_review", "approved"].includes(c.status)
    || auditActions.has("plan_approved")
    || (c.status === "failed" && (c.counts?.tool_calls ?? 0) > 0);
  const hasCollected = toolEvents.some((e) => e.data.agent !== "reviewer") || (c.counts?.documents ?? 0) > 0;
  const reviewStarted = phases.includes("review") || toolEvents.some((e) => e.data.agent === "reviewer");
  const finished = c.status === "in_review" || c.status === "approved";

  let activeIdx = -1;
  if (c.status === "preparing") {
    activeIdx = !intakeDone ? 0 : !decompDone ? 1 : 2;
  } else if (c.status === "awaiting_legal_review") {
    activeIdx = 0;
  } else if (c.status === "awaiting_plan_approval") {
    activeIdx = 2;
  } else if (c.status === "running" || c.status === "paused") {
    activeIdx = lastPhase === "review" ? 4 : lastPhase === "verdict" ? 5 : 3;
  }

  let failedIdx = -1;
  if (c.status === "failed") {
    failedIdx = !intakeDone ? 0 : !decompDone ? 1 : !planDone ? 2 : reviewStarted ? 4 : 3;
  }

  const raw: { id: string; label: string; done: boolean; detail: string }[] = [
    { id: "intake", label: "Intake", done: intakeDone, detail: c.claim_type ? c.claim_type.replaceAll("_", " ") : "policy triage" },
    { id: "decompose", label: "Decompose", done: decompDone, detail: decompDone ? "claims & hypotheses" : "splitting claim" },
    { id: "plan", label: "Plan", done: planDone, detail: c.status === "awaiting_plan_approval" ? "awaiting approval" : "specialist tasks" },
    {
      id: "collect",
      label: "Collect",
      done: finished || (activeIdx > 3 && hasCollected),
      detail: c.rounds > 0 ? `round ${c.rounds}` : "primary sources",
    },
    {
      id: "review",
      label: "Review",
      done: finished,
      detail: (c.counts?.evidence ?? 0) > 0 ? `${c.counts!.evidence} accepted` : "verify quotes",
    },
    { id: "dossier", label: "Case file", done: finished, detail: finished ? "ready" : "verdict & report" },
  ];

  return raw.map((s, idx) => {
    let state: StageState = "pending";
    if (failedIdx === idx) state = "failed";
    else if (activeIdx === idx) state = "active";
    else if (s.done) state = "done";
    return { id: s.id, label: s.label, detail: s.detail, state };
  });
}

function specialistSnapshot(events: CaseEvent[]) {
  const byAgent = new Map<string, { calls: number; lastTool: string; lastTarget: string; refused: number; round: number }>();
  for (const e of events) {
    if (e.kind !== "tool") continue;
    const agent = String(e.data.agent ?? "agent");
    const tool = String(e.data.tool ?? "");
    const target = summarizeToolArgs(e.data.args);
    const refused = String(e.data.outcome ?? "").startsWith("error:") ? 1 : 0;
    const round = Number(e.data.round ?? 1);
    const prev = byAgent.get(agent);
    byAgent.set(agent, {
      calls: (prev?.calls ?? 0) + 1,
      lastTool: tool,
      lastTarget: target,
      refused: (prev?.refused ?? 0) + refused,
      round,
    });
  }
  return [...byAgent.entries()];
}

export function LiveProgress({ caseId, c }: { caseId: string; c: CaseOverview }) {
  const [user] = useUser();
  const [note, setNote] = useState("");
  const client = useQueryClient();
  const isLive = ACTIVE.has(c.status);
  const show = isLive || c.status === "failed";

  const health = useQuery({ queryKey: ["health"], queryFn: api.health, enabled: c.status === "failed" });
  const eventsQ = useQuery({
    queryKey: ["case", caseId, "events"],
    queryFn: () => api.events(caseId),
    enabled: show,
    refetchInterval: isLive ? 2000 : false,
  });

  const relaunch = useMutation({
    mutationFn: () => api.relaunch(caseId, note),
    onSuccess: (updated) => {
      setNote("");
      client.setQueryData(["case", caseId, "overview"], updated);
      client.invalidateQueries({ queryKey: ["case", caseId] });
      client.invalidateQueries({ queryKey: ["cases"] });
    },
  });

  if (!show) return null;

  const events = eventsQ.data ?? [];
  const stages = computeStages(c, events);
  const agents = specialistSnapshot(events);
  const latestPhase = [...events].reverse().find((e) => e.kind === "phase");
  const recentFeed = events.filter((e) => e.kind === "tool" || e.kind === "phase" || e.kind === "error").slice(-5).reverse();
  const canRelaunch = health.data?.can_investigate ?? true;

  return (
    <section
      className={`progress-panel ${c.status === "failed" ? "is-failed" : isLive ? "is-live" : ""}`}
      aria-label="Investigation progress"
      data-testid="live-progress"
    >
      <div className="progress-head">
        <div className="row" style={{ gap: 10 }}>
          {c.status === "failed" ? (
            <AlertCircle size={16} style={{ color: "var(--bad)", flex: "none" }} />
          ) : (
            <Loader2 size={15} className={c.status === "paused" ? "" : "spin"} style={{ color: "var(--accent)", flex: "none" }} />
          )}
          <span className="serif" style={{ fontSize: 17, fontWeight: 500 }}>
            {c.status === "failed"
              ? "Investigation failed"
              : c.status === "paused"
                ? "Investigation paused"
                : c.status === "preparing"
                  ? "Preparing investigation"
                  : `Investigating${c.rounds > 0 ? ` — round ${c.rounds}` : ""}`}
          </span>
        </div>
        <span className="spacer" />
        <div className="progress-metrics">
          {c.counts && (
            <>
              <span><b>{c.counts.documents}</b> docs</span>
              <span><b>{c.counts.evidence}</b> accepted</span>
              {c.counts.pending_proposals > 0 && <span><b>{c.counts.pending_proposals}</b> pending</span>}
              <span><b>{c.counts.tool_calls}</b> calls</span>
            </>
          )}
        </div>
      </div>

      {isLive && c.status !== "paused" && (
        <div className="progress-bar-track" aria-hidden>
          <div className="progress-bar-sweep" />
        </div>
      )}

      <ol className="lifecycle-rail">
        {stages.map((s) => (
          <li key={s.id} className={`lifecycle-step is-${s.state}`} data-stage={s.id} data-state={s.state}>
            <span className="lifecycle-icon" aria-hidden>
              {s.state === "done" && <CheckCircle2 size={14} />}
              {s.state === "active" && <Loader2 size={14} className={c.status === "paused" ? "" : "spin"} />}
              {s.state === "failed" && <AlertCircle size={14} />}
              {s.state === "pending" && <Circle size={13} />}
            </span>
            <span className="lifecycle-text">
              <span className="lifecycle-name">{s.label}</span>
              <span className="lifecycle-detail">{s.detail}</span>
            </span>
          </li>
        ))}
      </ol>

      {latestPhase && isLive && (
        <div className="small muted" data-testid="live-phase">
          <span className="badge s-neutral" style={{ marginInlineEnd: 8 }}>{String(latestPhase.data.phase)}</span>
          <span dir="auto">{String(latestPhase.data.detail ?? "").slice(0, 180)}</span>
        </div>
      )}

      {agents.length > 0 && (
        <div className="specialist-grid" aria-label="Active agents">
          {agents.map(([name, info]) => (
            <div key={name} className="specialist-tile">
              <div className="row" style={{ gap: 6 }}>
                <span className="mono small" style={{ fontWeight: 600 }}>{name}</span>
                <span className="spacer" />
                <span className="faint mono">{info.calls} call{info.calls === 1 ? "" : "s"}</span>
              </div>
              <div className="small muted truncate" title={`${info.lastTool} ${info.lastTarget}`}>
                <span className="mono">{info.lastTool}</span>
                {info.lastTarget ? <> <span dir="auto">{info.lastTarget}</span></> : null}
              </div>
            </div>
          ))}
        </div>
      )}

      {recentFeed.length > 0 && (
        <div className="live-feed" aria-label="Recent agent activity">
          {recentFeed.map((e) => (
            <div key={e.seq} className="live-feed-row">
              <span className="faint mono nowrap">{e.at.slice(11, 19)}</span>
              {e.kind === "tool" && (
                <>
                  <span className="mono small" style={{ fontWeight: 500 }}>{String(e.data.agent)}</span>
                  <span className="mono faint">{String(e.data.tool)}</span>
                  <span className="small muted truncate" dir="auto">{summarizeToolArgs(e.data.args)}</span>
                </>
              )}
              {e.kind === "phase" && (
                <>
                  <span className="badge s-neutral">{String(e.data.phase)}</span>
                  <span className="small muted truncate" dir="auto">{String(e.data.detail ?? "").slice(0, 140)}</span>
                </>
              )}
              {e.kind === "error" && (
                <span className="error-text small" dir="auto">{String(e.data.error)}</span>
              )}
            </div>
          ))}
        </div>
      )}

      {c.status === "failed" && (
        <div className="relaunch-box stack" style={{ gap: 10 }}>
          {c.note && <div className="error-text small" dir="auto">Reason: {c.note}</div>}
          {canRelaunch ? (
            <>
              <div className="row" style={{ gap: 8 }}>
                <input
                  className="input"
                  style={{ flex: 1, minWidth: 200 }}
                  aria-label="Relaunch note"
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  placeholder="Optional note for the ledger (e.g. retried after timeout)"
                />
                <button
                  className="btn primary"
                  disabled={!user || relaunch.isPending}
                  onClick={() => relaunch.mutate()}
                >
                  <RotateCcw size={14} /> Relaunch investigation
                </button>
              </div>
              {!user && <div className="faint">Say who you are first (top right) to relaunch.</div>}
              {relaunch.isError && <div className="error-text small" role="alert">{(relaunch.error as Error).message}</div>}
            </>
          ) : (
            <div className="faint">No model is configured on the server; configure a model to relaunch failed cases.</div>
          )}
        </div>
      )}
    </section>
  );
}
