import { useState, type FormEvent, type KeyboardEvent } from 'react';
import { Button } from '../../../components/Button';
import { ko } from '../../../i18n/ko';

/** 이름 입력 (브라우저 prompt() 대신 인라인). Enter 저장, Esc 취소. */
export function NameForm({
  label,
  initial = '',
  submitText,
  onSubmit,
  onCancel,
}: {
  label: string;
  initial?: string;
  submitText: string;
  onSubmit: (name: string) => void;
  onCancel: () => void;
}) {
  const [value, setValue] = useState(initial);
  const [problem, setProblem] = useState<string | null>(null);

  function submit(e: FormEvent) {
    e.preventDefault();
    const name = value.trim();
    if (name === '') {
      setProblem(ko.mapping.nameRequired);
      return;
    }
    onSubmit(name);
  }

  function onKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'Escape') {
      e.preventDefault();
      e.stopPropagation();
      onCancel();
    }
  }

  return (
    <form className="inline-name" onSubmit={submit}>
      <input
        aria-label={label}
        value={value}
        autoFocus
        maxLength={64}
        onKeyDown={onKeyDown}
        onChange={(e) => {
          setValue(e.target.value);
          setProblem(null);
        }}
      />
      <Button type="submit" variant="primary">
        {submitText}
      </Button>
      <Button onClick={onCancel}>{ko.common.cancel}</Button>
      {problem ? (
        <span className="field-error" role="alert">
          {problem}
        </span>
      ) : null}
    </form>
  );
}

/** 이름 + "이름 바꾸기" 단추 (누르면 NameForm). */
export function InlineName({
  name,
  label,
  onRename,
  className,
}: {
  name: string;
  label: string;
  onRename: (name: string) => void;
  className?: string;
}) {
  const [editing, setEditing] = useState(false);
  if (editing) {
    return (
      <NameForm
        label={label}
        initial={name}
        submitText={ko.common.save}
        onSubmit={(n) => {
          onRename(n);
          setEditing(false);
        }}
        onCancel={() => setEditing(false)}
      />
    );
  }
  return (
    <span className={className}>
      <strong>{name}</strong>{' '}
      <Button variant="ghost" onClick={() => setEditing(true)} aria-label={ko.mapping.renameOf(name)}>
        {ko.common.rename}
      </Button>
    </span>
  );
}
