// 4~9단계 화면은 따로 불러온다 (첫 화면 묶음을 작게: 캔버스 라이브러리 @xyflow/react, 끌어 놓기, 결과 화면 등).
// 1~3단계와 작업 공간 틀만 첫 묶음에 들어간다.
import { lazy, Suspense, type ComponentType, type LazyExoticComponent } from 'react';
import { ko } from '../../i18n/ko';

const fallback = <p className="muted">{ko.common.loading}</p>;

function step(Impl: LazyExoticComponent<ComponentType>) {
  return function LazyStep() {
    return (
      <Suspense fallback={fallback}>
        <Impl />
      </Suspense>
    );
  };
}

export const MappingStep = step(
  lazy(() => import('./mapping/MappingStep').then((m) => ({ default: m.MappingStep }))),
);
export const MeasurementStep = step(
  lazy(() => import('./measurement/MeasurementStep').then((m) => ({ default: m.MeasurementStep }))),
);
export const ModelStep = step(
  lazy(() => import('./model/ModelStep').then((m) => ({ default: m.ModelStep }))),
);
export const HypothesesStep = step(
  lazy(() => import('./model/HypothesesStep').then((m) => ({ default: m.HypothesesStep }))),
);
export const AnalysisStep = step(
  lazy(() => import('./analysis/AnalysisStep').then((m) => ({ default: m.AnalysisStep }))),
);
export const ReportStep = step(
  lazy(() => import('./report/ReportStep').then((m) => ({ default: m.ReportStep }))),
);
