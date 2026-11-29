"""단계 내보내기 모델: 4개 시트를 일반 리스트로 돌려준다 (xlsx 쓰기는 이 티켓 범위 밖).

시트
- data: 머리글 [row_id, 제외 사유, 열…] + 모든 행 (제외 행도 포함, 사유 칸으로 구분)
- codebook: [변수, 라벨, 역할, 척도 최소, 척도 최대, 역문항, 값 라벨(정규 JSON)]
- changelog: [순번, 작업, 작업자, 사유, 매개변수(정규 JSON)]
- meta: [항목, 값] — snapshot_hash, base_hash, 행 수, 제외 행 수, 작업 수, 그리고 호출자가
  넘긴 항목(원본 SHA-256, sample_hash, 시각 등; 이 함수는 시각을 만들지 않음)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from dataprep.canonical import canonical_bytes
from dataprep.changelog import ChangeLog, Snapshot
from dataprep.errors import DataprepError

DATA_HEADER_FIXED = ["row_id", "제외 사유"]
CODEBOOK_HEADER = ["변수", "라벨", "역할", "척도 최소", "척도 최대", "역문항", "값 라벨"]
CHANGELOG_HEADER = ["순번", "작업", "작업자", "사유", "매개변수"]
META_HEADER = ["항목", "값"]


def _json(obj) -> str:
    return canonical_bytes(obj).decode("utf-8")


def step_export(
    snapshot: Snapshot,
    changelog: ChangeLog | Iterable[Mapping],
    meta: Mapping[str, object] | Iterable[tuple[str, object]] = (),
) -> dict[str, list[list]]:
    ds = snapshot.dataset
    excluded = ds.excluded
    names = ds.names
    columns = [ds.column(n) for n in names]
    data = [DATA_HEADER_FIXED + names]
    for i, rid in enumerate(ds.row_ids):
        data.append([rid, excluded.get(rid)] + [col[i] for col in columns])

    codebook = [list(CODEBOOK_HEADER)]
    for n in names:
        m = ds.meta(n)
        codebook.append([n, m.label, m.role, m.scale_min, m.scale_max, m.reverse, _json(m.value_labels)])

    entries = changelog.to_list() if isinstance(changelog, ChangeLog) else [dict(e) for e in changelog]
    if len(entries) != snapshot.n_ops:
        raise DataprepError(
            "changelog_mismatch", "스냅숏의 작업 수와 변경 기록 길이가 다름",
            {"snapshot_ops": snapshot.n_ops, "changelog": len(entries)},
        )
    log_rows = [list(CHANGELOG_HEADER)]
    for e in entries:
        log_rows.append([e["seq"], e["op"], e.get("operator", ""), e.get("reason", ""), _json(e["params"])])

    computed = [
        ("snapshot_hash", snapshot.snapshot_hash),
        ("base_hash", snapshot.base_hash),
        ("rows", ds.n_rows),
        ("excluded_rows", len(excluded)),
        ("operations", snapshot.n_ops),
    ]
    extra = list(meta.items()) if isinstance(meta, Mapping) else [tuple(x) for x in meta]
    clash = sorted({k for k, _ in extra} & {k for k, _ in computed})
    if clash:
        raise DataprepError("meta_key_conflict", "계산되는 메타 항목과 이름이 겹침", {"keys": clash})
    meta_rows = [list(META_HEADER)] + [[k, v] for k, v in computed + extra]
    return {"data": data, "codebook": codebook, "changelog": log_rows, "meta": meta_rows}
