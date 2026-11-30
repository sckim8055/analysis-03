import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { ko } from '../../../i18n/ko';
import { fx2 } from '../../../test/fixtures-f2';
import { CategoryLimitBadges, CategoryLimitsNote } from './CategoryLimits';

const meta = fx2.meta.body; // 기록한 /meta (T-43 limits)

describe('범주 수 한도 표시', () => {
  it('넘는 한도만 표시 (빈도표는 위험, 교차표·분산분석은 경고)', () => {
    render(<CategoryLimitBadges meta={meta} n={21} />);
    expect(screen.getByText(ko.limits.overAnova('20'))).toBeTruthy();
    expect(screen.queryByText(ko.limits.overCrosstab('50'))).toBeNull();
    render(<CategoryLimitBadges meta={meta} n={201} />);
    expect(screen.getByText(ko.limits.overFrequency('200')).className).toContain('badge-danger');
    expect(screen.getAllByText(ko.limits.overCrosstab('50'))).toHaveLength(1);
  });

  it('/meta 에 limits 가 없으면 (예전 서버) 한도를 지어내지 않고 그리지 않는다', () => {
    const old = { ...meta, limits: undefined } as unknown as typeof meta;
    const { container } = render(
      <>
        <CategoryLimitsNote meta={old} />
        <CategoryLimitBadges meta={old} n={10000} />
      </>,
    );
    expect(container.textContent).toBe('');
  });
});
