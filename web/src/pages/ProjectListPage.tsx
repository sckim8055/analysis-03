import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api/client';
import { qk, useProjects } from '../api/hooks';
import type { DeleteResult, Project } from '../api/types';
import { Button } from '../components/Button';
import { Dialog } from '../components/Dialog';
import { ErrorNotice } from '../components/ErrorNotice';
import { Field } from '../components/Field';
import { useToast } from '../components/Toast';
import { ko } from '../i18n/ko';
import { formatCount } from '../lib/counts';
import { forgetWorkspace } from '../lib/workspace';
import { stepPath } from '../routes';

const MAX_NAME = 200;

function validName(name: string): boolean {
  const t = name.trim();
  return t.length >= 1 && t.length <= MAX_NAME;
}

function RenameDialog({ project, onClose }: { project: Project; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [name, setName] = useState(project.name);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!validName(name)) return;
    setBusy(true);
    try {
      await api.renameProject(project.id, name.trim());
      await qc.invalidateQueries({ queryKey: qk.projects });
      await qc.invalidateQueries({ queryKey: qk.project(project.id) });
      toast.show(ko.projects.renamed, 'ok');
      onClose();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open title={ko.projects.renameTitle} onClose={onClose}>
      <form onSubmit={submit}>
        <Field label={ko.projects.newNameLabel} error={validName(name) ? undefined : ko.projects.nameTooLong}>
          {(c) => (
            <input {...c} value={name} maxLength={MAX_NAME} onChange={(e) => setName(e.target.value)} />
          )}
        </Field>
        <ErrorNotice error={error} />
        <div className="dialog-actions">
          <Button onClick={onClose}>{ko.common.cancel}</Button>
          <Button type="submit" variant="primary" busy={busy} disabled={!validName(name)}>
            {ko.common.save}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function DeleteDialog({ project, onClose }: { project: Project; onClose: () => void }) {
  const qc = useQueryClient();
  const [typed, setTyped] = useState('');
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [snapshotCount, setSnapshotCount] = useState<number | null>(null);
  const [result, setResult] = useState<DeleteResult | null>(null);

  useEffect(() => {
    let live = true;
    api
      .listSnapshots(project.id)
      .then((r) => live && setSnapshotCount(r.snapshots.length))
      .catch(() => live && setSnapshotCount(null));
    return () => {
      live = false;
    };
  }, [project.id]);

  async function remove() {
    setBusy(true);
    try {
      const res = await api.deleteProject(project.id);
      forgetWorkspace(project.id);
      setResult(res);
      await qc.invalidateQueries({ queryKey: qk.projects });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  if (result !== null) {
    return (
      <Dialog
        open
        title={ko.projects.deletedTitle}
        onClose={onClose}
        footer={
          <Button variant="primary" onClick={onClose}>
            {ko.common.close}
          </Button>
        }
      >
        <p>{ko.projects.deletedCounts}</p>
        <table className="simple-table">
          <tbody>
            {Object.entries(result.deleted).map(([table, n]) => (
              <tr key={table}>
                <th scope="row">{ko.tables[table] ?? table}</th>
                <td>{formatCount(n)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Dialog>
    );
  }

  const matches = typed === project.name;
  return (
    <Dialog open title={ko.projects.deleteTitle} onClose={onClose}>
      <p className="notice notice-danger">{ko.projects.deleteWarning}</p>
      {snapshotCount !== null ? <p>{ko.projects.deleteSnapshots(formatCount(snapshotCount))}</p> : null}
      <p>{ko.projects.deleteTypePrompt(project.name)}</p>
      <Field label={ko.projects.deleteTypeLabel}>
        {(c) => <input {...c} value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" />}
      </Field>
      <ErrorNotice error={error} />
      <div className="dialog-actions">
        <Button onClick={onClose}>{ko.common.cancel}</Button>
        <Button variant="danger" disabled={!matches} busy={busy} onClick={remove}>
          {ko.projects.deleteButton}
        </Button>
      </div>
    </Dialog>
  );
}

export function ProjectListPage() {
  const qc = useQueryClient();
  const toast = useToast();
  const projects = useProjects();
  const [name, setName] = useState('');
  const [createError, setCreateError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [renaming, setRenaming] = useState<Project | null>(null);
  const [deleting, setDeleting] = useState<Project | null>(null);

  async function create(e: FormEvent) {
    e.preventDefault();
    if (!validName(name)) return;
    setBusy(true);
    setCreateError(null);
    try {
      await api.createProject(name.trim());
      setName('');
      await qc.invalidateQueries({ queryKey: qk.projects });
      toast.show(ko.projects.created, 'ok');
    } catch (err) {
      setCreateError(err);
    } finally {
      setBusy(false);
    }
  }

  const list = projects.data?.projects ?? [];
  return (
    <main className="page" id="main">
      <h1>{ko.projects.title}</h1>
      <form className="inline-form" onSubmit={create}>
        <Field label={ko.projects.newName}>
          {(c) => (
            <input {...c} value={name} maxLength={MAX_NAME} onChange={(e) => setName(e.target.value)} />
          )}
        </Field>
        <Button type="submit" variant="primary" busy={busy} disabled={!validName(name)}>
          {ko.projects.createButton}
        </Button>
      </form>
      <ErrorNotice error={createError} />
      {projects.isLoading ? <p className="muted">{ko.common.loading}</p> : null}
      <ErrorNotice error={projects.error} />
      {projects.data && list.length === 0 ? <p className="muted">{ko.projects.empty}</p> : null}
      {list.length > 0 ? (
        <table className="simple-table">
          <thead>
            <tr>
              <th scope="col">{ko.projects.name}</th>
              <th scope="col">{ko.projects.createdAt}</th>
              <th scope="col">{ko.projects.updatedAt}</th>
              <th scope="col">{ko.common.actions}</th>
            </tr>
          </thead>
          <tbody>
            {list.map((p) => (
              <tr key={p.id}>
                <td>
                  <Link to={stepPath(p.id, 1)}>{p.name}</Link>
                </td>
                <td>{p.created_at}</td>
                <td>{p.updated_at}</td>
                <td className="row-actions">
                  <Button onClick={() => setRenaming(p)}>{ko.common.rename}</Button>
                  <Button variant="danger" onClick={() => setDeleting(p)}>
                    {ko.common.delete}
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : null}
      {renaming ? <RenameDialog project={renaming} onClose={() => setRenaming(null)} /> : null}
      {deleting ? <DeleteDialog project={deleting} onClose={() => setDeleting(null)} /> : null}
    </main>
  );
}
