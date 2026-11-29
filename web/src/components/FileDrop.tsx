import { useId, useRef, useState, type DragEvent, type KeyboardEvent } from 'react';
import { ko } from '../i18n/ko';

export interface FileDropProps {
  /** 받을 확장자 (점 없이, 소문자) */
  accept: readonly string[];
  onFile: (file: File) => void;
  onReject?: (message: string) => void;
  disabled?: boolean;
}

function ext(name: string): string {
  const i = name.lastIndexOf('.');
  return i < 0 ? '' : name.slice(i + 1).toLowerCase();
}

/** 끌어 놓기 또는 눌러서 파일 고르기 (Enter·Space 로도 열림). 파일 이름은 글자로만 보여 줌. */
export function FileDrop({ accept, onFile, onReject, disabled = false }: FileDropProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const hintId = useId();
  const [over, setOver] = useState(false);
  const [chosen, setChosen] = useState<string | null>(null);

  function take(file: File | undefined) {
    if (!file) return;
    if (!accept.includes(ext(file.name))) {
      setChosen(null);
      onReject?.(ko.fileDrop.rejectedType);
      return;
    }
    setChosen(file.name);
    onFile(file);
  }

  function onDrop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setOver(false);
    if (disabled) return;
    take(e.dataTransfer.files[0]);
  }

  function onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    if (disabled) return;
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      inputRef.current?.click();
    }
  }

  return (
    <div
      className={['filedrop', over ? 'is-over' : '', disabled ? 'is-disabled' : ''].join(' ')}
      role="button"
      tabIndex={disabled ? -1 : 0}
      aria-disabled={disabled || undefined}
      aria-describedby={hintId}
      aria-label={ko.fileDrop.choose}
      onClick={() => !disabled && inputRef.current?.click()}
      onKeyDown={onKeyDown}
      onDragOver={(e) => {
        e.preventDefault();
        if (!disabled) setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={onDrop}
    >
      <span className="filedrop-prompt">{ko.fileDrop.prompt}</span>
      <span id={hintId} className="filedrop-hint">
        {ko.fileDrop.accepted}
      </span>
      {chosen !== null ? <span className="filedrop-chosen">{ko.fileDrop.selected(chosen)}</span> : null}
      <input
        ref={inputRef}
        type="file"
        className="visually-hidden"
        tabIndex={-1}
        aria-hidden="true"
        accept={accept.map((a) => `.${a}`).join(',')}
        data-testid="filedrop-input"
        disabled={disabled}
        onClick={(e) => e.stopPropagation()}
        onChange={(e) => {
          take(e.target.files?.[0]);
          e.target.value = '';
        }}
      />
    </div>
  );
}
