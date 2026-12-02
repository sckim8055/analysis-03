// F11 (2): 1단계 "열 역할" 표의 묶음. 이름이 같은 앞붙이 + 번호(a01–a07, b1–b10 …)이고 처음 제안된 역할·척도
// 최소·최대가 같은, 이웃한 열들을 한 묶음으로 보인다. 화면 표시만 바꾸며 서버로 보내는 작업(set_role·set_scale)은
// 열마다 그대로다. 묶음은 처음 값(제안)으로 한 번 정하고, 사용자가 한 열을 고치면 묶음은 그대로 두고
// 그 열을 "일부 다름" 으로 표시한다.

export interface RoleValue {
  role: string;
  min: string;
  max: string;
}

export interface ColumnGroup {
  kind: 'group';
  /** 묶음 id (첫 열 이름) */
  id: string;
  prefix: string;
  columns: string[];
}

export interface SingleColumn {
  kind: 'single';
  column: string;
}

export type RoleEntry = ColumnGroup | SingleColumn;

/** 묶음이 되는 가장 적은 열 수 */
export const MIN_GROUP = 2;

interface NamePattern {
  prefix: string;
  digits: string;
  value: number;
}

/** "a01" → {prefix: "a", digits: "01"}. 앞붙이가 비었거나(숫자만) 숫자로 끝나지 않으면 null. */
export function namePattern(name: string): NamePattern | null {
  const m = /^(.*\D)(\d+)$/u.exec(name);
  if (!m || m[1] === undefined || m[2] === undefined) return null;
  return { prefix: m[1], digits: m[2], value: Number(m[2]) };
}

/** 앞 0 채움 여부가 맞는지: 0 으로 시작하는 번호(a01)가 끼면 자릿수가 같아야 함 (a1 다음 a02 는 다른 무늬). */
function sameStyle(a: NamePattern, b: NamePattern): boolean {
  const padded = (p: NamePattern) => p.digits.length > 1 && p.digits.startsWith('0');
  if (padded(a) || padded(b)) return a.digits.length === b.digits.length;
  return true;
}

function sameValue(a: RoleValue, b: RoleValue): boolean {
  return a.role === b.role && a.min === b.min && a.max === b.max;
}

/**
 * 열 순서대로 묶음·낱 열 목록을 만든다. 이웃한 두 열이 같은 앞붙이, 같은 번호 무늬, 앞 열보다 큰 번호, 같은 처음 값이면
 * 같은 묶음. 묶음이 MIN_GROUP 개보다 적으면 낱 열.
 */
export function groupColumns(
  columns: readonly string[],
  initial: Readonly<Record<string, RoleValue>>,
): RoleEntry[] {
  const out: RoleEntry[] = [];
  let run: string[] = [];
  let runPat: NamePattern | null = null;
  const flush = () => {
    if (run.length >= MIN_GROUP && runPat) {
      out.push({ kind: 'group', id: run[0]!, prefix: runPat.prefix, columns: run });
    } else {
      for (const c of run) out.push({ kind: 'single', column: c });
    }
    run = [];
    runPat = null;
  };
  let prev: NamePattern | null = null;
  for (const c of columns) {
    const pat = namePattern(c);
    const v = initial[c];
    const last = run[run.length - 1];
    const joins =
      pat !== null &&
      prev !== null &&
      runPat !== null &&
      last !== undefined &&
      v !== undefined &&
      initial[last] !== undefined &&
      pat.prefix === runPat.prefix &&
      sameStyle(prev, pat) &&
      pat.value > prev.value &&
      sameValue(initial[last], v);
    if (!joins) {
      flush();
      if (pat !== null && v !== undefined) {
        run = [c];
        runPat = pat;
      } else {
        out.push({ kind: 'single', column: c });
      }
    } else {
      run.push(c);
    }
    prev = pat !== null && run.length > 0 ? pat : null;
  }
  flush();
  return out;
}

/** 묶음의 열 가운데 묶음 값과 다른 열 (사용자가 따로 고친 열). */
export function differing(
  group: ColumnGroup,
  base: RoleValue,
  drafts: Readonly<Record<string, RoleValue>>,
): string[] {
  return group.columns.filter((c) => {
    const d = drafts[c];
    return d !== undefined && !sameValue(d, base);
  });
}

/** 역할별 열 수 (요약 줄). 역할 순서는 roles. */
export function roleCounts(
  roles: readonly string[],
  drafts: Readonly<Record<string, RoleValue>>,
): { role: string; n: number }[] {
  const counts = new Map<string, number>(roles.map((r) => [r, 0]));
  for (const d of Object.values(drafts)) counts.set(d.role, (counts.get(d.role) ?? 0) + 1);
  return [...counts].map(([role, n]) => ({ role, n }));
}

/** 묶음 이름표 "a01–a07" */
export function groupRange(group: ColumnGroup): string {
  return `${group.columns[0]!}–${group.columns[group.columns.length - 1]!}`;
}
