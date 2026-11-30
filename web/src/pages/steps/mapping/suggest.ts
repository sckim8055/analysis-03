// 변수 매핑 자동 제안 (계획서 4.4) — 문항 이름만 보는 순수 함수 (통계 계산 없음, 자료 값을 읽지 않음).
// 서버에 매핑 제안 API 가 없어 화면에서 이름 규칙으로 만든다. 제안은 사용자가 확인해야 적용된다.
//
// 규칙
// 1. 이름 = 영문 접두어 + 번호 (+ 뒤 글자), 예: a01, xa3, m4r. 이 꼴이 아닌 이름은 제안하지 않는다.
// 2. 같은 접두어 → 변수 하나. 그 안에서 번호가 이어지는 덩어리(빠진 번호에서 끊음)가 둘 이상이면
//    덩어리마다 하위요인 후보 (이름 = 접두어_번호시작_번호끝).
// 3. 한 글자만 다른 접두어들(xa, xb, xc 처럼 공통 접두어 + 글자 하나)이 둘 이상이면 공통 접두어(x)의
//    변수 하나로 묶고 각 접두어를 하위요인 후보로 둔다.
// 4. 변수 종류는 접두어 첫 글자로 짐작한다: x→독립(X), m→매개(M), w·z→조절(W/Z), y→종속(Y),
//    c(ov)→통제(COV). 그 밖은 "기타"로 두고 사용자가 고른다.
import type { VariableType } from '../../../api/types-analysis';

export interface ProposedSub {
  name: string;
  items: string[];
}

export interface ProposedVariable {
  name: string;
  type: VariableType;
  subs: ProposedSub[];
}

export interface MappingSuggestion {
  variables: ProposedVariable[];
  /** 규칙에 맞지 않아 제안하지 않은 이름 */
  skipped: string[];
}

const NAME_RE = /^([A-Za-z]+)_?(\d+)([A-Za-z]*)$/;

interface Parsed {
  name: string;
  prefix: string;
  num: number;
}

export function parseItemName(name: string): Parsed | null {
  const m = NAME_RE.exec(name);
  if (!m) return null;
  return { name, prefix: m[1]!, num: Number(m[2]) };
}

export function guessType(prefix: string): VariableType {
  const p = prefix.toLowerCase();
  if (p.startsWith('cov') || p === 'c') return 'control';
  switch (p[0]) {
    case 'x':
      return 'independent';
    case 'm':
      return 'mediator';
    case 'w':
    case 'z':
      return 'moderator';
    case 'y':
      return 'dependent';
    default:
      return 'other';
  }
}

/** 번호순으로 늘어놓고 빠진 번호에서 끊은 덩어리들. */
export function numberRuns(items: readonly Parsed[]): Parsed[][] {
  const sorted = [...items].sort((a, b) => a.num - b.num || a.name.localeCompare(b.name));
  const runs: Parsed[][] = [];
  for (const it of sorted) {
    const last = runs[runs.length - 1];
    const prev = last?.[last.length - 1];
    if (last && prev && (it.num === prev.num || it.num === prev.num + 1)) last.push(it);
    else runs.push([it]);
  }
  return runs;
}

function runName(prefix: string, run: Parsed[]): string {
  return `${prefix}_${run[0]!.num}_${run[run.length - 1]!.num}`;
}

export function suggestMapping(names: readonly string[]): MappingSuggestion {
  const skipped: string[] = [];
  const groups = new Map<string, Parsed[]>();
  for (const n of names) {
    const p = parseItemName(n);
    if (!p) {
      skipped.push(n);
      continue;
    }
    groups.set(p.prefix, [...(groups.get(p.prefix) ?? []), p]);
  }
  // 3. 공통 접두어 + 글자 하나인 접두어 묶음 (공통 접두어가 그 자체로 접두어가 아닐 때만)
  const families = new Map<string, string[]>();
  for (const prefix of groups.keys()) {
    if (prefix.length < 2) continue;
    const head = prefix.slice(0, -1);
    families.set(head, [...(families.get(head) ?? []), prefix]);
  }
  const merged = new Map<string, string>(); // 접두어 → 공통 접두어
  for (const [head, members] of families) {
    if (members.length >= 2 && !groups.has(head)) for (const m of members) merged.set(m, head);
  }

  const variables: ProposedVariable[] = [];
  const done = new Set<string>();
  // 처음 나온 문항 순서대로 변수를 만든다
  for (const n of names) {
    const p = parseItemName(n);
    if (!p) continue;
    const head = merged.get(p.prefix);
    if (head !== undefined) {
      if (done.has(head)) continue;
      done.add(head);
      const members = [...merged].filter(([, h]) => h === head).map(([m]) => m);
      const ordered = members.sort(
        (a, b) => names.indexOf(groups.get(a)![0]!.name) - names.indexOf(groups.get(b)![0]!.name),
      );
      variables.push({
        name: head,
        type: guessType(head),
        subs: ordered.map((m) => ({
          name: m,
          items: numberRuns(groups.get(m)!)
            .flat()
            .map((x) => x.name),
        })),
      });
      continue;
    }
    if (done.has(p.prefix)) continue;
    done.add(p.prefix);
    const runs = numberRuns(groups.get(p.prefix)!);
    variables.push({
      name: p.prefix,
      type: guessType(p.prefix),
      subs:
        runs.length > 1
          ? runs.map((r) => ({ name: runName(p.prefix, r), items: r.map((x) => x.name) }))
          : [{ name: p.prefix, items: runs[0]!.map((x) => x.name) }],
    });
  }
  return { variables, skipped };
}
