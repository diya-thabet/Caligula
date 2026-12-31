import { NavLink, Outlet, useOutletContext, useParams } from "react-router-dom";
import type { CaseOverview } from "../api/types";
import { Query } from "../components/Query";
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
  const q = useCase(caseId);
  const { selected } = usePanel();
  const live = Boolean(q.data && !q.data.restored && ACTIVE_STATUS.has(q.data.status));
  useLiveCase(caseId, live);

  return (
    <Query q={q}>
      {(c) => (
        <div className="case-shell">
          {(c.poc || c.restored) && (
            <div>
              {c.poc && <div className="banner poc" role="note">{POC}</div>}
              {c.restored && <div className="banner restored" role="status">{RESTORED}</div>}
            </div>
          )}
          <CaseHeader c={c} />
          <div className="workspace">
            <nav className="rail" aria-label="Case sections">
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
            <main className="centre"><div className="page"><Outlet context={c} /></div></main>
            {selected && <ContextPanel caseId={c.id} selected={selected} />}
          </div>
        </div>
      )}
    </Query>
  );
}
