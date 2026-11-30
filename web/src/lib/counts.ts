// 개수·파일 크기·진행률만 다루는 곳 (ESLint 의 수 형식화 금지 규칙에서 이 파일만 예외).
// 통계 값(평균, 상관, p 등)은 여기서도 다루지 않는다: 결과 표의 수는 언제나 서버 문자열이다.
// 값별 빈도·결측·최소·최대도 브라우저에서 세지 않는다 (서버 GET …/profile, …/categories).

/** 서버 기본 업로드 한도. 화면은 GET /meta 의 max_upload_bytes 를 쓰고, 이 값은 메타를 받기 전 대비용. */
export const MAX_UPLOAD_BYTES = 50 * 1024 * 1024;

const countFormat = new Intl.NumberFormat('ko-KR', { maximumFractionDigits: 0 });

/** 행 수·빈도 같은 정수 개수 표시 (천 단위 구분). */
export function formatCount(n: number): string {
  return countFormat.format(n);
}

const UNITS = ['B', 'KB', 'MB', 'GB'];

/** 파일 크기 표시 (1024 단위, 소수 한 자리). */
export function formatBytes(bytes: number): string {
  let value = bytes;
  let unit = 0;
  while (value >= 1024 && unit < UNITS.length - 1) {
    value /= 1024;
    unit += 1;
  }
  const text = unit === 0 ? String(value) : value.toFixed(1).replace(/\.0$/, '');
  return `${text} ${UNITS[unit]}`;
}

/** 진행률 % (정수). */
export function percent(done: number, total: number): number {
  if (total <= 0) return 0;
  return Math.round((done / total) * 100);
}
