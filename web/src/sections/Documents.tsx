import { api } from "../api/client";
import { Chips } from "../components/Chip";
import { Query } from "../components/Query";
import { SourceIcon } from "../components/sources";
import { useCaseView } from "../hooks";
import { usePanel } from "../panel";
import { useCaseContext } from "./CaseLayout";

export function Documents() {
  const c = useCaseContext();
  const q = useCaseView(c.id, "documents", api.documents);
  const { openDocument } = usePanel();
  return (
    <Query q={q}>
      {({ documents }) => {
        const intact = documents.filter((d) => d.custody.bytes_intact).length;
        return (
          <div className="stack">
            <div className="filter-bar">
              <span className="muted">
                <b style={{ color: "var(--text)" }}>{documents.length}</b> archived document(s) — {intact} with verified byte custody
              </span>
              <span className="spacer" />
              <span className="faint">Click any document ID to inspect full text &amp; hashes</span>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Document</th>
                    <th>Source</th>
                    <th>Published / seen</th>
                    <th>Custody</th>
                    <th>Used by</th>
                  </tr>
                </thead>
                <tbody>
                  {documents.map((d) => (
                    <tr key={d.doc_id}>
                      <td>
                        <button className="chip" onClick={() => openDocument(d.doc_id)}>{d.doc_id}</button>
                        {d.title && <div className="small" style={{ marginTop: 4, fontWeight: 500 }} dir="auto">{d.title}</div>}
                      </td>
                      <td className="small">
                        <div className="row" style={{ gap: 6 }}>
                          <SourceIcon kind={d.kind} />
                          <span style={{ fontWeight: 500 }}>{d.publisher}</span>
                        </div>
                        <div className="faint">{d.reliability}</div>
                      </td>
                      <td className="small mono nowrap">
                        <div>{d.published_at?.slice(0, 10) ?? "–"}</div>
                        <div className="faint">seen {d.observed_at.slice(0, 10)}</div>
                      </td>
                      <td className="small">
                        {d.custody.bytes_intact ? (
                          <span className="badge s-ok">bytes intact</span>
                        ) : (
                          <span className="badge s-bad">hash mismatch</span>
                        )}
                        <div className="hash" style={{ marginTop: 4 }}>{d.custody.raw_sha256.slice(0, 16)}…</div>
                        <div className="faint">{d.custody.extraction}</div>
                      </td>
                      <td className="small">
                        <Chips ids={d.used_by} empty="–" />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {documents.length === 0 && <div className="empty">No documents archived yet.</div>}
          </div>
        );
      }}
    </Query>
  );
}
