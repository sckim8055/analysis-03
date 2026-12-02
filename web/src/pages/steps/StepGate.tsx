import type { ReactNode } from 'react';
import { ko } from '../../i18n/ko';
import { useWorkspace } from '../../state/WorkspaceContext';
import { StepActionBar } from './actions/StepActions';

/** 서버 사유 코드 → 한국어 (earlier_step_N, plan_outdated:… 포함). 모르는 코드는 그대로. */
export function staleReasonText(code: string): string {
  const earlier = /^earlier_step_(\d)$/.exec(code);
  if (earlier) return ko.steps.reasonEarlier(ko.steps.names[Number(earlier[1]) - 1] ?? earlier[1]!);
  if (code.startsWith('plan_outdated:'))
    return ko.steps.reasonPlanOutdated(code.slice('plan_outdated:'.length));
  return ko.steps.reasons[code] ?? code;
}

/** 잠긴 단계에 주소로 바로 들어오면 안내만 보여 준다. "재실행 필요"이면 서버 사유를 위에 알린다. */
export function StepGate({ n, children }: { n: number; children: ReactNode }) {
  const { steps, headLoading } = useWorkspace();
  const state = steps[n - 1];
  if (headLoading) return <p className="muted">{ko.common.loading}</p>;
  if (state?.locked) {
    return (
      <>
        <StepActionBar n={n} />
        <section className="step">
          <h1>{ko.steps.names[n - 1]}</h1>
          <p className="notice notice-warn">{ko.steps.lockedHint}</p>
        </section>
      </>
    );
  }
  const help = ko.steps.help[n - 1];
  return (
    <>
      <StepActionBar n={n} />
      {help && state?.status === 'not_started' ? (
        <details className="step-help" open aria-label={ko.steps.helpLabel(ko.steps.names[n - 1] ?? '')}>
          <summary>{ko.steps.helpToggle}</summary>
          <ul>
            {help.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </details>
      ) : null}
      {state?.status === 'stale' ? (
        <p className="notice notice-warn step-stale" role="status">
          {ko.steps.staleNotice(state.reasons.map(staleReasonText).join(', '))}
        </p>
      ) : null}
      {children}
    </>
  );
}
