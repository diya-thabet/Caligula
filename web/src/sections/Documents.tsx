import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FileUp } from "lucide-react";
import { useRef } from "react";
import { api, ApiError } from "../api/client";
import { Chips } from "../components/Chip";
import { Query } from "../components/Query";
import { SourceIcon } from "../components/sources";
import { useCaseView, useUser } from "../hooks";
import { usePanel } from "../panel";
import { useCaseContext } from "./CaseLayout";

const ACCEPT_FILES = ".pdf,.png,.jpg,.jpeg,.webp,.tif,.tiff,.txt,.md,.csv,.json,.html,.htm";

export function Documents() {
  const c = useCaseContext();
  const [user] = useUser();
  const q = useCaseView(c.id, "documents", api.documents);
  const { openDocument } = usePanel();
  const inputRef = useRef<HTMLInputElement>(null);
  const client = useQueryClient();

  const upload = useMutation({
    mutationFn: (files: File[]) => api.uploadDocuments(c.id, files),
    onSuccess: (data) => {
      client.setQueryData(["case", c.id, "documents"], data);
      client.invalidateQueries({ queryKey: ["case", c.id] });
    },
  });

  const err = upload.error instanceof ApiError ? upload.error : null;
  const canAttach = !c.restored && !["refused", "approved", "failed"].includes(c.status);

  return (
    <Query q={q}>
      {({ documents }) => {
        const intact = documents.filter((d) => d.custody.bytes_intact).length;
        return (
          <div className="stack">
            <div className="filter-bar">
              <span className="muted">
                <b style={{ color: "var(--text)" }}>{documents.length}</b> archived document(s), {intact} with verified byte custody
              </span>
              <span className="spacer" />
              {canAttach && (
                <>
                  <input
                    ref={inputRef}
                    type="file"
                    multiple
                    accept={ACCEPT_FILES}
                    aria-label="Attach documents to case"
                    style={{ display: "none" }}
                    onChange={(e) => {
                      if (e.target.files?.length) upload.mutate(Array.from(e.target.files));
                      e.target.value = "";
                    }}
                  />
                  <button
                    className="btn primary"
                    disabled={!user || upload.isPending}
                    title={user ? "Parse or OCR attached source files" : "Say who you are first (top right)"}
                    onClick={() => inputRef.current?.click()}
                  >
                    <FileUp size={14} /> {upload.isPending ? "Ingesting…" : "Attach documents"}
                  </button>
                </>
              )}
            </div>

            {upload.isError && (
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
                  <span className="error-text small">{(upload.error as Error).message}</span>
                )}
              </div>
            )}

            {documents.length > 0 ? (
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
            ) : (
              <div className="empty">No documents archived yet.</div>
            )}
          </div>
        );
      }}
    </Query>
  );
}
