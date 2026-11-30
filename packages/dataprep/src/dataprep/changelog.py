"""변경 기록(ChangeLog)과 스냅숏(Snapshot = apply(원자료, 변경 기록)).

변경 기록은 덧붙이기만 하는 작업 목록이다. 항목마다
``{"seq": 순번(1부터), "op": 작업, "operator": 작업자, "reason": 사유, "params": {...}}``
이며 모두 JSON 으로 직렬화할 수 있고, 다시 재생할 수 있을 만큼의 자료를 담는다.

작업
- ``set_value(row_id, column, old, new)``: 셀 하나를 바꾼다. 재생할 때 현재 값이 old 와
  다르면 ``old_value_mismatch`` 오류 (조용히 덮어쓰지 않음).
- ``replace_values(column, mapping)``: 열 전체(제외 행 포함)에서 값을 한 번에 바꾼다.
  값과 키는 타입까지 같아야 맞는다 (1.0 과 '1' 은 다름). 연쇄 치환은 하지 않는다.
- ``exclude_row(row_id, reason)`` (사유 필수), ``restore_row(row_id)``: 행 제외·복원.
  행은 지우지 않고 제외 표시만 하며 row_id 는 다시 매기지 않는다.
- ``set_role``, ``set_scale``, ``set_reverse``, ``set_value_labels``, ``set_label``: 코드북.
  ``set_reverse`` 는 문항 속성일 뿐 저장된 자료를 바꾸지 않는다.
- ``recode_to_new_column(source, new_name, mapping, labels)``: 원래 열은 그대로 두고
  새 열(맨 뒤)을 만든다. mapping 에 없는 값은 그대로 옮긴다. 새 열은 원래 열의 라벨·역할·
  척도·역문항 속성을 이어받고, 값 라벨은 labels 로 정한다. 이미 있는 이름이면 오류.
- ``undo(sequence_no)``: 보정 항목을 덧붙인다 (기록을 고쳐 쓰지 않음). 재생할 때 대상
  작업이 바꾼 칸들이 지금도 그 작업 직후 값이어야 하며, 아니면 ``undo_conflict``.
  undo 항목을 다시 undo 하면 원래 작업을 되살린다. 이미 취소된 작업은 다시 취소할 수 없다.

``ChangeLog(base=원자료)`` 로 만들면 작업을 덧붙일 때마다 현재 상태에 적용해 검사하고,
실패한 작업은 덧붙이지 않는다 (덧붙이기만 하는 기록에 깨진 항목이 남지 않게).
"""

from __future__ import annotations

import copy
import math
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from dataprep.canonical import snapshot_hash
from dataprep.errors import DataprepError
from dataprep.model import ROLES, ColumnMeta, Dataset, normalize_value_labels
from dataprep.values import cells_equal, nfc, normalize_cell

OPS = (
    "set_value",
    "replace_values",
    "exclude_row",
    "restore_row",
    "set_role",
    "set_scale",
    "set_reverse",
    "set_value_labels",
    "set_label",
    "recode_to_new_column",
    "undo",
)


def _bad(message: str, details: dict | None = None) -> DataprepError:
    return DataprepError("invalid_operation", message, details)


def _row_id(value) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise _bad("row_id 는 1 이상의 정수", {"row_id": repr(value)})
    return value


def _name(value, what: str = "column") -> str:
    if not isinstance(value, str) or value.strip() == "":
        raise _bad(f"{what} 는 비어 있지 않은 문자열", {what: repr(value)})
    return nfc(value)


def _new_name(value) -> str:
    """새 열 이름: 비어 있지 않고 제어 문자(Cc)가 없어야 한다 (T-43; 업로드 머리글과 같은 규칙)."""
    name = _name(value, "new_name")
    if any(unicodedata.category(ch) == "Cc" for ch in name):
        raise _bad("new_name 에 제어 문자(탭·줄바꿈 등)를 쓸 수 없음", {"new_name": repr(value)})
    return name


def _cell(value, what: str):
    try:
        return normalize_cell(value)
    except ValueError as exc:
        raise _bad(f"{what}: {exc}") from None


def _mapping(mapping) -> list[list]:
    items = list(mapping.items()) if isinstance(mapping, Mapping) else [tuple(p) for p in mapping]
    out: list[list] = []
    for pair in items:
        if len(pair) != 2:
            raise _bad("mapping 은 (원래 값, 새 값) 쌍이어야 함")
        old = _cell(pair[0], "mapping 의 원래 값")
        new = _cell(pair[1], "mapping 의 새 값")
        if any(cells_equal(old, o) for o, _ in out):
            raise _bad("mapping 의 원래 값이 겹침", {"value": old})
        out.append([old, new])
    if not out:
        raise _bad("mapping 이 비어 있음")
    return out


def _labels(labels) -> dict[str, str]:
    try:
        return normalize_value_labels(labels)
    except ValueError as exc:
        raise _bad(f"값 라벨: {exc}") from None


def _scale_number(value, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise _bad(f"{what} 는 유한한 숫자", {what: repr(value)})
    return float(value)


def normalize_params(op: str, params: Mapping) -> dict:
    """작업 매개변수를 검사해 정규 형태(JSON 가능)로 돌려준다. 잘못되면 invalid_operation."""
    p = dict(params)

    def take(*keys: str) -> list:
        unknown = set(p) - set(keys)
        missing = [k for k in keys if k not in p]
        if unknown or missing:
            raise _bad(
                f"{op} 의 매개변수가 맞지 않음",
                {"unknown": sorted(unknown), "missing": missing},
            )
        return [p[k] for k in keys]

    if op == "set_value":
        row_id, column, old, new = take("row_id", "column", "old", "new")
        return {
            "row_id": _row_id(row_id),
            "column": _name(column),
            "old": _cell(old, "old"),
            "new": _cell(new, "new"),
        }
    if op == "replace_values":
        column, mapping = take("column", "mapping")
        return {"column": _name(column), "mapping": _mapping(mapping)}
    if op in ("exclude_row", "restore_row"):
        (row_id,) = take("row_id")
        return {"row_id": _row_id(row_id)}
    if op == "set_role":
        column, role = take("column", "role")
        if role not in ROLES:
            raise _bad(f"role 은 {ROLES} 중 하나", {"role": repr(role)})
        return {"column": _name(column), "role": role}
    if op == "set_scale":
        column, lo, hi = take("column", "scale_min", "scale_max")
        lo, hi = _scale_number(lo, "scale_min"), _scale_number(hi, "scale_max")
        if not lo < hi:
            raise _bad("scale_min < scale_max 이어야 함", {"scale_min": lo, "scale_max": hi})
        return {"column": _name(column), "scale_min": lo, "scale_max": hi}
    if op == "set_reverse":
        column, reverse = take("column", "reverse")
        if not isinstance(reverse, bool):
            raise _bad("reverse 는 bool", {"reverse": repr(reverse)})
        return {"column": _name(column), "reverse": reverse}
    if op == "set_value_labels":
        column, labels = take("column", "labels")
        return {"column": _name(column), "labels": _labels(labels)}
    if op == "set_label":
        column, label = take("column", "label")
        if label is not None and not isinstance(label, str):
            raise _bad("label 은 문자열 또는 None")
        return {"column": _name(column), "label": None if label is None else nfc(label)}
    if op == "recode_to_new_column":
        source, new_name, mapping, labels = take("source", "new_name", "mapping", "labels")
        return {
            "source": _name(source, "source"),
            "new_name": _new_name(new_name),
            "mapping": _mapping(mapping),
            "labels": _labels(labels),
        }
    if op == "undo":
        (target,) = take("target")
        if isinstance(target, bool) or not isinstance(target, int) or target < 1:
            raise _bad("undo 대상은 1 이상의 순번", {"target": repr(target)})
        return {"target": target}
    raise _bad(f"알 수 없는 작업: {op!r}", {"op": repr(op), "known": list(OPS)})


def normalize_entry(entry: Mapping, expected_seq: int | None = None) -> dict:
    unknown = set(entry) - {"seq", "op", "operator", "reason", "params"}
    if unknown:
        raise _bad("알 수 없는 항목 필드", {"fields": sorted(unknown)})
    seq = entry.get("seq")
    if isinstance(seq, bool) or not isinstance(seq, int) or seq < 1:
        raise _bad("seq 는 1 이상의 정수", {"seq": repr(seq)})
    if expected_seq is not None and seq != expected_seq:
        raise _bad("seq 가 1 부터 연속이 아님", {"seq": seq, "expected": expected_seq})
    op = entry.get("op")
    operator = entry.get("operator", "")
    reason = entry.get("reason", "")
    if not isinstance(operator, str) or not isinstance(reason, str):
        raise _bad("operator, reason 은 문자열", {"seq": seq})
    reason = nfc(reason)
    if op == "exclude_row" and reason.strip() == "":
        raise DataprepError("reason_required", "행 제외에는 사유가 필요함", {"seq": seq})
    params = normalize_params(op, entry.get("params", {}))
    if op == "undo" and params["target"] >= seq:
        raise _bad("undo 는 앞선 순번만 대상으로 함", {"seq": seq, "target": params["target"]})
    return {"seq": seq, "op": op, "operator": nfc(operator), "reason": reason, "params": params}


# ---------------------------------------------------------------------------
# 재생기
# ---------------------------------------------------------------------------


def _column_state(ds: Dataset, name: str):
    if not ds.has_column(name):
        return None
    return {"values": ds.column(name), "meta": ds.meta(name).to_dict()}


def _get(ds: Dataset, slot: tuple):
    kind = slot[0]
    if kind == "cell":
        return ds.cell(slot[2], slot[1])
    if kind == "meta":
        return ds._get_meta_field(slot[1], slot[2])
    if kind == "excluded":
        ds._require_row(slot[1])
        return ds.excluded.get(slot[1])
    if kind == "column":
        return _column_state(ds, slot[1])
    raise AssertionError(slot)


def _set(ds: Dataset, slot: tuple, value) -> None:
    kind = slot[0]
    if kind == "cell":
        ds._set_cell(slot[2], slot[1], value)
    elif kind == "meta":
        ds._set_meta_field(slot[1], slot[2], value)
    elif kind == "excluded":
        ds._set_excluded(slot[1], value)
    elif kind == "column":
        if ds.has_column(slot[1]):
            ds._remove_column(slot[1])
        if value is not None:
            ds._add_column(slot[1], value["values"], ColumnMeta.from_dict(value["meta"]))
    else:
        raise AssertionError(slot)


def _equal(slot: tuple, a, b) -> bool:
    kind = slot[0]
    if kind == "cell":
        return cells_equal(a, b)
    if kind == "column":
        if a is None or b is None:
            return a is None and b is None
        return (
            len(a["values"]) == len(b["values"])
            and all(cells_equal(x, y) for x, y in zip(a["values"], b["values"]))
            and a["meta"] == b["meta"]
        )
    return type(a) is type(b) and a == b


def _slot_text(slot: tuple) -> dict:
    return {"kind": slot[0], "target": list(slot[1:])}


class _Replayer:
    def __init__(self, base: Dataset) -> None:
        self.ds = base.copy()
        self.changes: dict[int, list[tuple]] = {}
        self.entries: dict[int, dict] = {}
        self.undone: set[int] = set()

    def apply(self, entry: dict) -> None:
        """항목 하나를 적용한다. 실패하면 상태를 바꾸지 않고 DataprepError."""
        try:
            changes = self._plan(entry)
        except DataprepError as exc:
            exc.details.setdefault("seq", entry["seq"])
            raise
        for slot, _before, after in changes:
            _set(self.ds, slot, copy.deepcopy(after))
        seq = entry["seq"]
        self.changes[seq] = changes
        self.entries[seq] = entry
        if entry["op"] == "undo":
            target = entry["params"]["target"]
            target_entry = self.entries[target]
            if target_entry["op"] == "undo":
                self.undone.discard(target_entry["params"]["target"])
            self.undone.add(target)

    def _plan(self, entry: dict) -> list[tuple]:
        ds = self.ds
        op, p, seq = entry["op"], entry["params"], entry["seq"]
        if op == "set_value":
            slot = ("cell", p["column"], p["row_id"])
            current = _get(ds, slot)
            if not cells_equal(current, p["old"]):
                raise DataprepError(
                    "old_value_mismatch",
                    "기록된 원래 값이 현재 값과 다름 (덮어쓰지 않음)",
                    {"seq": seq, "row_id": p["row_id"], "column": p["column"],
                     "old": p["old"], "current": current},
                )
            return [(slot, current, p["new"])]
        if op == "replace_values":
            values = ds.column(p["column"])
            changes = []
            for rid, v in zip(ds.row_ids, values):
                for old, new in p["mapping"]:
                    if cells_equal(v, old):
                        if not cells_equal(v, new):
                            changes.append((("cell", p["column"], rid), v, new))
                        break
            return changes
        if op == "exclude_row":
            slot = ("excluded", p["row_id"])
            current = _get(ds, slot)
            if current is not None:
                raise DataprepError("already_excluded", "이미 제외된 행", {"row_id": p["row_id"]})
            return [(slot, None, entry["reason"])]
        if op == "restore_row":
            slot = ("excluded", p["row_id"])
            current = _get(ds, slot)
            if current is None:
                raise DataprepError("not_excluded", "제외되지 않은 행", {"row_id": p["row_id"]})
            return [(slot, current, None)]
        if op in ("set_role", "set_reverse", "set_label"):
            fld = {"set_role": "role", "set_reverse": "reverse", "set_label": "label"}[op]
            slot = ("meta", p["column"], fld)
            return [(slot, _get(ds, slot), p[fld])]
        if op == "set_value_labels":
            slot = ("meta", p["column"], "value_labels")
            return [(slot, _get(ds, slot), dict(p["labels"]))]
        if op == "set_scale":
            lo = ("meta", p["column"], "scale_min")
            hi = ("meta", p["column"], "scale_max")
            return [(lo, _get(ds, lo), p["scale_min"]), (hi, _get(ds, hi), p["scale_max"])]
        if op == "recode_to_new_column":
            source, new_name = p["source"], p["new_name"]
            values = ds.column(source)
            if ds.has_column(new_name):
                raise DataprepError("column_exists", f"이미 있는 열 이름: {new_name!r}", {"column": new_name})
            out = []
            for v in values:
                for old, new in p["mapping"]:
                    if cells_equal(v, old):
                        v = new
                        break
                out.append(v)
            src = ds.meta(source)
            meta = ColumnMeta(
                label=src.label,
                value_labels=p["labels"],
                role=src.role,
                scale_min=src.scale_min,
                scale_max=src.scale_max,
                reverse=src.reverse,
            )
            return [(("column", new_name), None, {"values": out, "meta": meta.to_dict()})]
        if op == "undo":
            target = p["target"]
            if target not in self.changes:
                raise DataprepError("unknown_target", "취소할 작업이 없음", {"target": target})
            if target in self.undone:
                raise DataprepError("already_undone", "이미 취소된 작업", {"target": target})
            planned = []
            for slot, before, after in reversed(self.changes[target]):
                current = _get(ds, slot)
                if not _equal(slot, current, after):
                    raise DataprepError(
                        "undo_conflict",
                        "취소할 작업 뒤에 같은 칸이 바뀌어 취소할 수 없음",
                        {"target": target, "slot": _slot_text(slot)},
                    )
                planned.append((slot, after, before))
            return planned
        raise AssertionError(op)


# ---------------------------------------------------------------------------
# 공개 API
# ---------------------------------------------------------------------------


class ChangeLog:
    """덧붙이기만 하는 변경 기록."""

    def __init__(self, base: Dataset | None = None, *, operator: str = "") -> None:
        if not isinstance(operator, str):
            raise TypeError("operator 는 문자열")
        self._entries: list[dict] = []
        self._operator = operator
        self._replayer = _Replayer(base) if base is not None else None
        self.base_hash: str | None = snapshot_hash(base) if base is not None else None

    # ---- 읽기 ----
    def __len__(self) -> int:
        return len(self._entries)

    @property
    def entries(self) -> list[dict]:
        return copy.deepcopy(self._entries)

    def to_list(self) -> list[dict]:
        return copy.deepcopy(self._entries)

    @property
    def current(self) -> Dataset:
        """base 를 준 경우 지금까지의 작업을 적용한 상태 (복사본)."""
        if self._replayer is None:
            raise DataprepError("no_base", "base 없이 만든 변경 기록", {})
        return self._replayer.ds.copy()

    @classmethod
    def from_list(
        cls, entries: Iterable[Mapping], base: Dataset | None = None, *, operator: str = ""
    ) -> ChangeLog:
        log = cls(base, operator=operator)
        for i, entry in enumerate(entries, start=1):
            log._commit(normalize_entry(entry, expected_seq=i))
        return log

    # ---- 덧붙이기 ----
    def _commit(self, entry: dict) -> dict:
        if self._replayer is not None:
            self._replayer.apply(entry)
        self._entries.append(entry)
        return copy.deepcopy(entry)

    def _append(self, op: str, params: dict, reason: str, operator: str | None) -> dict:
        entry = normalize_entry(
            {
                "seq": len(self._entries) + 1,
                "op": op,
                "operator": self._operator if operator is None else operator,
                "reason": reason,
                "params": params,
            }
        )
        return self._commit(entry)

    def set_value(self, row_id, column, old, new, *, reason: str = "", operator: str | None = None) -> dict:
        return self._append("set_value", {"row_id": row_id, "column": column, "old": old, "new": new}, reason, operator)

    def replace_values(self, column, mapping, *, reason: str = "", operator: str | None = None) -> dict:
        return self._append("replace_values", {"column": column, "mapping": mapping}, reason, operator)

    def exclude_row(self, row_id, reason: str, *, operator: str | None = None) -> dict:
        return self._append("exclude_row", {"row_id": row_id}, reason, operator)

    def restore_row(self, row_id, *, reason: str = "", operator: str | None = None) -> dict:
        return self._append("restore_row", {"row_id": row_id}, reason, operator)

    def set_role(self, column, role, *, reason: str = "", operator: str | None = None) -> dict:
        return self._append("set_role", {"column": column, "role": role}, reason, operator)

    def set_scale(self, column, scale_min, scale_max, *, reason: str = "", operator: str | None = None) -> dict:
        return self._append(
            "set_scale", {"column": column, "scale_min": scale_min, "scale_max": scale_max}, reason, operator
        )

    def set_reverse(self, column, reverse: bool, *, reason: str = "", operator: str | None = None) -> dict:
        return self._append("set_reverse", {"column": column, "reverse": reverse}, reason, operator)

    def set_value_labels(self, column, labels, *, reason: str = "", operator: str | None = None) -> dict:
        return self._append("set_value_labels", {"column": column, "labels": labels}, reason, operator)

    def set_label(self, column, label, *, reason: str = "", operator: str | None = None) -> dict:
        return self._append("set_label", {"column": column, "label": label}, reason, operator)

    def recode_to_new_column(
        self, source, new_name, mapping, labels=None, *, reason: str = "", operator: str | None = None
    ) -> dict:
        return self._append(
            "recode_to_new_column",
            {"source": source, "new_name": new_name, "mapping": mapping, "labels": labels or {}},
            reason,
            operator,
        )

    def undo(self, sequence_no: int, *, reason: str = "", operator: str | None = None) -> dict:
        return self._append("undo", {"target": sequence_no}, reason, operator)


@dataclass(frozen=True)
class Snapshot:
    """원자료에 변경 기록을 적용한 상태. dataset 은 읽기 전용 API 만 가진다."""

    dataset: Dataset
    snapshot_hash: str
    base_hash: str
    n_ops: int


def apply(raw_dataset: Dataset, changelog: ChangeLog | Iterable[Mapping]) -> Snapshot:
    """원자료 복사본에 변경 기록을 처음부터 재생한다 (원자료는 바꾸지 않음)."""
    base_hash = snapshot_hash(raw_dataset)
    if isinstance(changelog, ChangeLog):
        if changelog.base_hash is not None and changelog.base_hash != base_hash:
            raise DataprepError(
                "base_mismatch", "변경 기록의 원자료와 다른 자료에 적용하려 함",
                {"log_base_hash": changelog.base_hash, "raw_hash": base_hash},
            )
        entries = changelog.to_list()
    else:
        entries = list(changelog)
    replayer = _Replayer(raw_dataset)
    for i, entry in enumerate(entries, start=1):
        replayer.apply(normalize_entry(entry, expected_seq=i))
    ds = replayer.ds
    return Snapshot(ds, snapshot_hash(ds), base_hash, len(entries))
