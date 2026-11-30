// 프로젝트 설정 (표시): p 값 표기 A/B/C, 소수 자리, 별표 위치, 유의수준 → PUT docs/settings.
// API 에 저장 기능이 없는 설정(작은 집단 기준, 요인분석 판정 기준값)은 꾸며 내지 않고 목록으로만 알린다.
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { Button } from '../../../components/Button';
import { Field } from '../../../components/Field';
import { useToast } from '../../../components/Toast';
import { ko } from '../../../i18n/ko';
import { displayCell, parseStrictNumber } from '../../../lib/cells';
import { api } from '../../../api/client';
import { qk, useMeta } from '../../../api/hooks';
import { useSettingsDoc } from './hooks';
import { F4Error } from './parts';
import type { SettingsBody } from '../../../api/types-results';

const DECIMAL_KINDS = ['estimate', 'se', 'statistic', 'percent', 'df', 'ci', 'other'] as const;

interface FormState {
  p_mode: 'A' | 'B' | 'C';
  star_target: 'statistic' | 'beta';
  alpha: string;
  decimals: Record<string, string>;
}

function formFrom(body: SettingsBody | undefined): FormState {
  const decimals: Record<string, string> = {};
  for (const k of DECIMAL_KINDS) {
    const v = body?.display.decimals[k];
    decimals[k] = typeof v === 'number' ? displayCell(v) : '';
  }
  return {
    p_mode: body?.display.p_mode ?? 'C',
    star_target: body?.display.star_target ?? 'statistic',
    alpha: displayCell(body?.alpha ?? 0.05),
    decimals,
  };
}

export function ProjectSettings({ pid }: { pid: string }) {
  const toast = useToast();
  const qc = useQueryClient();
  const doc = useSettingsDoc(pid);
  const meta = useMeta();
  const [f, setF] = useState<FormState>(() => formFrom(undefined));
  useEffect(() => setF(formFrom(doc.data?.body)), [doc.data]);

  const decimalErrors: Record<string, string | undefined> = {};
  const decimals: Record<string, number> = {};
  for (const k of DECIMAL_KINDS) {
    const text = f.decimals[k] ?? '';
    if (text.trim() === '') continue;
    const v = parseStrictNumber(text);
    if (v === null || !Number.isInteger(v) || v < 0) decimalErrors[k] = ko.analysis.decimalInvalid;
    else decimals[k] = v;
  }
  const alpha = parseStrictNumber(f.alpha);
  const alphaError = alpha === null || !(alpha > 0 && alpha < 1) ? ko.analysis.alphaInvalid : undefined;
  const invalid = alphaError !== undefined || Object.values(decimalErrors).some(Boolean);

  const save = useMutation({
    mutationFn: () =>
      api.putDoc<SettingsBody>(pid, 'settings', {
        display: { p_mode: f.p_mode, decimals, star_target: f.star_target },
        alpha: alpha!,
      }),
    onSuccess: async (d) => {
      toast.show(ko.analysis.psSaved(String(d.version)), 'ok');
      // 표·문장·판정은 이 설정으로 서버가 다시 렌더링한다
      qc.setQueryData(qk.doc(pid, 'settings', 'latest'), d);
      const keys = [
        qk.runTablesAll(pid),
        qk.spssAll(pid),
        qk.evaluation(pid),
        qk.planStatus(pid),
        qk.workspace(pid),
      ];
      await Promise.all(keys.map((queryKey) => qc.invalidateQueries({ queryKey })));
    },
  });

  const sg = meta.data?.small_group_threshold;
  return (
    <section className="project-settings" aria-labelledby="ps-title">
      <h2 id="ps-title">{ko.analysis.psTitle}</h2>
      <p className="muted">{ko.analysis.psHint}</p>
      {doc.error ? <F4Error error={doc.error} /> : null}
      {doc.data === null ? <p className="muted">{ko.analysis.psDefault}</p> : null}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (!invalid) save.mutate();
        }}
      >
        <fieldset className="radio-group">
          <legend>{ko.analysis.pMode}</legend>
          {(['A', 'B', 'C'] as const).map((m) => (
            <label key={m} className="check">
              <input
                type="radio"
                name="p_mode"
                value={m}
                checked={f.p_mode === m}
                onChange={() => setF((x) => ({ ...x, p_mode: m }))}
              />
              {ko.analysis.pModes[m]}
            </label>
          ))}
        </fieldset>
        <fieldset className="decimals">
          <legend>{ko.analysis.decimalsTitle}</legend>
          {DECIMAL_KINDS.map((k) => (
            <Field key={k} label={ko.analysis.decimalKinds[k]} error={decimalErrors[k]}>
              {(c) => (
                <input
                  {...c}
                  inputMode="numeric"
                  size={3}
                  value={f.decimals[k] ?? ''}
                  onChange={(e) => setF((x) => ({ ...x, decimals: { ...x.decimals, [k]: e.target.value } }))}
                />
              )}
            </Field>
          ))}
          <p className="field-hint">{ko.analysis.decimalsP}</p>
        </fieldset>
        <Field label={ko.analysis.starTarget}>
          {(c) => (
            <select
              {...c}
              value={f.star_target}
              onChange={(e) =>
                setF((x) => ({ ...x, star_target: e.target.value as FormState['star_target'] }))
              }
            >
              {Object.entries(ko.analysis.starTargets).map(([v, t]) => (
                <option key={v} value={v}>
                  {t}
                </option>
              ))}
            </select>
          )}
        </Field>
        <Field label={ko.analysis.alpha} error={alphaError}>
          {(c) => (
            <input
              {...c}
              inputMode="decimal"
              value={f.alpha}
              onChange={(e) => setF((x) => ({ ...x, alpha: e.target.value }))}
            />
          )}
        </Field>
        {save.error ? <F4Error error={save.error} /> : null}
        <Button type="submit" variant="primary" busy={save.isPending} disabled={invalid}>
          {ko.analysis.psSave}
        </Button>
      </form>
      <section aria-labelledby="ps-unsupported" className="notice notice-info">
        <h3 id="ps-unsupported">{ko.analysis.psUnsupportedTitle}</h3>
        <ul>
          {sg ? (
            <li>
              {ko.analysis.psSmallGroup(
                displayCell(sg.default ?? null),
                displayCell(sg.min ?? null),
                displayCell(sg.max ?? null),
              )}
            </li>
          ) : null}
          <li>{ko.analysis.psEfa}</li>
          <li>{ko.analysis.psEfaThresholds}</li>
        </ul>
      </section>
    </section>
  );
}
