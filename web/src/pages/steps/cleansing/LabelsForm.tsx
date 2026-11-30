// F7 "고급": 변수 라벨·값 라벨 편집 (드문 작업이라 접힌 곳에 둔다). 값 목록은 서버 프로파일의 값과 이미 있는 라벨 코드.
import { useState, type FormEvent } from 'react';
import type { Codebook } from '../../../api/types';
import type { ColumnProfile } from '../../../api/types-workspace';
import { Button } from '../../../components/Button';
import { ErrorNotice } from '../../../components/ErrorNotice';
import { Field } from '../../../components/Field';
import { ko } from '../../../i18n/ko';
import { byValueOrder, codeKey } from '../../../lib/cells';
import { useChangeRunner } from '../useChangeRunner';

function ColumnLabels({
  column,
  codebook,
  profile,
}: {
  column: string;
  codebook: Codebook;
  profile?: ColumnProfile;
}) {
  const t = ko.cleansingF7;
  const meta = codebook[column];
  const [label, setLabel] = useState(meta?.label ?? '');
  const [values, setValues] = useState<Record<string, string>>(() => ({ ...(meta?.value_labels ?? {}) }));
  const runner = useChangeRunner();
  const codes: string[] = [];
  for (const f of byValueOrder(profile?.frequencies ?? [])) if (f.numeric) codes.push(codeKey(f.value));
  for (const k of Object.keys(meta?.value_labels ?? {})) if (!codes.includes(k)) codes.push(k);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const clean = Object.fromEntries(
      Object.entries(values)
        .map(([k, v]) => [k, v.trim()] as const)
        .filter(([, v]) => v !== ''),
    );
    const next = label.trim() === '' ? null : label.trim();
    await runner.run(
      [
        { op: 'set_label', params: { column, label: next }, reason: '' },
        { op: 'set_value_labels', params: { column, labels: clean }, reason: '' },
      ],
      t.labelsSaved,
    );
  }

  return (
    <form onSubmit={submit} className="labels-form">
      <Field label={t.variableLabel}>
        {(c) => <input {...c} value={label} maxLength={500} onChange={(e) => setLabel(e.target.value)} />}
      </Field>
      {codes.length === 0 ? <p className="muted">{t.labelsNoValues}</p> : null}
      <div className="labels-grid">
        {codes.map((code) => (
          <label key={code} className="labels-row">
            <span className="labels-code">{code}</span>
            <input
              aria-label={t.valueLabelOf(code)}
              placeholder={code}
              value={values[code] ?? ''}
              maxLength={200}
              onChange={(e) => setValues((v) => ({ ...v, [code]: e.target.value }))}
            />
          </label>
        ))}
      </div>
      <ErrorNotice error={runner.error} />
      <Button type="submit" busy={runner.busy}>
        {t.labelsSave}
      </Button>
    </form>
  );
}

export function LabelsForm({
  columns,
  codebook,
  profiles,
  snapshotId,
}: {
  columns: string[];
  codebook: Codebook;
  profiles: Map<string, ColumnProfile>;
  snapshotId: string;
}) {
  const t = ko.cleansingF7;
  const [column, setColumn] = useState('');
  return (
    <section className="panel" aria-labelledby="labels-title">
      <h3 id="labels-title">{t.labelsTitle}</h3>
      <Field label={t.labelsColumn}>
        {(c) => (
          <select {...c} value={column} onChange={(e) => setColumn(e.target.value)}>
            <option value="">{ko.common.select}</option>
            {columns.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
        )}
      </Field>
      {column ? (
        <ColumnLabels
          key={`${snapshotId}-${column}`}
          column={column}
          codebook={codebook}
          profile={profiles.get(column)}
        />
      ) : null}
    </section>
  );
}
