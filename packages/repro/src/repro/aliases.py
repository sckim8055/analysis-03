"""별칭(alias) 지도: 원래 이름 → 신택스에서 쓰는 생성 이름.

신택스는 원래 변수 이름을 쓰지 않고 별칭만 쓴다.
- 원자료 열: ``v0001``, ``v0002``, … (분석 표본의 열 순서)
- 역문항을 뒤집은 값: ``r0001``, … (뒤집는 문항의 열 순서)
- 척도 점수: ``s0001``, … (점수 정의 순서)

테스트에서는 골든 신택스의 변수 이름과 같아지도록 별칭을 직접 지정할 수 있다
(``AliasMap(columns=…, reversed=…, scores=…)``). 어떤 경우든 별칭은 SPSS 이름 규칙
(영문자로 시작, 영문·숫자·_ 만, 8자 이하, 예약어 아님)을 지켜야 하고 서로 겹치면 안 된다.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping

from repro.errors import ReproError

ALIAS_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,7}")
RESERVED = frozenset({"ALL", "AND", "BY", "EQ", "GE", "GT", "LE", "LT", "NE", "NOT", "OR", "TO", "WITH"})


def check_alias(alias: object) -> str:
    """SPSS 변수 이름으로 쓸 수 있는 생성 이름이면 그대로, 아니면 ReproError."""
    if not isinstance(alias, str) or not ALIAS_RE.fullmatch(alias) or alias.upper() in RESERVED:
        raise ReproError("invalid_alias", f"별칭으로 쓸 수 없는 이름: {alias!r}", {"alias": repr(alias)})
    return alias


class AliasMap:
    """원래 이름 ↔ 별칭. 조회에 실패하면 ReproError(unknown_variable)."""

    def __init__(
        self,
        columns: Mapping[str, str],
        reversed: Mapping[str, str] | None = None,  # noqa: A002 - 문항 이름 → 뒤집은 값의 별칭
        scores: Mapping[str, str] | None = None,
    ) -> None:
        self._columns = dict(columns)
        self._reversed = dict(reversed or {})
        self._scores = dict(scores or {})
        seen: dict[str, str] = {}
        for kind, mapping in (("column", self._columns), ("reversed", self._reversed), ("score", self._scores)):
            for name, alias in mapping.items():
                if not isinstance(name, str):
                    raise ReproError("invalid_name", f"이름이 문자열이 아님: {name!r}")
                check_alias(alias)
                key = alias.upper()
                if key in seen:
                    raise ReproError("duplicate_alias", f"별칭이 겹침: {alias}", {"alias": alias})
                seen[key] = kind
        unknown = sorted(set(self._reversed) - set(self._columns))
        if unknown:
            raise ReproError("unknown_variable", "뒤집을 문항이 열에 없음", {"names": unknown})
        clash = sorted(set(self._scores) & set(self._columns))
        if clash:
            raise ReproError("score_name_clash", "점수 이름이 열 이름과 같음", {"names": clash})
        self._taken = frozenset(seen)

    @classmethod
    def generate(cls, columns: Iterable[str], reversed: Iterable[str] = (), scores: Iterable[str] = ()) -> AliasMap:  # noqa: A002
        """정해진 규칙(v/r/s + 4자리 번호)으로 별칭을 만든다."""
        cols = list(columns)
        rev = [c for c in cols if c in set(reversed)]
        return cls(
            {name: f"v{i:04d}" for i, name in enumerate(cols, start=1)},
            {name: f"r{i:04d}" for i, name in enumerate(rev, start=1)},
            {name: f"s{i:04d}" for i, name in enumerate(scores, start=1)},
        )

    # ---- 조회 ----
    def var(self, name: str) -> str:
        """점수 이름이면 점수 별칭, 아니면 원자료 열 별칭."""
        if isinstance(name, str):
            if name in self._scores:
                return self._scores[name]
            if name in self._columns:
                return self._columns[name]
        raise ReproError("unknown_variable", f"없는 변수: {name!r}", {"name": repr(name)})

    def column(self, name: str) -> str:
        """원자료 열의 별칭 (점수는 안 됨)."""
        if isinstance(name, str) and name in self._columns:
            return self._columns[name]
        raise ReproError("unknown_variable", f"없는 열: {name!r}", {"name": repr(name)})

    def reversed_item(self, name: str) -> str:
        if isinstance(name, str) and name in self._reversed:
            return self._reversed[name]
        raise ReproError("unknown_variable", f"뒤집은 값이 없는 문항: {name!r}", {"name": repr(name)})

    def item(self, name: str, reverse: Iterable[str]) -> str:
        """문항 별칭: reverse 에 있으면 뒤집은 값, 아니면 원값."""
        return self.reversed_item(name) if name in set(reverse) else self.column(name)

    def is_taken(self, alias: str) -> bool:
        return alias.upper() in self._taken

    @property
    def columns(self) -> dict[str, str]:
        return dict(self._columns)

    @property
    def reversed(self) -> dict[str, str]:
        return dict(self._reversed)

    @property
    def scores(self) -> dict[str, str]:
        return dict(self._scores)
