// 열 변수 (T-41 mapping.columns): 인구통계 열 하나를 그대로 모형 변수로 쓴다 (X = 이분형 예측변수, W·Z = 조절,
// COV = 통제, G = 집단). 조절변수 종류(이분형·다범주·연속)와 기준 집단은 저장할 때 서버가 표본에서 정한다
// (화면은 값을 세지 않음) — 저장된 문서의 derived 를 그대로 보인다.
import {
  MAPPING_COLUMN_TYPES,
  type MappingColumnDoc,
  type MappingColumnType,
} from '../../../api/types-analysis';
import { ko } from '../../../i18n/ko';
import { displayCell } from '../../../lib/cells';
import { useWorkspace } from '../../../state/WorkspaceContext';
import { CategoryLimitsNote } from '../limits/CategoryLimits';
import type { Draft } from './model';

export function ColumnVariables({
  columns,
  draft,
  saved,
  derived = [],
  onSet,
}: {
  /** 인구통계 역할의 열 (지금 스냅숏 코드북) */
  columns: readonly string[];
  draft: Draft;
  /** 저장된 매핑의 열 변수 (서버 derived 포함) */
  saved: readonly MappingColumnDoc[];
  /** F7: 3단계 병합으로 만든 열과 원래 열 (서버 snapshot.derived_columns) */
  derived?: readonly { column: string; source: string }[];
  onSet: (name: string, type: MappingColumnType | null) => void;
}) {
  const { meta } = useWorkspace();
  return (
    <section className="panel" aria-labelledby="colvars-title">
      <h2 id="colvars-title">{ko.mapping.colVarsTitle}</h2>
      <p className="muted small">{ko.mapping.colVarsHint}</p>
      <CategoryLimitsNote meta={meta} />
      {columns.length === 0 ? <p className="muted">{ko.mapping.colVarsNone}</p> : null}
      {columns.length > 0 ? (
        <table className="simple-table compact">
          <thead>
            <tr>
              <th scope="col">{ko.mapping.colVarsCols.column}</th>
              <th scope="col">{ko.mapping.colVarsCols.type}</th>
              <th scope="col">{ko.mapping.colVarsCols.kind}</th>
              <th scope="col">{ko.mapping.colVarsCols.reference}</th>
            </tr>
          </thead>
          <tbody>
            {columns.map((c) => {
              const cur = draft.columns.find((x) => x.name === c);
              const d = saved.find((x) => x.name === c && x.type === cur?.type)?.derived ?? null;
              return (
                <tr key={c} data-testid={`colvar-${c}`}>
                  <th scope="row">
                    {c}
                    {derived.some((x) => x.column === c) ? (
                      <span className="colvar-derived muted" data-testid={`colvar-derived-${c}`}>
                        {ko.mappingF7.derivedFrom(derived.find((x) => x.column === c)!.source)}
                      </span>
                    ) : null}
                  </th>
                  <td>
                    <select
                      aria-label={ko.mapping.colVarType(c)}
                      value={cur?.type ?? ''}
                      onChange={(e) => onSet(c, (e.target.value || null) as MappingColumnType | null)}
                    >
                      <option value="">{ko.mapping.colVarUnused}</option>
                      {MAPPING_COLUMN_TYPES.map((t) => (
                        <option key={t} value={t}>
                          {ko.mapping.colVarTypes[t]}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td>
                    {cur === undefined
                      ? ''
                      : d === null
                        ? ko.mapping.colVarAfterSave
                        : ko.mapping.moderatorKinds[d.moderator_kind]}
                  </td>
                  <td>{d && d.reference_code !== null ? displayCell(d.reference_code) : ''}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      ) : null}
    </section>
  );
}
