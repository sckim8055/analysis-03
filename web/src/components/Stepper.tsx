import { NavLink } from 'react-router-dom';
import { ko } from '../i18n/ko';
import type { StepStatus } from '../lib/steps';
import { Badge, type BadgeTone } from './Badge';

export interface StepperItem {
  n: number;
  title: string;
  to: string;
  status: StepStatus;
  locked: boolean;
}

const TONE: Record<StepStatus, BadgeTone> = { not_started: 'neutral', done: 'ok', stale: 'warn' };

/** 왼쪽 단계 목록. 잠긴 단계는 링크가 아니라 설명이 붙은 글자로 그린다. */
export function Stepper({ items, label }: { items: StepperItem[]; label: string }) {
  return (
    <nav aria-label={label} className="stepper">
      <ol>
        {items.map((s) => {
          const body = (
            <>
              <span className="stepper-no">{s.n}</span>
              <span className="stepper-title">{s.title}</span>
              <Badge tone={s.locked ? 'neutral' : TONE[s.status]}>
                {s.locked ? ko.steps.locked : ko.steps.status[s.status]}
              </Badge>
            </>
          );
          return (
            <li key={s.n} className="stepper-item">
              {s.locked ? (
                <span className="stepper-link is-locked" aria-disabled="true" title={ko.steps.lockedHint}>
                  {body}
                </span>
              ) : (
                <NavLink
                  to={s.to}
                  className={({ isActive }) => ['stepper-link', isActive ? 'is-active' : ''].join(' ')}
                >
                  {body}
                </NavLink>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
