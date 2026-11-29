import { useMemo, useState, type FormEvent } from 'react';
import { ApiError, api, extensionOf, UPLOAD_EXTENSIONS } from '../../api/client';
import { useEdgeRows } from '../../api/hooks';
import type { ChangeOperation, Codebook, Role, RowsPage, SuggestedRole } from '../../api/types';
import { Badge } from '../../components/Badge';
import { Button } from '../../components/Button';
import { ErrorNotice } from '../../components/ErrorNotice';
import { Field } from '../../components/Field';
import { FileDrop } from '../../components/FileDrop';
import { useToast } from '../../components/Toast';
import { ko } from '../../i18n/ko';
import { displayCell, parseStrictNumber } from '../../lib/cells';
import { formatBytes, formatCount, MAX_UPLOAD_BYTES } from '../../lib/counts';
import { saveDownload } from '../../lib/download';
import { useWorkspace } from '../../state/WorkspaceContext';

const ENCODINGS = ['utf-8', 'utf-8-sig', 'cp949', 'euc_kr'];
const ROLES: Role[] = ['item', 'demographic', 'other'];

interface HeaderProblems {
  empty: string[];
  duplicates: Record<string, string[]>;
}

function headerProblems(err: unknown): HeaderProblems | null {
  if (!(err instanceof ApiError) || err.code !== 'invalid_header') return null;
  const d = (err.detail ?? {}) as Partial<HeaderProblems>;
  return {
    empty: Array.isArray(d.empty) ? d.empty.map(String) : [],
    duplicates: typeof d.duplicates === 'object' && d.duplicates !== null ? d.duplicates : {},
  };
}

function BlockingIssues({ problems }: { problems: HeaderProblems }) {
  const dups = Object.entries(problems.duplicates);
  return (
    <section className="notice notice-danger" role="alert" aria-labelledby="blocking-title">
      <h3 id="blocking-title">{ko.upload.blockingTitle}</h3>
      {problems.empty.length > 0 ? (
        <p>
          {ko.upload.emptyNames}: {problems.empty.join(', ')}
        </p>
      ) : null}
      {dups.length > 0 ? (
        <div>
          {ko.upload.duplicateNames}
          <ul>
            {dups.map(([name, where]) => (
              <li key={name}>
                <code>{name}</code> — {where.join(', ')}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <p>{ko.upload.blockingHint}</p>
    </section>
  );
}

function UploadForm({ onDone }: { onDone: () => void }) {
  const { project, adoptUpload } = useWorkspace();
  const toast = useToast();
  const [file, setFile] = useState<File | null>(null);
  const [sheet, setSheet] = useState('');
  const [encoding, setEncoding] = useState('');
  const [link, setLink] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const kind = file ? extensionOf(file.name) : '';

  async function run(task: () => Promise<Parameters<typeof adoptUpload>[0]>) {
    setBusy(true);
    setError(null);
    try {
      const res = await task();
      adoptUpload(res);
      toast.show(res.snapshot_created ? ko.upload.done : ko.upload.sameContent, 'ok');
      onDone();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  function submitFile(e: FormEvent) {
    e.preventDefault();
    if (!file) return;
    void run(() =>
      api.uploadFile(project.id, file, {
        sheet: kind === 'xlsx' ? sheet.trim() : undefined,
        encoding: kind === 'csv' ? encoding : undefined,
      }),
    );
  }

  function submitLink(e: FormEvent) {
    e.preventDefault();
    if (!link.trim()) return;
    void run(() => api.uploadGoogleSheet(project.id, link.trim()));
  }

  const problems = headerProblems(error);
  return (
    <div className="upload-forms">
      <form onSubmit={submitFile} className="panel" aria-labelledby="upload-file-title">
        <h2 id="upload-file-title">{ko.upload.fileSection}</h2>
        <FileDrop
          accept={UPLOAD_EXTENSIONS}
          disabled={busy}
          onFile={(f) => {
            setFile(f);
            setError(null);
          }}
          onReject={(msg) => {
            setFile(null);
            toast.show(msg, 'danger');
          }}
        />
        <p className="muted">{ko.upload.limit(formatBytes(MAX_UPLOAD_BYTES))}</p>
        {kind === 'xlsx' ? (
          <Field label={ko.upload.sheet}>
            {(c) => <input {...c} value={sheet} onChange={(e) => setSheet(e.target.value)} />}
          </Field>
        ) : null}
        {kind === 'csv' ? (
          <Field label={ko.upload.encoding}>
            {(c) => (
              <select {...c} value={encoding} onChange={(e) => setEncoding(e.target.value)}>
                <option value="">{ko.upload.encodingAuto}</option>
                {ENCODINGS.map((enc) => (
                  <option key={enc} value={enc}>
                    {enc}
                  </option>
                ))}
              </select>
            )}
          </Field>
        ) : null}
        <Button type="submit" variant="primary" disabled={!file} busy={busy}>
          {busy ? ko.upload.uploading : ko.upload.submit}
        </Button>
      </form>
      <form onSubmit={submitLink} className="panel" aria-labelledby="upload-link-title">
        <h2 id="upload-link-title">{ko.upload.gsheetSection}</h2>
        <Field label={ko.upload.gsheetLabel}>
          {(c) => (
            <input
              {...c}
              type="url"
              value={link}
              onChange={(e) => setLink(e.target.value)}
              maxLength={2000}
            />
          )}
        </Field>
        <Button type="submit" disabled={!link.trim()} busy={busy}>
          {ko.upload.gsheetSubmit}
        </Button>
      </form>
      {problems ? <BlockingIssues problems={problems} /> : <ErrorNotice error={error} />}
    </div>
  );
}

function RowsPreview({ title, page }: { title: string; page: RowsPage | undefined }) {
  if (!page) return null;
  return (
    <div className="preview">
      <h3>{title}</h3>
      <div className="scroll-x">
        <table className="simple-table compact">
          <thead>
            <tr>
              <th scope="col">{ko.common.rowId}</th>
              {page.columns.map((c) => (
                <th key={c} scope="col">
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {page.rows.map((r) => (
              <tr key={r.row_id}>
                <th scope="row">{r.row_id}</th>
                {r.values.map((v, i) => (
                  <td key={page.columns[i]}>{displayCell(v)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

interface RoleDraft {
  role: Role;
  min: string;
  max: string;
}

function numText(v: number | null | undefined): string {
  return v === null || v === undefined ? '' : String(v);
}

function rolesSaved(codebook: Codebook): boolean {
  return Object.values(codebook).some((m) => m.role !== 'other' || m.scale_min !== null);
}

function initialDrafts(
  columns: string[],
  codebook: Codebook,
  suggested: Record<string, SuggestedRole> | undefined,
): Record<string, RoleDraft> {
  const useCodebook = rolesSaved(codebook) || !suggested;
  const out: Record<string, RoleDraft> = {};
  for (const c of columns) {
    const meta = codebook[c];
    const s = suggested?.[c];
    out[c] =
      useCodebook || !s
        ? { role: meta?.role ?? 'other', min: numText(meta?.scale_min), max: numText(meta?.scale_max) }
        : { role: s.role, min: numText(s.scale_min), max: numText(s.scale_max) };
  }
  return out;
}

function RoleTable() {
  const { head, ws, applyChanges, markStep } = useWorkspace();
  const toast = useToast();
  const columns = useMemo(() => head?.columns ?? [], [head]);
  const codebook = useMemo(() => head?.codebook ?? {}, [head]);
  const suggested = ws.upload?.baseSnapshotId === head?.base_snapshot_id ? ws.suggestedRoles : undefined;
  const [drafts, setDrafts] = useState<Record<string, RoleDraft>>(() =>
    initialDrafts(columns, codebook, suggested),
  );
  const [problems, setProblems] = useState<string[]>([]);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  function set(col: string, patch: Partial<RoleDraft>) {
    setDrafts((d) => ({ ...d, [col]: { ...d[col]!, ...patch } }));
  }

  async function save() {
    const ops: ChangeOperation[] = [];
    const bad: string[] = [];
    for (const c of columns) {
      const d = drafts[c]!;
      const meta = codebook[c];
      if (meta?.role !== d.role)
        ops.push({ op: 'set_role', params: { column: c, role: d.role }, reason: '' });
      if (d.role === 'item') {
        const lo = parseStrictNumber(d.min);
        const hi = parseStrictNumber(d.max);
        if (lo === null || hi === null || !(lo < hi)) {
          bad.push(ko.upload.scaleInvalid(c));
          continue;
        }
        if (meta?.scale_min !== lo || meta?.scale_max !== hi) {
          ops.push({ op: 'set_scale', params: { column: c, scale_min: lo, scale_max: hi }, reason: '' });
        }
      }
    }
    setProblems(bad);
    if (bad.length > 0) return;
    setBusy(true);
    setError(null);
    try {
      if (ops.length === 0) {
        await markStep(1);
        toast.show(ko.upload.rolesUnchanged, 'info');
      } else {
        const res = await applyChanges(ops);
        await markStep(1, res.snapshot_id);
        toast.show(ko.upload.rolesSaved, 'ok');
      }
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel" aria-labelledby="roles-title">
      <h2 id="roles-title">{ko.upload.rolesTitle}</h2>
      <p className="muted">{ko.upload.rolesHint}</p>
      <div className="scroll-x">
        <table className="simple-table">
          <thead>
            <tr>
              <th scope="col">{ko.upload.roleColumn}</th>
              <th scope="col">{ko.upload.roleSuggested}</th>
              <th scope="col">{ko.upload.role}</th>
              <th scope="col">{ko.upload.scaleMin}</th>
              <th scope="col">{ko.upload.scaleMax}</th>
            </tr>
          </thead>
          <tbody>
            {columns.map((c) => {
              const d = drafts[c];
              if (!d) return null;
              const s = suggested?.[c];
              return (
                <tr key={c}>
                  <th scope="row">
                    <code>{c}</code>
                  </th>
                  <td>{s ? <Badge tone="info">{ko.upload.roleNames[s.role]}</Badge> : ko.common.none}</td>
                  <td>
                    <select
                      aria-label={`${c} ${ko.upload.role}`}
                      value={d.role}
                      onChange={(e) => set(c, { role: e.target.value as Role })}
                    >
                      {ROLES.map((r) => (
                        <option key={r} value={r}>
                          {ko.upload.roleNames[r]}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td>
                    <input
                      aria-label={`${c} ${ko.upload.scaleMin}`}
                      className="num-input"
                      inputMode="decimal"
                      disabled={d.role !== 'item'}
                      value={d.min}
                      onChange={(e) => set(c, { min: e.target.value })}
                    />
                  </td>
                  <td>
                    <input
                      aria-label={`${c} ${ko.upload.scaleMax}`}
                      className="num-input"
                      inputMode="decimal"
                      disabled={d.role !== 'item'}
                      value={d.max}
                      onChange={(e) => set(c, { max: e.target.value })}
                    />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {problems.length > 0 ? (
        <ul className="field-error" role="alert">
          {problems.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      ) : null}
      <ErrorNotice error={error} />
      <Button variant="primary" onClick={save} busy={busy}>
        {ko.upload.saveRoles}
      </Button>
    </section>
  );
}

function Structure() {
  const { project, head, ws, headId } = useWorkspace();
  const toast = useToast();
  const edges = useEdgeRows(project.id, headId, 5, head?.snapshot.n_rows);
  const [error, setError] = useState<unknown>(null);
  if (!head) return null;
  const upload = ws.upload?.baseSnapshotId === head.base_snapshot_id ? ws.upload : undefined;

  async function download() {
    setError(null);
    try {
      const file = await api.exportSnapshot(project.id, head!.snapshot.id);
      saveDownload(file);
      toast.show(ko.upload.downloaded, 'ok');
    } catch (err) {
      setError(err);
    }
  }

  return (
    <section className="panel" aria-labelledby="structure-title">
      <h2 id="structure-title">{ko.upload.structureTitle}</h2>
      <dl className="facts">
        <dt>{ko.upload.n}</dt>
        <dd data-testid="structure-n">{formatCount(head.snapshot.n_rows)}</dd>
        <dt>{ko.upload.nVars}</dt>
        <dd>{formatCount(head.columns.length)}</dd>
        {upload ? (
          <>
            <dt>{ko.upload.fileName}</dt>
            <dd>{upload.original_name}</dd>
            <dt>{ko.upload.fileSize}</dt>
            <dd>{formatBytes(upload.size_bytes)}</dd>
            <dt>{ko.upload.fileHash}</dt>
            <dd>
              <code className="hash">{upload.sha256}</code>
            </dd>
            <dt>{ko.upload.detectedEncoding}</dt>
            <dd>{upload.encoding ?? ko.common.none}</dd>
          </>
        ) : null}
        <dt>{ko.upload.snapshotHash}</dt>
        <dd>
          <code className="hash">{head.hash}</code>
        </dd>
      </dl>
      {upload ? null : <p className="muted">{ko.upload.uploadInfoMissing}</p>}
      <RowsPreview title={ko.upload.firstRows} page={edges.data?.head} />
      <RowsPreview title={ko.upload.lastRows} page={edges.data?.tail} />
      <ErrorNotice error={edges.error ?? error} />
      <Button onClick={download}>{ko.upload.download}</Button>
    </section>
  );
}

export function UploadStep() {
  const { head } = useWorkspace();
  const [replacing, setReplacing] = useState(false);
  return (
    <section className="step">
      <h1>{ko.upload.title}</h1>
      {head === undefined || replacing ? (
        <UploadForm onDone={() => setReplacing(false)} />
      ) : (
        <div className="step-actions">
          <Button onClick={() => setReplacing(true)}>{ko.upload.replace}</Button>
          <span className="muted">{ko.upload.replaceHint}</span>
        </div>
      )}
      {head !== undefined ? (
        <>
          <Structure />
          <RoleTable key={head.snapshot.id} />
        </>
      ) : null}
    </section>
  );
}
