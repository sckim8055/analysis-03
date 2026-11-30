// 6·7단계 화면은 캔버스 라이브러리(@xyflow/react)가 커서 따로 불러온다 (첫 화면 묶음에 넣지 않음).
import { lazy, Suspense } from 'react';
import { ko } from '../../../i18n/ko';

const ModelStepImpl = lazy(() => import('./ModelStep').then((m) => ({ default: m.ModelStep })));
const HypothesesStepImpl = lazy(() =>
  import('./HypothesesStep').then((m) => ({ default: m.HypothesesStep })),
);

const fallback = <p className="muted">{ko.common.loading}</p>;

export function ModelStep() {
  return (
    <Suspense fallback={fallback}>
      <ModelStepImpl />
    </Suspense>
  );
}

export function HypothesesStep() {
  return (
    <Suspense fallback={fallback}>
      <HypothesesStepImpl />
    </Suspense>
  );
}
