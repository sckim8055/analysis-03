import { describe, expect, it } from 'vitest';
import type { MappingDoc } from '../../../api/types-analysis';
import { fx2 } from '../../../test/fixtures-f2';
import { namesForDrag, placeFromDroppable } from './Board';
import {
  addProposedVariable,
  addSubFactor,
  addVariable,
  deleteSubFactor,
  deleteVariable,
  duplicateItems,
  emptyDraft,
  errorsFromServer,
  foreignItems,
  fromDoc,
  moveItems,
  POOL,
  rangeBetween,
  renameVariable,
  setReverse,
  setVariableType,
  toDoc,
  unmappedItems,
} from './model';

const ITEMS = ['xa1', 'xa2', 'xa3', 'xa4', 'm1', 'm2'];
const rev = (n: string) => n === 'xa3';
const text = (code: string) => `[${code}]`;
const err = (rec: { body: unknown }) => {
  const e = (rec.body as { error: { code: string; detail: unknown; message: string } }).error;
  return { code: e.code, detail: e.detail, message: e.message };
};
const doc = fx2.mappingDoc.body.body;

describe('매핑 보드 상태', () => {
  it('변수 추가 = 같은 이름 하위요인 하나, 풀에서 옮기면 코드북 역문항 표시', () => {
    let d = addVariable(emptyDraft(), 'independent', 'X');
    const sid = d.vars[0]!.subs[0]!.id;
    expect(d.vars[0]).toMatchObject({ name: 'X', type: 'independent', subs: [{ name: 'X', items: [] }] });
    const r = moveItems(d, ['xa1', 'xa3'], sid, rev);
    expect(r.ok).toBe(true);
    if (!r.ok) return;
    d = r.draft;
    expect(d.vars[0]!.subs[0]!.items).toEqual([
      { name: 'xa1', reverse: false },
      { name: 'xa3', reverse: true },
    ]);
    expect(unmappedItems(d, ITEMS)).toEqual(['xa2', 'xa4', 'm1', 'm2']);
  });

  it('하위요인 사이 이동은 옮기기 (한 문항은 한 곳에만), 풀로 빼기, 역문항 표시 유지', () => {
    let d = addSubFactor(addVariable(emptyDraft(), 'independent', 'X'), 'v1', 'xb');
    const [a, b] = d.vars[0]!.subs.map((s) => s.id) as [string, string];
    d = (moveItems(d, ['xa1', 'xa3'], a, rev) as { draft: typeof d }).draft;
    d = setReverse(d, a, 'xa1', true);
    d = (moveItems(d, ['xa1'], b, rev) as { draft: typeof d }).draft;
    expect(d.vars[0]!.subs[0]!.items.map((i) => i.name)).toEqual(['xa3']);
    expect(d.vars[0]!.subs[1]!.items).toEqual([{ name: 'xa1', reverse: true }]);
    expect(duplicateItems(d)).toEqual([]);
    d = (moveItems(d, ['xa1', 'xa3'], POOL, rev) as { draft: typeof d }).draft;
    expect(unmappedItems(d, ITEMS)).toEqual(ITEMS);
  });

  it('(T-41 전) 저장된 문서의 중복 문항은 옮기기를 막고 중복 목록에 나온다; 저장은 서버가 거부', () => {
    // 화면 입력: 기록한 매핑에 xa1 을 한 번 더 넣은 옛 문서 (서버 응답이 아니라 보드에 불러올 문서)
    const base: MappingDoc = fx2.mappingDoc.body.body;
    const dup: MappingDoc = {
      ...base,
      variables: [
        ...base.variables,
        {
          name: 'X2',
          type: 'other',
          sub_factors: [{ name: 'X2', items: [{ name: 'xa1', reverse: false }] }],
        },
      ],
    };
    const d = fromDoc(dup);
    expect(duplicateItems(d)).toEqual(['xa1']);
    const r = moveItems(d, ['xa1', 'xa2'], POOL, rev);
    expect(r).toEqual({ ok: false, blocked: ['xa1'] });
    expect(fx2.mappingPutDuplicateItem.status).toBe(422);
    const e2 = errorsFromServer(d, err(fx2.mappingPutDuplicateItem), text);
    expect(e2.items.xa1).toEqual(['[item_mapped_twice]: X/xa, X2/X2']);
  });

  it('제안 변수 넣기: 이미 있는 문항은 넣지 않고 blocked, 이름이 겹치면 _2', () => {
    const d0 = fromDoc(doc);
    const r = addProposedVariable(
      d0,
      { name: 'X', type: 'independent', subs: [{ name: 'X', items: ['xa1', 'nrm1'] }] },
      rev,
    );
    expect(r.blocked).toEqual(['xa1']);
    const added = r.draft.vars.at(-1)!;
    expect(added.name).toBe('X_2');
    expect(added.subs).toEqual([
      { id: expect.any(String), name: 'X_2', items: [{ name: 'nrm1', reverse: false }] },
    ]);
    // 넣을 문항이 없으면 변수도 만들지 않는다
    expect(
      addProposedVariable(d0, { name: 'Z', type: 'other', subs: [{ name: 'Z', items: ['xa1'] }] }, rev).draft,
    ).toBe(d0);
  });

  it('이름 바꾸기(하위요인 하나면 함께), 종류 바꾸기, 삭제하면 문항은 풀로', () => {
    let d = addVariable(emptyDraft(), 'independent', 'X');
    d = renameVariable(d, 'v1', 'Xn');
    expect(d.vars[0]!.subs[0]!.name).toBe('Xn');
    d = setVariableType(d, 'v1', 'mediator');
    expect(d.vars[0]!.type).toBe('mediator');
    d = (moveItems(d, ['m1'], d.vars[0]!.subs[0]!.id, rev) as { draft: typeof d }).draft;
    expect(unmappedItems(deleteSubFactor(d, d.vars[0]!.subs[0]!.id), ITEMS)).toContain('m1');
    expect(deleteVariable(d, 'v1').vars).toEqual([]);
  });

  it('문서 왕복과 표본에 없는 문항', () => {
    const d = fromDoc(doc);
    expect(toDoc(d, doc.sample_snapshot_id)).toEqual({
      sample_snapshot_id: doc.sample_snapshot_id,
      variables: doc.variables.map((v) => ({
        name: v.name,
        type: v.type,
        sub_factors: v.sub_factors.map((s) => ({ name: s.name, items: s.items })),
      })),
    });
    expect(foreignItems(d, ['xa1'])).toContain('y5');
  });

  it('Shift 범위 선택과 끌어 놓기 도우미', () => {
    expect(rangeBetween(['a', 'b', 'c', 'd'], 'd', 'b')).toEqual(['b', 'c', 'd']);
    expect(rangeBetween(['a'], 'x', 'a')).toEqual(['a']);
    expect(placeFromDroppable('place:s3')).toBe('s3');
    expect(placeFromDroppable('place:pool')).toBe(POOL);
    expect(placeFromDroppable('item:xa1')).toBeNull();
    expect(placeFromDroppable(undefined)).toBeNull();
    const sel = new Set(['xa3', 'xa1']);
    expect(namesForDrag(sel, 'xa1', ['xa1', 'xa2', 'xa3'])).toEqual(['xa1', 'xa3']);
    expect(namesForDrag(sel, 'xa2', ['xa1', 'xa2', 'xa3'])).toEqual(['xa2']);
  });
});

describe('서버 검사 오류 → 보드 요소 (기록한 오류 응답)', () => {
  it('duplicate_score_name: 이름이 겹친 하위요인 상자에', () => {
    const d = fromDoc(doc);
    const e = errorsFromServer(d, err(fx2.mappingErrorDuplicateScore), text);
    const xa = d.vars[0]!.subs.find((s) => s.name === 'xa')!;
    expect(e.subs[xa.id]).toEqual(['[duplicate_score_name]']);
    expect(e.general).toEqual([]);
  });

  it('invalid_document: loc 로 변수 카드에 (하위요인이 비었음)', () => {
    // 기록한 요청: [X, M(하위요인 없음)]
    const d = fromDoc({
      ...doc,
      variables: [doc.variables[0]!, { name: 'M', type: 'mediator', sub_factors: [] }],
    });
    const e = errorsFromServer(d, err(fx2.mappingErrorInvalid), text);
    expect(e.vars[d.vars[1]!.id]).toEqual(['[doc:no_sub_factors]']);
  });

  it('not_item: 보드에 있는 문항이면 그 문항에, 없으면 일반 오류', () => {
    const e1 = errorsFromServer(fromDoc(doc), err(fx2.mappingErrorNotItem), text);
    expect(e1.general).toEqual(['gender: [not_item]']);
    const withGender = fromDoc({
      ...doc,
      variables: [
        ...doc.variables,
        {
          name: 'G',
          type: 'other',
          sub_factors: [{ name: 'G', items: [{ name: 'gender', reverse: false }] }],
        },
      ],
    });
    expect(errorsFromServer(withGender, err(fx2.mappingErrorNotItem), text).items.gender).toEqual([
      '[not_item]',
    ]);
  });
});
