// F8: 변경 기록에서 병합 다시 정의·풀기 항목의 이름 ("region_r 다시 정의 (3번째)").
// n번째 = 그 열을 만든(recode_to_new_column) 뒤 몇 번째 정의인가 (만들기 1, 다시 정의할 때마다 하나씩; 열을 지우고 다시
// 만들면 1 부터). 기록의 순서만 세며, 되돌리기(undo)는 세지 않는다.
import type { ChangeEntry } from '../../../api/types';
import { ko } from '../../../i18n/ko';

const str = (v: unknown) => (typeof v === 'string' ? v : '');

export function remergeOpTitle(entry: ChangeEntry, entries: readonly ChangeEntry[]): string | null {
  if (entry.op === 'drop_derived_column') return ko.remerge.opTitle.drop(str(entry.params.column));
  if (entry.op !== 'redefine_derived_column') return null;
  const column = str(entry.params.column);
  let n = 0;
  for (const e of entries) {
    if (e.seq > entry.seq) break;
    if (e.op === 'recode_to_new_column' && str(e.params.new_name) === column) n = 1;
    else if (e.op === 'redefine_derived_column' && str(e.params.column) === column) n += 1;
    else if (e.op === 'drop_derived_column' && str(e.params.column) === column) n = 0;
  }
  return ko.remerge.opTitle.redefine(column, String(n));
}
