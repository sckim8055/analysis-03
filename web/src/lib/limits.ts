// 서버 한도 (T-43). 값은 언제나 서버에서 온다: GET /meta 의 limits·max_cells·max_columns 등.
// 부트스트랩 표본 수의 최댓값만은 /meta 에 없고 API 계약(packages/server/openapi.json 의 PlanSettingsBody.boot
// maximum)에만 있어 그 값을 옮겨 둔다 — repo-rules 시험이 계약 값과 같은지 확인한다 (보고서의 API 빈틈).
import type { Meta } from '../api/types-workspace';

/** openapi.json PlanSettingsBody.boot.maximum (= server.schemas 의 le=100_000) */
export const BOOT_MAX_CONTRACT = 100_000;
/** 0(끄기)이 아닐 때의 최솟값 (서버 검증: 0 또는 1000 이상) */
export const BOOT_MIN = 1000;

/** 부트스트랩 표본 수 최댓값: /meta 가 알려 주면 그 값, 아니면 API 계약 값. */
export function bootMax(meta: Meta | undefined): number {
  const v = meta?.limits?.boot; // 예전 서버(/meta 에 limits 없음)도 견딘다
  return typeof v === 'number' ? v : BOOT_MAX_CONTRACT;
}

export type CategoryLimitKey =
  | 'crosstab_categories'
  | 'crosstab_cells'
  | 'frequency_categories'
  | 'group_categories'
  | 'anova_groups'
  | 'render_cells';

/** /meta limits 의 한 값 (없으면 undefined — 화면은 한도를 지어내지 않음). */
export function limitOf(meta: Meta | undefined, key: CategoryLimitKey): number | undefined {
  const v = meta?.limits?.[key];
  return typeof v === 'number' ? v : undefined;
}
