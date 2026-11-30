// 작업 공간 단계 경로 표 (단 한 곳). 뒤 작업은 자리표시 화면을 자기 화면으로 바꾸는 한 줄만 고친다.
import type { ReactElement } from 'react';
import { Navigate, Route } from 'react-router-dom';
import { AnalysisStep } from './pages/steps/analysis/AnalysisStep';
import { CleansingStep } from './pages/steps/CleansingStep';
import { DemographicsStep } from './pages/steps/DemographicsStep';
import { HypothesesStep, ModelStep } from './pages/steps/model/lazy';
import { MappingStep } from './pages/steps/mapping/MappingStep';
import { MeasurementStep } from './pages/steps/measurement/MeasurementStep';
import { ReportStep } from './pages/steps/report/ReportStep';
import { StepGate } from './pages/steps/StepGate';
import { UploadStep } from './pages/steps/UploadStep';

export interface StepRoute {
  /** 1~9 (ko.steps.names 의 순서) */
  n: number;
  path: string;
  element: ReactElement;
}

export const STEP_ROUTES: readonly StepRoute[] = [
  { n: 1, path: 'upload', element: <UploadStep /> },
  { n: 2, path: 'cleansing', element: <CleansingStep /> },
  { n: 3, path: 'demographics', element: <DemographicsStep /> },
  { n: 4, path: 'mapping', element: <MappingStep /> },
  { n: 5, path: 'measurement', element: <MeasurementStep /> },
  { n: 6, path: 'model', element: <ModelStep /> },
  { n: 7, path: 'hypotheses', element: <HypothesesStep /> },
  { n: 8, path: 'analysis', element: <AnalysisStep /> },
  { n: 9, path: 'report', element: <ReportStep /> },
];

export function stepPath(projectId: string, n: number): string {
  const r = STEP_ROUTES.find((s) => s.n === n);
  return `/projects/${encodeURIComponent(projectId)}/${r ? r.path : ''}`;
}

export function workspaceChildRoutes(): ReactElement[] {
  return [
    <Route key="index" index element={<Navigate to={STEP_ROUTES[0]!.path} replace />} />,
    ...STEP_ROUTES.map((r) => (
      <Route key={r.path} path={r.path} element={<StepGate n={r.n}>{r.element}</StepGate>} />
    )),
  ];
}
