"""자료 모델: 원본 업로드(RawUpload), 코드북 항목(ColumnMeta), 자료(Dataset).

- ``RawUpload``: 원본 바이트, 파일 이름, 감지한 인코딩, SHA-256. 만든 뒤 바꿀 수 없다.
- ``Dataset``: 순서 있는 열(이름 → 셀 목록), ``row_ids`` (원래 행 번호, 1부터; 행을 제외해도
  다시 매기지 않음), 코드북(열마다 ColumnMeta), 제외된 행(row_id → 사유).
  공개 API 는 읽기 전용이며 값은 복사본으로 돌려준다. 바꾸는 일은 changelog 의 재생기만
  내부 메서드(_로 시작)로 한다.
"""

from __future__ import annotations

import copy
import hashlib
import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from dataprep.errors import DataprepError
from dataprep.values import format_code, nfc, normalize_cell

ROLES = ("item", "demographic", "other")
META_FIELDS = ("label", "value_labels", "role", "scale_min", "scale_max", "reverse")


@dataclass(frozen=True)
class RawUpload:
    """원본 업로드. ``sha256`` 은 ``data`` 에서 계산하므로 서로 어긋날 수 없다."""

    data: bytes = field(repr=False)
    file_name: str
    kind: str  # "csv" | "xlsx" | "sav"
    encoding: str | None  # 감지(또는 지정)한 인코딩. xlsx 는 None
    sheet: str | None = None  # xlsx 에서 읽은 시트 이름 (T-43; 그 밖은 None)

    def __post_init__(self) -> None:
        if not isinstance(self.data, bytes):
            raise TypeError("RawUpload.data 는 bytes 여야 함")

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()

    @property
    def size(self) -> int:
        return len(self.data)


def _check_scale_value(value: object, what: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{what} 는 숫자여야 함: {value!r}")
    v = float(value)
    if not math.isfinite(v):
        raise ValueError(f"{what} 가 유한하지 않음: {value!r}")
    return v


def normalize_value_labels(labels: Mapping[object, object] | None) -> dict[str, str]:
    """값 라벨 {코드: 라벨} 을 {정규 코드 문자열: NFC 라벨} 로 바꾼다 (코드가 겹치면 ValueError)."""
    out: dict[str, str] = {}
    for code, label in (labels or {}).items():
        key = format_code(code)
        if not isinstance(label, str):
            raise ValueError(f"값 라벨은 문자열이어야 함: {code!r} → {label!r}")
        if key in out:
            raise ValueError(f"값 라벨 코드가 겹침: {key!r}")
        out[key] = nfc(label)
    return out


@dataclass
class ColumnMeta:
    """코드북 항목. scale_min/scale_max/reverse 는 role == 'item' 일 때 쓰인다.

    reverse 는 문항 속성일 뿐 저장된 자료를 바꾸지 않는다.
    """

    label: str | None = None
    value_labels: dict[str, str] = field(default_factory=dict)
    role: str = "other"
    scale_min: float | None = None
    scale_max: float | None = None
    reverse: bool = False

    def __post_init__(self) -> None:
        if self.label is not None:
            if not isinstance(self.label, str):
                raise ValueError(f"label 은 문자열 또는 None: {self.label!r}")
            self.label = nfc(self.label)
        self.value_labels = normalize_value_labels(self.value_labels)
        if self.role not in ROLES:
            raise ValueError(f"role 은 {ROLES} 중 하나: {self.role!r}")
        self.scale_min = _check_scale_value(self.scale_min, "scale_min")
        self.scale_max = _check_scale_value(self.scale_max, "scale_max")
        if not isinstance(self.reverse, bool):
            raise ValueError(f"reverse 는 bool: {self.reverse!r}")

    def to_dict(self) -> dict:
        return {
            "label": self.label,
            "value_labels": dict(self.value_labels),
            "role": self.role,
            "scale_min": self.scale_min,
            "scale_max": self.scale_max,
            "reverse": self.reverse,
        }

    @classmethod
    def from_dict(cls, d: Mapping) -> ColumnMeta:
        unknown = set(d) - set(META_FIELDS)
        if unknown:
            raise ValueError(f"알 수 없는 코드북 필드: {sorted(unknown)}")
        return cls(**dict(d))

    def copy(self) -> ColumnMeta:
        return ColumnMeta.from_dict(self.to_dict())


class Dataset:
    """순서 있는 열, 안정적인 row_ids, 코드북, 제외 행."""

    def __init__(
        self,
        columns: Mapping[str, Iterable[object]],
        row_ids: Iterable[int] | None = None,
        codebook: Mapping[str, ColumnMeta | Mapping] | None = None,
        excluded: Mapping[int, str] | None = None,
    ) -> None:
        names: list[str] = []
        cols: dict[str, list] = {}
        problems: dict[str, list] = {"empty": [], "duplicates": [], "not_str": []}
        for position, (name, values) in enumerate(columns.items(), start=1):
            if not isinstance(name, str):
                problems["not_str"].append(position)
                continue
            key = nfc(name)
            if key.strip() == "":
                problems["empty"].append(position)
                continue
            if key in cols:
                problems["duplicates"].append(key)
                continue
            try:
                cols[key] = [normalize_cell(v) for v in values]
            except ValueError as exc:
                raise DataprepError(
                    "invalid_cell", f"열 {key!r} 에 쓸 수 없는 값", {"column": key, "error": str(exc)}
                ) from None
            names.append(key)
        if any(problems.values()):
            raise DataprepError("invalid_header", "열 이름이 비었거나 겹침", problems)

        lengths = {len(v) for v in cols.values()}
        if len(lengths) > 1:
            raise DataprepError(
                "length_mismatch", "열 길이가 서로 다름", {n: len(v) for n, v in cols.items()}
            )
        n_rows = lengths.pop() if lengths else (0 if row_ids is None else None)
        if row_ids is None:
            ids = list(range(1, (n_rows or 0) + 1))
        else:
            ids = list(row_ids)
            if n_rows is not None and len(ids) != n_rows:
                raise DataprepError(
                    "length_mismatch", "row_ids 길이가 열 길이와 다름",
                    {"row_ids": len(ids), "rows": n_rows},
                )
        for rid in ids:
            if isinstance(rid, bool) or not isinstance(rid, int) or rid < 1:
                raise DataprepError("invalid_row_id", "row_id 는 1 이상의 정수", {"row_id": repr(rid)})
        if len(set(ids)) != len(ids):
            raise DataprepError("invalid_row_id", "row_id 가 겹침", {})

        book: dict[str, ColumnMeta] = {}
        given = dict(codebook or {})
        unknown = sorted(set(nfc(k) for k in given) - set(names))
        if unknown:
            raise DataprepError("unknown_column", "코드북에 없는 열이 있음", {"columns": unknown})
        given = {nfc(k): v for k, v in given.items()}
        for name in names:
            meta = given.get(name)
            if meta is None:
                book[name] = ColumnMeta()
            elif isinstance(meta, ColumnMeta):
                book[name] = meta.copy()
            else:
                book[name] = ColumnMeta.from_dict(meta)

        excl: dict[int, str] = {}
        idset = set(ids)
        for rid, reason in dict(excluded or {}).items():
            if rid not in idset:
                raise DataprepError("unknown_row", "없는 행을 제외함", {"row_id": rid})
            if not isinstance(reason, str) or reason.strip() == "":
                raise DataprepError("reason_required", "제외 사유가 필요함", {"row_id": rid})
            excl[rid] = nfc(reason)

        self._names = names
        self._columns = cols
        self._row_ids = ids
        self._index = {rid: i for i, rid in enumerate(ids)}
        self._codebook = book
        self._excluded = excl

    # ---- 읽기 API (모두 복사본) ----
    @property
    def names(self) -> list[str]:
        return list(self._names)

    @property
    def row_ids(self) -> list[int]:
        return list(self._row_ids)

    @property
    def n_rows(self) -> int:
        return len(self._row_ids)

    @property
    def excluded(self) -> dict[int, str]:
        return dict(self._excluded)

    @property
    def included_row_ids(self) -> list[int]:
        return [rid for rid in self._row_ids if rid not in self._excluded]

    def has_column(self, name: str) -> bool:
        return name in self._columns

    def has_row(self, row_id: int) -> bool:
        return row_id in self._index

    def column(self, name: str) -> list:
        return list(self._require_column(name))

    def cell(self, row_id: int, name: str) -> float | str | None:
        return self._require_column(name)[self._require_row(row_id)]

    def meta(self, name: str) -> ColumnMeta:
        self._require_column(name)
        return self._codebook[name].copy()

    @property
    def codebook(self) -> dict[str, ColumnMeta]:
        return {n: self._codebook[n].copy() for n in self._names}

    def columns_with_role(self, role: str) -> list[str]:
        return [n for n in self._names if self._codebook[n].role == role]

    def copy(self) -> Dataset:
        new = object.__new__(Dataset)
        new._names = list(self._names)
        new._columns = {n: list(v) for n, v in self._columns.items()}
        new._row_ids = list(self._row_ids)
        new._index = dict(self._index)
        new._codebook = {n: m.copy() for n, m in self._codebook.items()}
        new._excluded = dict(self._excluded)
        return new

    def to_dict(self) -> dict:
        """JSON 으로 직렬화할 수 있는 dict (열 순서 유지)."""
        return {
            "columns": [{"name": n, "values": list(self._columns[n])} for n in self._names],
            "row_ids": list(self._row_ids),
            "codebook": [{"name": n, **self._codebook[n].to_dict()} for n in self._names],
            "excluded": [[rid, self._excluded[rid]] for rid in self._row_ids if rid in self._excluded],
        }

    @classmethod
    def from_dict(cls, d: Mapping) -> Dataset:
        columns = {c["name"]: c["values"] for c in d["columns"]}
        codebook = {}
        for entry in d.get("codebook", []):
            entry = dict(entry)
            codebook[entry.pop("name")] = entry
        excluded = {int(rid): reason for rid, reason in d.get("excluded", [])}
        return cls(columns, d["row_ids"], codebook, excluded)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Dataset):
            return NotImplemented
        return self.to_dict() == other.to_dict()

    def __repr__(self) -> str:
        return f"Dataset(rows={self.n_rows}, columns={len(self._names)}, excluded={len(self._excluded)})"

    # ---- 내부 변경 (changelog 재생기만 사용) ----
    def _require_column(self, name: str) -> list:
        try:
            return self._columns[name]
        except (KeyError, TypeError):
            raise DataprepError("unknown_column", f"없는 열: {name!r}", {"column": name}) from None

    def _require_row(self, row_id: int) -> int:
        try:
            return self._index[row_id]
        except (KeyError, TypeError):
            raise DataprepError("unknown_row", f"없는 행: {row_id!r}", {"row_id": row_id}) from None

    def _set_cell(self, row_id: int, name: str, value: float | str | None) -> None:
        self._require_column(name)[self._require_row(row_id)] = value

    def _get_meta_field(self, name: str, fld: str):
        self._require_column(name)
        return copy.deepcopy(getattr(self._codebook[name], fld))

    def _set_meta_field(self, name: str, fld: str, value) -> None:
        self._require_column(name)
        setattr(self._codebook[name], fld, copy.deepcopy(value))

    def _set_excluded(self, row_id: int, reason: str | None) -> None:
        self._require_row(row_id)
        if reason is None:
            self._excluded.pop(row_id, None)
        else:
            self._excluded[row_id] = reason

    def _add_column(self, name: str, values: list, meta: ColumnMeta) -> None:
        assert name not in self._columns and len(values) == len(self._row_ids)
        self._names.append(name)
        self._columns[name] = list(values)
        self._codebook[name] = meta.copy()

    def _remove_column(self, name: str) -> None:
        self._require_column(name)
        self._names.remove(name)
        del self._columns[name]
        del self._codebook[name]
