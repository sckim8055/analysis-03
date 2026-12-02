// F11: 가설 목록을 만들지 못한 이유(서버의 오류 코드)와 모형·매핑 불일치(서버의 missing_variables)를 코드마다
// 다른 한국어 문장으로 바꾼다. 판정은 서버가 하고, 여기서는 코드·이름을 사람이 읽는 말로 옮길 뿐이다.
// 코드만 덩그러니 보여 주지 않는다 (모르는 코드도 무엇을 확인할지 함께 적음).
import { ko } from '../../../i18n/ko';
import { describeError } from './describe';
import type { Graph, GraphError, HypothesesResponse, MatchResponse } from '../../../api/types-model';

const t = ko.f11;

function names(x: unknown): string[] {
  return Array.isArray(x) ? x.filter((v): v is string => typeof v === 'string') : [];
}

/** 서버가 알려 준, 모형 노드가 가리키지만 지금 매핑에 없는 변수 (예전 기록에는 필드가 없을 수 있음). */
export function missingVariablesOf(
  res: Pick<MatchResponse | HypothesesResponse, 'missing_variables'>,
): string[] {
  return names((res as { missing_variables?: unknown }).missing_variables);
}

/** 모형 노드 변수가 매핑에 없다는 문장 (7단계용, 6단계 화면에서는 here=true). */
export function missingVariablesText(missing: readonly string[], here = false): string | null {
  if (missing.length === 0) return null;
  const list = missing.join(', ');
  return here ? t.model.missingVariablesHere(list) : t.model.missingVariables(list);
}

function matchStatusText(status: unknown): string {
  switch (status) {
    case 'no_match':
      return ko.model.match.noMatch;
    case 'ambiguous':
      return ko.model.match.ambiguous;
    case 'error':
      return ko.model.match.error;
    default:
      return typeof status === 'string' ? status : ko.model.match.error;
  }
}

/** 가설 오류 하나 → 문장. */
export function hypothesisErrorText(err: GraphError): string {
  const d = (err.detail ?? {}) as Record<string, unknown>;
  switch (err.code) {
    case 'not_matched':
      return d.status === 'expanded_not_matched'
        ? t.hypotheses.expandedNotMatched
        : t.hypotheses.notMatched(matchStatusText(d.status));
    case 'invalid_sub_factors': {
      const out: string[] = [];
      const empty = names(d.empty);
      const unknown = names(d.unknown);
      if (empty.length > 0) out.push(t.hypotheses.emptySubFactors(empty.join(', ')));
      if (unknown.length > 0) out.push(t.hypotheses.unknownSubFactors(unknown.join(', ')));
      return out.length > 0 ? out.join(' ') : t.hypotheses.other(err.code);
    }
    default:
      return t.hypotheses.other(err.code);
  }
}

/**
 * 7단계 안내 문장 목록: 매핑에 없는 변수 → 구조 오류(대응 결과) → 가설 오류 순.
 * 가설이 만들어졌으면(status ok) 매핑에 없는 변수 문장만.
 */
export function hypothesesProblems(res: HypothesesResponse, graph: Graph): string[] {
  const out: string[] = [];
  const missing = missingVariablesText(missingVariablesOf(res));
  if (missing) out.push(missing);
  if (res.hypotheses.status === 'ok') return out;
  for (const e of res.match.errors) out.push(t.hypotheses.structure(describeError(e, graph)));
  for (const e of res.hypotheses.errors) out.push(hypothesisErrorText(e));
  return out;
}
