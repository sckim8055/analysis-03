// 범주 수 한도 안내 (T-43; 값은 GET /meta 의 limits). 범주형 변수를 고르는 곳(인구통계 선택, 열 변수)에 보인다.
// 변수의 범주 수는 서버 범주 빈도 API 가 준 목록의 길이일 뿐이다 (값을 세지 않음).
import type { Meta } from '../../../api/types-workspace';
import { Badge } from '../../../components/Badge';
import { ko } from '../../../i18n/ko';
import { formatCount } from '../../../lib/counts';
import { limitOf } from '../../../lib/limits';
import '../upload/upload.css';

/** 한도 안내 한 줄. /meta 에 limits 가 없으면 그리지 않는다. */
export function CategoryLimitsNote({ meta }: { meta: Meta | undefined }) {
  const freq = limitOf(meta, 'frequency_categories');
  const cross = limitOf(meta, 'crosstab_categories');
  const cells = limitOf(meta, 'crosstab_cells');
  const anova = limitOf(meta, 'anova_groups');
  const group = limitOf(meta, 'group_categories');
  if ([freq, cross, cells, anova, group].some((v) => v === undefined)) return null;
  return (
    <p className="muted small" data-testid="category-limits">
      {ko.limits.categories(
        formatCount(freq!),
        formatCount(cross!),
        formatCount(cells!),
        formatCount(anova!),
        formatCount(group!),
      )}
    </p>
  );
}

/** 변수 하나의 범주 수가 넘는 한도 표시 (넘는 것이 없으면 없음). */
export function CategoryLimitBadges({ meta, n }: { meta: Meta | undefined; n: number }) {
  const over: { key: string; text: string; tone: 'danger' | 'warn' }[] = [];
  const freq = limitOf(meta, 'frequency_categories');
  const cross = limitOf(meta, 'crosstab_categories');
  const anova = limitOf(meta, 'anova_groups');
  if (freq !== undefined && n > freq)
    over.push({ key: 'f', text: ko.limits.overFrequency(formatCount(freq)), tone: 'danger' });
  if (cross !== undefined && n > cross)
    over.push({ key: 'c', text: ko.limits.overCrosstab(formatCount(cross)), tone: 'warn' });
  if (anova !== undefined && n > anova)
    over.push({ key: 'a', text: ko.limits.overAnova(formatCount(anova)), tone: 'warn' });
  if (over.length === 0) return null;
  return (
    <span className="limit-badges" data-testid="category-limit-badges">
      {over.map((o) => (
        <Badge key={o.key} tone={o.tone}>
          {o.text}
        </Badge>
      ))}
    </span>
  );
}
