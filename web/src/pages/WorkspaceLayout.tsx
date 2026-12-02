import { Link, Outlet, useParams } from 'react-router-dom';
import { useProject } from '../api/hooks';
import type { Project } from '../api/types';
import { ErrorNotice } from '../components/ErrorNotice';
import { ProgressBar } from '../components/ProgressBar';
import { Stepper } from '../components/Stepper';
import { ko } from '../i18n/ko';
import { formatCount, percent } from '../lib/counts';
import { doneCount, STEP_COUNT } from '../lib/steps';
import { STEP_ROUTES, stepPath } from '../routes';
import { useWorkspace, WorkspaceProvider } from '../state/WorkspaceContext';
import { ComparisonGroupSelect } from './steps/analysis/ComparisonGroupSelect';
import { StepActionsProvider } from './steps/actions/StepActions';

function TopBar() {
  const { project, ws } = useWorkspace();
  // 확정한 표본이 지금 스냅숏의 것이면 N 을 보여 준다 (서버 confirmed_sample)
  const sampleCurrent = ws.sample !== undefined && ws.sample.snapshotId === ws.headSnapshotId;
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
        {ws.sample && sampleCurrent ? (
          // F7: 해시는 위 막대에 보이지 않는다 (3단계 "세부 정보(재현용)")
          <strong data-testid="topbar-n">{ko.topbar.sampleN(formatCount(ws.sample.n))}</strong>
        ) : (
          <span>{ws.sample ? ko.topbar.sampleStale : ko.topbar.sampleNone}</span>
        )}
      </div>
      <ComparisonGroupSelect />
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
    // F11: 단계 이동 막대의 상태·떠날 때 묻기 (작업 공간 하나에 하나)
    <StepActionsProvider>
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
    </StepActionsProvider>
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
