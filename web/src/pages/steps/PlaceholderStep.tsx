import { ko } from '../../i18n/ko';

/** 4~9단계 자리표시 (뒤 작업에서 routes.tsx 의 한 줄을 바꿔 대체). */
export function PlaceholderStep({ n }: { n: number }) {
  const name = ko.steps.names[n - 1] ?? '';
  return (
    <section className="step">
      <h1>{ko.steps.placeholderTitle(name)}</h1>
      <p className="muted">{ko.steps.placeholderBody}</p>
    </section>
  );
}
