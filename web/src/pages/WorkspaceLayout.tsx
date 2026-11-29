import { Link, Outlet, useParams } from 'react-router-dom';
import { useProject } from '../api/hooks';
import type { Project } from '../api/types';
import { ErrorNotice } from '../components/ErrorNotice';
import { ProgressBar } from '../components/ProgressBar';
import { Stepper } from '../components/Stepper';
import { ko } from '../i18n/ko';
import { shortHash } from '../lib/cells';
import { formatCount, percent } from '../lib/counts';
import { doneCount, STEP_COUNT } from '../lib/steps';
import { STEP_ROUTES, stepPath } from '../routes';
import { useWorkspace, WorkspaceProvider } from '../state/WorkspaceContext';

function TopBar() {
  const { project, ws, steps } = useWorkspace();
  const sampleStatus = steps[2]?.status;
  return (
    <header className="topbar">
      <Link to="/" className="topbar-home">
        {ko.topbar.projects}
      </Link>
      <div className="topbar-title" data-testid="topbar-project">
        {project.name}
      </div>
      <div className="topbar-sample" aria-label={ko.topbar.sample}>
        <span className="muted">{ko.topbar.sample}</span>
        {ws.sample && sampleStatus === 'done' ? (
          <>
            <strong data-testid="topbar-n">{ko.topbar.sampleN(formatCount(ws.sample.n))}</strong>
            <span>
              {ko.topbar.hash} <code data-testid="topbar-hash">{shortHash(ws.sample.sampleHash)}</code>
            </span>
          </>
        ) : (
          <span>{ws.sample ? ko.topbar.sampleStale : ko.topbar.sampleNone}</span>
        )}
      </div>
      <label className="topbar-group">
        <span className="muted">{ko.topbar.group}</span>
        <select disabled value="all" onChange={() => undefined}>
          <option value="all">{ko.topbar.groupPlaceholder}</option>
        </select>
      </label>
    </header>
  );
}

function Shell() {
  const { project, steps } = useWorkspace();
  const items = STEP_ROUTES.map((r) => {
    const st = steps[r.n - 1]!;
    return {
      n: r.n,
      title: ko.steps.names[r.n - 1] ?? '',
      to: stepPath(project.id, r.n),
      status: st.status,
      locked: st.locked,
    };
  });
  const done = doneCount(steps);
  const pct = percent(done, STEP_COUNT);
  return (
    <div className="workspace">
      <TopBar />
      <aside className="sidebar">
        <Stepper items={items} label={ko.steps.navLabel} />
      </aside>
      <main className="workspace-main" id="main">
        <Outlet />
      </main>
      <footer className="workspace-footer">
        <ProgressBar
          value={pct}
          label={ko.progress.label}
          text={ko.progress.text(formatCount(done), formatCount(STEP_COUNT), formatCount(pct))}
        />
      </footer>
    </div>
  );
}

export function WorkspaceLayout() {
  const { projectId = '' } = useParams();
  const project = useProject(projectId);
  if (project.isLoading) return <p className="muted page">{ko.common.loading}</p>;
  if (project.error || !project.data) {
    return (
      <main className="page">
        <ErrorNotice error={project.error} />
        <Link to="/">{ko.topbar.projects}</Link>
      </main>
    );
  }
  return <WorkspaceForProject project={project.data} />;
}

function WorkspaceForProject({ project }: { project: Project }) {
  return (
    <WorkspaceProvider key={project.id} project={project}>
      <Shell />
    </WorkspaceProvider>
  );
}
