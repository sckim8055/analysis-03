// 모형 판정 패널: 서버(POST /model/match)의 판정을 그대로 보여 준다.
// 대응한 PROCESS 모형 번호와 역할 지정 / 대응 없음이면 가까운 후보와 그려야 할·지워야 할 간선 /
// 구조 오류 / 다중 X·Y 분리 미리보기 / 하나의 모형으로 안 되면 "가설별로 나눠 분석" 안내.
import { ErrorNotice } from '../../../components/ErrorNotice';
import { Badge } from '../../../components/Badge';
import { ko } from '../../../i18n/ko';
import { describeDiff, describeError } from './describe';
import { nodeName } from './graphState';
import type { Candidate, ExpandedMatch, Graph, MatchResponse, MatchResult } from '../../../api/types-model';

export interface MatchPanelProps {
  graph: Graph;
  data: MatchResponse | undefined;
  error: unknown;
  pending: boolean;
}

const ROLE_ORDER = ['X', 'M1', 'M2', 'M3', 'M4', 'W', 'Z', 'Y'];

function roleLabel(role: string): string {
  return role.startsWith('M') && role.length > 1 ? `M${role.slice(1)}` : role;
}

function Assignment({ graph, assignment }: { graph: Graph; assignment: Record<string, string | null> }) {
  const roles = Object.keys(assignment).sort((a, b) => ROLE_ORDER.indexOf(a) - ROLE_ORDER.indexOf(b));
  return (
    <dl className="facts">
      {roles.map((r) => {
        const id = assignment[r];
        return (
          <div key={r} className="mv-fact">
            <dt>{roleLabel(r)}</dt>
            <dd>{id ? nodeName(graph, id) : ko.common.none}</dd>
          </div>
        );
      })}
    </dl>
  );
}

function CandidateView({ graph, c }: { graph: Graph; c: Candidate }) {
  const lines = [
    ...c.missing_nodes.map((r) => ko.model.match.missingNode(roleLabel(r))),
    ...c.missing.map((d) => describeDiff(d, true)),
    ...c.extra.map((d) => describeDiff(d, false)),
    ...c.extra_nodes.map((id) => ko.model.match.extraNode(nodeName(graph, id))),
  ];
  return (
    <li className="mv-candidate">
      <strong>{ko.model.match.candidate(String(c.model), String(c.n_mediators))}</strong>
      <ul>
        {lines.map((l, i) => (
          <li key={i}>{l}</li>
        ))}
      </ul>
    </li>
  );
}

function Summary({ graph, m }: { graph: Graph; m: MatchResult }) {
  if (m.status === 'matched' && m.model !== null) {
    return (
      <div className="mv-match-ok">
        <p>
          <Badge tone="ok">{ko.model.match.matched(String(m.model))}</Badge>{' '}
          <span className="muted">{ko.model.match.mediators(String(m.n_mediators ?? 0))}</span>
        </p>
        <p className="mv-small muted">{ko.model.match.matchedHint}</p>
        <h4>{ko.model.match.assignment}</h4>
        {m.assignment ? <Assignment graph={graph} assignment={m.assignment} /> : null}
        {m.arguments && m.arguments.cov.length > 0 ? (
          <p>
            {ko.model.match.covariates}: {m.arguments.cov.join(', ')}
          </p>
        ) : null}
      </div>
    );
  }
  if (m.status === 'regression') {
    return (
      <div>
        <p>
          <Badge tone="info">{ko.model.match.regression}</Badge>
        </p>
        <p>
          {ko.model.match.predictors}: {m.predictors.join(', ')}
        </p>
      </div>
    );
  }
  if (m.status === 'ambiguous') {
    return (
      <div>
        <p>
          <Badge tone="warn">{ko.model.match.ambiguous}</Badge>
        </p>
        <ul>
          {m.matches.map((x, i) => (
            <li key={i}>{ko.model.match.matched(String(x.model))}</li>
          ))}
        </ul>
      </div>
    );
  }
  if (m.status === 'no_match') {
    return (
      <div>
        <p>
          <Badge tone="warn">{ko.model.match.noMatch}</Badge>
        </p>
        <h4>{ko.model.match.nearest}</h4>
        <ul className="mv-candidates">
          {m.candidates.map((c) => (
            <CandidateView key={`${c.model}-${c.n_mediators}`} graph={graph} c={c} />
          ))}
        </ul>
      </div>
    );
  }
  return (
    <div>
      <p>
        <Badge tone="danger">{ko.model.match.error}</Badge>
      </p>
      <ul className="mv-errors">
        {m.errors.map((e, i) => (
          <li key={i}>{describeError(e, graph)}</li>
        ))}
      </ul>
    </div>
  );
}

function decisionText(graph: Graph, d: Record<string, unknown>): string[] {
  const name = (x: unknown) => (typeof x === 'string' ? nodeName(graph, x) : '');
  const others = Array.isArray(d.others) ? d.others.map(name).join(', ') : '';
  const out = [ko.model.match.expandedFocal(name(d.focal))];
  if (others)
    out.push(
      d.others_as === 'cov' ? ko.model.match.othersAsCov(others) : ko.model.match.othersDropped(others),
    );
  return out;
}

function Expansion({ graph, items }: { graph: Graph; items: ExpandedMatch[] }) {
  return (
    <section className="mv-expansion" aria-label={ko.model.match.expansion}>
      <h4>{ko.model.match.expansion}</h4>
      <p className="muted mv-small">{ko.model.match.expansionHint}</p>
      <ol>
        {items.map((x, i) => (
          <li key={i}>
            <ul className="mv-decisions">
              {x.graph.decisions
                .flatMap((d) => decisionText(graph, d))
                .map((t, j) => (
                  <li key={j}>{t}</li>
                ))}
            </ul>
            <Summary graph={x.graph} m={x.match} />
          </li>
        ))}
      </ol>
    </section>
  );
}

export function needsSplit(r: MatchResponse): boolean {
  const m = r.match;
  if (m.status === 'no_match' || m.status === 'ambiguous') return true;
  if (m.status !== 'error') return false;
  const multi =
    r.expanded.length > 0 || m.errors.some((e) => e.code === 'multiple_x' || e.code === 'multiple_y');
  // X·Y 여럿: 나눈 그래프가 모두 지원되면 (서버 supported) 그대로 저장·분석된다 (T-41)
  return multi && !isMultiSupported(r);
}

/** X·Y 가 여럿이고 서버가 나눈 그래프가 모두 지원 모형·회귀인지 (서버 supported). */
export function isMultiSupported(r: MatchResponse): boolean {
  return r.expanded.length > 1 && r.supported === true;
}

export function MatchPanel({ graph, data, error, pending }: MatchPanelProps) {
  const empty = graph.nodes.length === 0;
  return (
    <section className="mv-match panel" aria-labelledby="mv-match-title" aria-live="polite">
      <h2 id="mv-match-title">{ko.model.match.title}</h2>
      {empty ? <p className="muted">{ko.model.match.empty}</p> : null}
      {!empty && pending ? <p className="muted">{ko.model.match.pending}</p> : null}
      {!empty && error ? <ErrorNotice error={error} /> : null}
      {!empty && data ? (
        <>
          <Summary graph={graph} m={data.match} />
          {data.expanded.length > 0 ? <Expansion graph={graph} items={data.expanded} /> : null}
          {isMultiSupported(data) ? (
            <p className="notice notice-ok" role="note">
              {ko.model.match.multiSupported}
            </p>
          ) : null}
          {needsSplit(data) ? (
            <div className="notice notice-warn" role="note">
              <strong>{ko.model.match.split}</strong>
              <p>{ko.model.match.splitHint}</p>
            </div>
          ) : null}
        </>
      ) : null}
    </section>
  );
}
