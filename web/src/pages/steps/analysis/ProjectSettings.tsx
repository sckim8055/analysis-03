// 프로젝트 설정 → PUT docs/settings (T-41: 서버가 검사하는 설정 문서; 모르는 키는 서버가 거부).
// 기본값은 GET /meta 의 settings_defaults, 허용 범위는 /meta 의 small_group_threshold·efa_thresholds.
// 화면은 입력 글자를 수로 읽어 범위만 확인한다 (통계 계산 없음).
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';
import { api } from '../../../api/client';
import { qk, useMeta } from '../../../api/hooks';
import type { SettingsBody } from '../../../api/types-results';
import type { Meta, ThresholdKey } from '../../../api/types-workspace';
import { Button } from '../../../components/Button';
import { Field } from '../../../components/Field';
import { useToast } from '../../../components/Toast';
import { ko } from '../../../i18n/ko';
import { displayCell, parseStrictNumber } from '../../../lib/cells';
import { formatCount } from '../../../lib/counts';
import { BOOT_MIN, bootMax } from '../../../lib/limits';
import { useSettingsDoc } from './hooks';
import { F4Error } from './parts';

const DECIMAL_KINDS = ['estimate', 'se', 'statistic', 'percent', 'df', 'ci', 'other'] as const;
const EFA_KEYS: ThresholdKey[] = [
  'communality',
  'loading',
  'cross_loading',
  'cumulative_variance',
  'hide_below',
];

interface FormState {
  p_mode: 'A' | 'B' | 'C';
  star_target: 'statistic' | 'beta';
  decimals: Record<string, string>;
  alpha: string;
  small_group_threshold: string;
  efa: Record<string, string>;
  harman_threshold: string;
  font_name: string;
  font_size: string;
  boot: string;
  conf: string;
}

const txt = (v: number | undefined) => (typeof v === 'number' ? displayCell(v) : '');

/** 저장된 문서(없으면 빈 객체)를 서버 기본값 위에 얹어 양식으로. */
export function formFrom(
  body: Partial<SettingsBody> | undefined,
  defaults: Partial<SettingsBody>,
): FormState {
  const d = { ...defaults, ...body };
  const decimals: Record<string, string> = {};
  for (const k of DECIMAL_KINDS) decimals[k] = txt(d.display?.decimals[k]);
  const efa: Record<string, string> = {};
  for (const k of EFA_KEYS) efa[k] = txt(d.efa_thresholds?.[k]);
  return {
    p_mode: d.display?.p_mode ?? 'C',
    star_target: d.display?.star_target ?? 'statistic',
    decimals,
    alpha: txt(d.alpha),
    small_group_threshold: txt(d.small_group_threshold),
    efa,
    harman_threshold: txt(d.harman_threshold),
    font_name: d.report?.font_name ?? '',
    font_size: txt(d.report?.font_size),
    boot: txt(d.boot),
    conf: txt(d.conf),
  };
}

interface Checked {
  body: SettingsBody | null;
  errors: Record<string, string | undefined>;
}

/** 양식 → 설정 문서 (범위를 벗어나면 그 칸의 오류). */
export function checkForm(f: FormState, meta: Meta | undefined): Checked {
  const errors: Record<string, string | undefined> = {};
  const num = (key: string, text: string, ok: (v: number) => boolean, msg: string): number => {
    const v = parseStrictNumber(text);
    if (v === null || !ok(v)) errors[key] = msg;
    return v ?? 0;
  };
  const decimals: Record<string, number> = {};
  for (const k of DECIMAL_KINDS) {
    const t = f.decimals[k] ?? '';
    if (t.trim() === '') continue;
    decimals[k] = num(`dec_${k}`, t, (v) => Number.isInteger(v) && v >= 0, ko.analysis.decimalInvalid);
  }
  const alpha = num('alpha', f.alpha, (v) => v > 0 && v < 1, ko.analysis.alphaInvalid);
  const sg = meta?.small_group_threshold;
  const small = num(
    'small',
    f.small_group_threshold,
    (v) => Number.isInteger(v) && v >= (sg?.min ?? 1) && v <= (sg?.max ?? 10000),
    ko.analysis.smallGroupInvalid,
  );
  const efa = {} as Record<ThresholdKey, number>;
  for (const k of EFA_KEYS) {
    const r = meta?.efa_thresholds[k];
    efa[k] = num(
      `efa_${k}`,
      f.efa[k] ?? '',
      (v) => r === undefined || (v >= r.min && v <= r.max),
      ko.analysis.rangeInvalid(displayCell(r?.min ?? null), displayCell(r?.max ?? null)),
    );
  }
  const harman = num('harman', f.harman_threshold, (v) => v > 0 && v < 100, ko.analysis.harmanInvalid);
  const fontName = f.font_name.trim();
  if (fontName === '' || fontName.length > 100) errors.font_name = ko.analysis.fontNameInvalid;
  const fontSize = num('font_size', f.font_size, (v) => v >= 6 && v <= 30, ko.analysis.fontSizeInvalid);
  const boot = num(
    'boot',
    f.boot,
    (v) => Number.isInteger(v) && (v === 0 || (v >= BOOT_MIN && v <= bootMax(meta))),
    ko.analysis.bootDefaultInvalid(formatCount(BOOT_MIN), formatCount(bootMax(meta))),
  );
  const conf = num('conf', f.conf, (v) => v > 0 && v < 100, ko.analysis.confInvalid);
  if (Object.values(errors).some(Boolean)) return { body: null, errors };
  return {
    errors,
    body: {
      display: { p_mode: f.p_mode, decimals, star_target: f.star_target },
      alpha,
      small_group_threshold: small,
      efa_thresholds: efa,
      harman_threshold: harman,
      report: { font_name: fontName, font_size: fontSize },
      boot,
      conf,
    },
  };
}

export function ProjectSettings({ pid }: { pid: string }) {
  const toast = useToast();
  const qc = useQueryClient();
  const doc = useSettingsDoc(pid);
  const meta = useMeta();
  const [f, setF] = useState<FormState>(() => formFrom(undefined, {}));
  useEffect(() => {
    if (meta.data)
      setF(formFrom(doc.data?.body, (meta.data.settings_defaults ?? {}) as Partial<SettingsBody>));
  }, [doc.data, meta.data]);
  const set = (patch: Partial<FormState>) => setF((x) => ({ ...x, ...patch }));
  const { body, errors } = checkForm(f, meta.data);

  const save = useMutation({
    mutationFn: () => api.putDoc<SettingsBody>(pid, 'settings', body!),
    onSuccess: async (d) => {
      toast.show(ko.analysis.psSaved(String(d.version)), 'ok');
      qc.setQueryData(qk.doc(pid, 'settings', 'latest'), d);
      // 표·문장·판정·계획 점검은 이 설정으로 서버가 다시 만든다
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

  const text = (key: keyof FormState, label: string, error: string | undefined, mode = 'decimal') => (
    <Field label={label} error={error}>
      {(c) => (
        <input
          {...c}
          inputMode={mode as 'decimal' | 'numeric' | 'text'}
          value={f[key] as string}
          onChange={(e) => set({ [key]: e.target.value } as Partial<FormState>)}
        />
      )}
    </Field>
  );

  if (meta.isLoading || doc.isLoading) return <p className="muted">{ko.common.loading}</p>;
  return (
    <section className="project-settings" aria-labelledby="ps-title">
      <h2 id="ps-title">{ko.analysis.psTitle}</h2>
      <p className="muted">{ko.analysis.psHint}</p>
      {doc.error ? <F4Error error={doc.error} /> : null}
      {meta.error ? <F4Error error={meta.error} /> : null}
      {doc.data === null ? <p className="muted">{ko.analysis.psDefault}</p> : null}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (body !== null) save.mutate();
        }}
      >
        <fieldset>
          <legend>{ko.analysis.psDisplay}</legend>
          <fieldset className="radio-group">
            <legend>{ko.analysis.pMode}</legend>
            {(['A', 'B', 'C'] as const).map((m) => (
              <label key={m} className="check">
                <input
                  type="radio"
                  name="p_mode"
                  value={m}
                  checked={f.p_mode === m}
                  onChange={() => set({ p_mode: m })}
                />
                {ko.analysis.pModes[m]}
              </label>
            ))}
          </fieldset>
          <fieldset className="decimals">
            <legend>{ko.analysis.decimalsTitle}</legend>
            {DECIMAL_KINDS.map((k) => (
              <Field key={k} label={ko.analysis.decimalKinds[k]} error={errors[`dec_${k}`]}>
                {(c) => (
                  <input
                    {...c}
                    inputMode="numeric"
                    size={3}
                    value={f.decimals[k] ?? ''}
                    onChange={(e) => set({ decimals: { ...f.decimals, [k]: e.target.value } })}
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
                onChange={(e) => set({ star_target: e.target.value as FormState['star_target'] })}
              >
                {Object.entries(ko.analysis.starTargets).map(([v, t]) => (
                  <option key={v} value={v}>
                    {t}
                  </option>
                ))}
              </select>
            )}
          </Field>
          {text('alpha', ko.analysis.alpha, errors.alpha)}
        </fieldset>
        <fieldset>
          <legend>{ko.analysis.psSampleTitle}</legend>
          {text('small_group_threshold', ko.analysis.smallGroup, errors.small, 'numeric')}
          <fieldset>
            <legend>{ko.analysis.efaThresholdsTitle}</legend>
            {EFA_KEYS.map((k) => (
              <Field key={k} label={ko.measurement.thresholdNames[k]} error={errors[`efa_${k}`]}>
                {(c) => (
                  <input
                    {...c}
                    inputMode="decimal"
                    value={f.efa[k] ?? ''}
                    onChange={(e) => set({ efa: { ...f.efa, [k]: e.target.value } })}
                  />
                )}
              </Field>
            ))}
          </fieldset>
          {text('harman_threshold', ko.analysis.harman, errors.harman)}
          <p className="field-hint">{ko.analysis.psEfa}</p>
        </fieldset>
        <fieldset>
          <legend>{ko.analysis.psReportTitle}</legend>
          {text('font_name', ko.analysis.fontName, errors.font_name, 'text')}
          {text('font_size', ko.analysis.fontSize, errors.font_size)}
        </fieldset>
        <fieldset>
          <legend>{ko.analysis.psPlanTitle}</legend>
          {text('boot', ko.analysis.bootDefault, errors.boot, 'numeric')}
          {text('conf', ko.analysis.confDefault, errors.conf)}
        </fieldset>
        {save.error ? <F4Error error={save.error} /> : null}
        <Button type="submit" variant="primary" busy={save.isPending} disabled={body === null}>
          {ko.analysis.psSave}
        </Button>
      </form>
    </section>
  );
}
