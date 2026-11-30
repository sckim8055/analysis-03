// 8단계 분석 실행·결과표: 실행 제어 / 결과표 / 가설 요약 / 프로젝트 설정 (주소의 ?view= 로 고름).
import { Link, useSearchParams } from 'react-router-dom';
import { Badge } from '../../../components/Badge';
import { ko } from '../../../i18n/ko';
import { useWorkspace } from '../../../state/WorkspaceContext';
import { HypothesisSummary } from './HypothesisSummary';
import { ProjectSettings } from './ProjectSettings';
import { ResultBrowser } from './ResultBrowser';
import { RunControl } from './RunControl';
import './analysis.css';

const VIEWS = ['run', 'results', 'hypotheses', 'settings'] as const;
type View = (typeof VIEWS)[number];

/**
 * 서버가 알려 주는 단계 상태 (작업 공간 문맥의 GET P/workspace). "재실행 필요"의 사유는 단계 틀(StepGate)이
 * 위에 알리므로 여기서는 상태 표시만 한다.
 */
export function ServerStepState({ step }: { step: number }) {
  const { workspace } = useWorkspace();
  const s = workspace?.steps.find((x) => x.step === step);
  if (!s) return null;
  const label = s.label ?? ko.analysis.stepStates[s.state] ?? s.state;
  return (
    <p className="server-step" data-testid={`server-step-${step}`}>
      <Badge tone={s.state === 'done' ? 'ok' : s.state === 'stale' ? 'warn' : 'neutral'}>
        {ko.analysis.serverStep(label)}
      </Badge>
    </p>
  );
}

export function AnalysisStep() {
  const { project } = useWorkspace();
  const pid = project.id;
  const [params] = useSearchParams();
  const raw = params.get('view');
  const view: View = (VIEWS as readonly string[]).includes(raw ?? '') ? (raw as View) : 'run';
  return (
    <section className="step analysis-step">
      <h1>{ko.analysis.title}</h1>
      <ServerStepState step={8} />
      <nav className="view-tabs" aria-label={ko.analysis.tabsLabel}>
        {VIEWS.map((v) => (
          <Link key={v} to={`?view=${v}`} aria-current={view === v ? 'page' : undefined} className="view-tab">
            {ko.analysis.tabs[v]}
          </Link>
        ))}
      </nav>
      {view === 'run' ? <RunControl pid={pid} /> : null}
      {view === 'results' ? <ResultBrowser pid={pid} /> : null}
      {view === 'hypotheses' ? <HypothesisSummary pid={pid} /> : null}
      {view === 'settings' ? <ProjectSettings pid={pid} /> : null}
    </section>
  );
}
