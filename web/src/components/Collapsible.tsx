import type { ReactNode } from 'react';
import './collapsible.css';

/**
 * 접힌 블록 (F7: "고급", "세부 정보(재현용)" 같은 드문 내용). 기본은 접힘.
 * 네이티브 details/summary 라 키보드(Tab → Enter/Space)로 열고 닫는다.
 */
export function Collapsible({
  summary,
  children,
  className,
  defaultOpen = false,
  testId,
}: {
  summary: ReactNode;
  children: ReactNode;
  className?: string;
  defaultOpen?: boolean;
  testId?: string;
}) {
  return (
    <details
      className={['collapsible', className].filter(Boolean).join(' ')}
      open={defaultOpen || undefined}
      data-testid={testId}
    >
      <summary>{summary}</summary>
      <div className="collapsible-body">{children}</div>
    </details>
  );
}
