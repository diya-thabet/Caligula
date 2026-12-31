import { ArrowLeft } from "lucide-react";
import { Link, NavLink, Outlet, useLocation, useOutletContext, useParams } from "react-router-dom";
import type { CaseOverview } from "../api/types";
import { Query } from "../components/Query";
import { CaseStatusBadge } from "../components/status";
import { useCase, useLiveCase } from "../hooks";
import { usePanel } from "../panel";
import { CaseHeader } from "./CaseHeader";
import { ContextPanel } from "./ContextPanel";
import { SECTION_GROUPS, SECTIONS } from "./registry";

const POC = "Proof of concept — internal working document. Not reviewed by a lawyer or an editor. "
  + "Not for publication or circulation outside the project.";
const RESTORED = "Restored from storage — read-only record. Findings, documents and audit trail are kept as they were.";
const ACTIVE_STATUS = new Set(["preparing", "running", "paused"]);

export function useCaseContext() {
  return useOutletContext<CaseOverview>();
}

export function CaseLayout() {
  const { caseId = "" } = useParams();
  const { pathname } = useLocation();
  const q = useCase(caseId);
  const { selected } = usePanel();
  const live = Boolean(q.data && !q.data.restored && ACTIVE_STATUS.has(q.data.status));
  useLiveCase(caseId, live);

  const basePath = `/cases/${encodeURIComponent(caseId)}`;
  const normalizedPath = pathname.replace(/\/+$/, "");
  const isOverview = normalizedPath === basePath || normalizedPath === `/cases/${caseId}`;
  const currentSection = SECTIONS.find((s) =>
    s.path === "" ? isOverview : normalizedPath.endsWith(`/${s.path}`),
  );

  return (
    <Query q={q}>
      {(c) => (
        <div className="case-shell">
          <div className="workspace">
            <nav className="rail" aria-label="Case sections">
              <div className="rail-case-anchor">
                <Link to="/" className="rail-back">
                  <ArrowLeft size={13} /> All cases
                </Link>
                <div className="rail-case-id">{c.id}</div>
                <div className="row" style={{ gap: 6 }}>
                  {c.status === "running" && <span className="pulse" aria-hidden />}
                  <CaseStatusBadge status={c.status} />
                </div>
              </div>
              {SECTION_GROUPS.map((group) => (
                <div key={group} className="rail-group">
                  <div className="rail-group-label">{group}</div>
                  {SECTIONS.filter((s) => s.group === group).map((s) => (
                    <NavLink
                      key={s.path}
                      to={s.path}
                      end={s.path === ""}
                      className={({ isActive }) => (isActive ? "active" : "")}
                    >
                      <s.Icon size={15} />
                      <span>{s.label}</span>
                      {s.count?.(c) ? <span className="count">{s.count(c)}</span> : null}
                    </NavLink>
                  ))}
                </div>
              ))}
            </nav>
            <main className="centre">
              <div className="page">
                {(c.poc || c.restored) && (
                  <div className="dossier-notices">
                    {c.poc && <div className="notice-line poc" role="note">{POC}</div>}
                    {c.restored && <div className="notice-line restored" role="status">{RESTORED}</div>}
                  </div>
                )}
                <CaseHeader c={c} compact={!isOverview} sectionLabel={currentSection?.label} />
                <Outlet context={c} />
              </div>
            </main>
            {selected && <ContextPanel caseId={c.id} selected={selected} />}
          </div>
        </div>
      )}
    </Query>
  );
}
