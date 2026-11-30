// 위 막대의 비교 집단 선택기: 인구통계 변수를 고르면 계획의 비교 집단을 정한다 (POST /plan; 저장된 계획의
// 다른 설정은 그대로). 인구통계 변수 목록은 확정한 표본 스냅숏의 범주 빈도 API 에서 받는다.
import { useMutation } from '@tanstack/react-query';
import { Badge } from '../../../components/Badge';
import { useToast } from '../../../components/Toast';
import { ko } from '../../../i18n/ko';
import { formatCount } from '../../../lib/counts';
import { useWorkspace } from '../../../state/WorkspaceContext';
import { f4api } from './api';
import { useCategories, useInvalidatePlan, usePlanDoc, useServerWorkspace } from './hooks';
import { requestSettings } from './logic';
import { f4ErrorText } from './parts';
import type { CategoryVariable } from './types';

export function ComparisonGroupSelect() {
  const { project, steps } = useWorkspace();
  const pid = project.id;
  const ready = steps[2]?.status === 'done';
  const ws = useServerWorkspace(pid, ready);
  const sid = ready ? ws.data?.confirmed_sample?.snapshot_id : undefined;
  const cats = useCategories(pid, sid);
  const plan = usePlanDoc(pid, ready);
  const toast = useToast();
  const invalidate = useInvalidatePlan(pid);
  const current = (plan.data?.body.settings.comparison_group as string | null | undefined) ?? '';
  const vars = (cats.data?.variables ?? []) as unknown as CategoryVariable[];
  const small = (plan.data?.body.issues ?? []).filter(
    (i) => i.code === 'group_small' || i.code === 'group_too_small',
  );

  const choose = useMutation({
    mutationFn: (column: string) =>
      f4api.makePlan(pid, {
        ...requestSettings(plan.data?.body.settings),
        comparison_group: column === '' ? null : column,
        comparison_codes: null,
      }),
    onSuccess: async (_d, column) => {
      toast.show(column === '' ? ko.groupSelect.cleared : ko.groupSelect.saved(column), 'ok');
      await invalidate();
    },
    onError: (e) => toast.show(f4ErrorText(e), 'danger'),
  });

  const disabled = !ready || sid === undefined || choose.isPending;
  return (
    <label className="topbar-group">
      <span className="muted">{ko.topbar.group}</span>
      <select
        disabled={disabled}
        value={ready ? current : ''}
        title={!ready ? ko.groupSelect.needSample : undefined}
        onChange={(e) => choose.mutate(e.target.value)}
      >
        <option value="">{ready ? ko.groupSelect.none : ko.topbar.groupPlaceholder}</option>
        {vars.map((v) => (
          <option key={v.column} value={v.column}>
            {ko.groupSelect.option(v.column, formatCount(v.categories.length))}
          </option>
        ))}
        {current !== '' && !vars.some((v) => v.column === current) ? (
          <option value={current}>{current}</option>
        ) : null}
      </select>
      {choose.isPending ? <span className="muted small">{ko.groupSelect.saving}</span> : null}
      {small.length > 0 ? (
        <span title={small.map((i) => ko.analysis.issue[i.code] ?? i.code).join(' / ')}>
          <Badge tone="warn">{ko.groupSelect.smallWarn(formatCount(small.length))}</Badge>
        </span>
      ) : null}
    </label>
  );
}
