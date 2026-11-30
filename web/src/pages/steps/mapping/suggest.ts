// 변수 매핑 자동 제안 (계획서 4.4): 서버가 문항 이름 규칙으로 만든 제안(POST P/mapping/suggest)을 보드에 넣을
// 모양으로 옮긴다. 묶는 규칙은 서버에 있다 (화면은 다시 만들지 않음). 제안은 사용자가 확인해야 적용된다.
// 변수 종류만 화면이 이름 첫 글자로 미리 고른다 (x→독립, m→매개, w·z→조절, y→종속, c(ov)→통제; 그 밖은 기타) —
// 서버 제안에 종류가 없고, 사용자가 보드에서 바꿀 수 있다.
import type { components } from '../../../api/schema';
import type { VariableType } from '../../../api/types-analysis';

export type ServerMappingSuggestion = components['schemas']['MappingSuggestion'];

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
  /** 서버가 규칙에 맞지 않아 제안하지 않은 이름 (unmatched) */
  skipped: string[];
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

/** 서버 제안 → 보드 제안 (하위요인이 없으면 변수 이름의 하위요인 하나). */
export function fromServer(s: ServerMappingSuggestion): MappingSuggestion {
  return {
    variables: s.variables.map((v) => ({
      name: v.name,
      type: guessType(v.name),
      subs:
        v.sub_factors.length > 0
          ? v.sub_factors.map((sf) => ({ name: sf.name, items: [...sf.items] }))
          : [{ name: v.name, items: [...v.items] }],
    })),
    skipped: [...s.unmatched],
  };
}
