// 결과표: 왼쪽 메뉴(분석 묶음별 끝난 실행) + 고른 분석의 결과 (plan 4.8).
import { useMemo } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { ko } from '../../../i18n/ko';
import { displayCell } from '../../../lib/cells';
import { useCategories, usePlan } from '../../../api/hooks';
import { useWorkspace } from '../../../state/WorkspaceContext';
import { usePlanStatus, useRecordRuns } from './hooks';
import { analysisVariables, buildMenu, FAMILIES } from './logic';
import { F4Error, VerificationLegend } from './parts';
import { RunPage, type GroupNaming } from './RunPage';
import type { AnalysisGroup } from '../../../api/types-results';
import type { CategoryVariable } from '../../../api/types-workspace';

/** 집단 이름(값 라벨이 있으면 라벨)·크기 (서버가 계획에 적은 집단 크기). */
export function useGroupNaming(pid: string): GroupNaming {
  const plan = usePlan(pid);
  const { ws } = useWorkspace();
  const cats = useCategories(pid, ws.sample?.snapshotId);
  return useMemo(() => {
    const vars = (cats.data?.variables ?? []) as unknown as CategoryVariable[];
    const sizes = (plan.data?.body.settings.comparison_sizes ?? null) as Record<string, number> | null;
    return {
      label: (g: AnalysisGroup) => {
        const v = vars.find((x) => x.column === g.variable);
        const c = v?.categories.find((k) => k.value === g.value);
        const value = displayCell(g.value);
        return ko.analysis.groupValue(g.variable, c?.label ? `${value} ${c.label}` : value);
      },
      size: (g: AnalysisGroup) => {
        const n = sizes?.[displayCell(g.value)];
        return typeof n === 'number' ? displayCell(n) : '';
      },
    };
  }, [cats.data, plan.data]);
}

export function ResultBrowser({ pid }: { pid: string }) {
  const [params] = useSearchParams();
  const selected = params.get('a');
  const cell = params.get('cell');
  const plan = usePlan(pid);
  const status = usePlanStatus(pid);
  useRecordRuns(pid, status.data);
  const naming = useGroupNaming(pid);
  const menu = useMemo(
    () => buildMenu(plan.data?.body.analyses ?? [], status.data ?? undefined),
    [plan.data, status.data],
  );
  if (plan.isLoading || status.isLoading) return <p className="muted">{ko.common.loading}</p>;
  if (plan.error) return <F4Error error={plan.error} />;
  if (status.error) return <F4Error error={status.error} />;
  if (!plan.data) return <p className="muted">{ko.analysis.noPlan}</p>;

  const entry = selected === null ? undefined : [...menu.values()].flat().find((e) => e.id === selected);
  const any = [...menu.values()].some((xs) => xs.length > 0);
  const link = (id: string) => `?view=results&a=${encodeURIComponent(id)}`;
  return (
    <div className="result-browser">
      <nav className="result-menu" aria-label={ko.analysis.menuLabel}>
        <ul>
          {FAMILIES.map((f) => {
            const items = menu.get(f) ?? [];
            return (
              <li key={f}>
                <span className="result-family">{ko.analysis.families[f]}</span>
                {items.length === 0 ? (
                  <span className="muted small">{ko.analysis.familyEmpty}</span>
                ) : (
                  <ul>
                    {items.map((e) => {
                      const current = selected === e.id;
                      const vars = analysisVariables(e.analysis);
                      return (
                        <li key={`${f}-${e.id}`}>
                          <Link to={link(e.id)} aria-current={current ? 'page' : undefined}>
                            {e.id}
                            {vars ? ` · ${vars}` : ''}
                            {e.status?.stale ? ` (${ko.analysis.staleLabel})` : ''}
                          </Link>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </li>
            );
          })}
          <li>
            <Link to="?view=hypotheses" className="result-family">
              {ko.analysis.hypothesisMenu}
            </Link>
          </li>
        </ul>
      </nav>
      <div className="result-main">
        <VerificationLegend />
        {entry ? (
          <RunPage key={entry.id} pid={pid} entry={entry} naming={naming} initialAddress={cell} />
        ) : (
          <p className="muted">{any ? ko.analysis.pickRun : ko.analysis.noRuns}</p>
        )}
      </div>
    </div>
  );
}
