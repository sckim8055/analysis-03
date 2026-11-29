import type { ReactNode } from 'react';
import { ko } from '../../i18n/ko';
import { useWorkspace } from '../../state/WorkspaceContext';

/** 잠긴 단계에 주소로 바로 들어오면 안내만 보여 준다. */
export function StepGate({ n, children }: { n: number; children: ReactNode }) {
  const { steps, headLoading } = useWorkspace();
  const state = steps[n - 1];
  if (headLoading) return <p className="muted">{ko.common.loading}</p>;
  if (state?.locked) {
    return (
      <section className="step">
        <h1>{ko.steps.names[n - 1]}</h1>
        <p className="notice notice-warn">{ko.steps.lockedHint}</p>
      </section>
    );
  }
  return <>{children}</>;
}
