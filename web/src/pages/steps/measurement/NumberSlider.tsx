import { useId, useState } from 'react';
import { ko } from '../../../i18n/ko';
import { parseStrictNumber } from '../../../lib/cells';

/**
 * 슬라이더 + 숫자 입력칸 (계획서 4.5: 슬라이더 옆에서 정확한 값을 직접 입력).
 * 값은 사용자가 정하는 설정(기준값)이며 통계 값이 아니다. 범위 밖·숫자가 아닌 입력은 적용하지 않고 알린다.
 */
export function NumberSlider({
  label,
  value,
  min,
  max,
  step,
  onChange,
  disabled = false,
  integer = false,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  onChange: (v: number) => void;
  disabled?: boolean;
  integer?: boolean;
}) {
  const id = useId();
  const [text, setText] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const shown = text ?? String(value);

  function commit(raw: string) {
    setText(raw);
    const v = parseStrictNumber(raw);
    if (v === null || v < min || v > max || (integer && !Number.isInteger(v))) {
      setProblem(ko.measurement.rangeError(String(min), String(max)));
      return;
    }
    setProblem(null);
    onChange(v);
  }

  return (
    <div className="number-slider">
      <label htmlFor={`${id}-range`}>{label}</label>
      <input
        id={`${id}-range`}
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        disabled={disabled}
        onChange={(e) => {
          setText(null);
          setProblem(null);
          onChange(Number(e.target.value));
        }}
      />
      <input
        className="num-input"
        aria-label={ko.measurement.exactValue(label)}
        inputMode="decimal"
        value={shown}
        disabled={disabled}
        aria-invalid={problem !== null || undefined}
        aria-describedby={problem ? `${id}-err` : undefined}
        onChange={(e) => commit(e.target.value)}
        onBlur={() => {
          if (problem === null) setText(null);
        }}
      />
      {problem ? (
        <span id={`${id}-err`} className="field-error" role="alert">
          {problem}
        </span>
      ) : null}
    </div>
  );
}
