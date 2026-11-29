export interface ProgressBarProps {
  /** 0~100 정수 (src/lib/counts.ts percent) */
  value: number;
  label: string;
  text: string;
}

export function ProgressBar({ value, label, text }: ProgressBarProps) {
  return (
    <div className="progress">
      <div
        className="progress-track"
        role="progressbar"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={value}
        aria-valuetext={text}
      >
        <div className="progress-fill" style={{ width: `${value}%` }} />
      </div>
      <span className="progress-text">{text}</span>
    </div>
  );
}
