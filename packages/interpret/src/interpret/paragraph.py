"""문단 모형: 본문, 기울임 범위, 근거.

- ``Paragraph.text`` 는 서식 없는 문자열이다. ``italic`` 은 통계 기호(t, F, p, r, B, β, R², M, SD,
  N, n, χ², α, df, z, V)의 문자 범위 ``(시작, 끝)`` (끝 제외) 로, Word 내보내기에서 기울임에 쓴다.
- ``evidence`` 는 문단이 쓴 결과 셀 주소와, 그 셀의 수가 본문에 나온 범위(span) 와 표시 방식(fmt) 이다.
  UI 는 이것으로 본문 ↔ 표 칸을 잇는다. 결과를 여러 개 받는 생성기는 source 로 결과를 구별한다.
- ``statements`` 는 유의성을 말하는 문장 범위와 그 판정(Verdict) 이다. 문장과 판정은 같은 호출에서
  만든다.

근거 주소
- 결과 셀: ``<표 id>/<행 원소를 '.' 으로 이은 것>/<열>`` (reporting.table.address 와 같은 형식)
- 결과 options: ``options/<키>`` (예: 신뢰수준 ``options/conf``)
- 사용자 설정: ``settings/<이름>`` (예: 왜도 기준 ``settings/skew_limit``)
- 행 수: ``<표 id>/*/<열>`` (fmt ``count``: 그 열을 가진 행의 수, 예: 추출된 요인 수)
- 고정 상수: ``const/<값>`` (fmt ``const``: 문장 틀의 '0을 포함' 의 0 처럼 규칙에 정해진 수)

fmt (본문 문자열을 셀 값에서 어떻게 만들었는지)
- ``stat:<d>``: numfmt.fmt_stat(v, d) / ``bstat:<d>``: 정수부 0 생략 (크기가 1 을 넘지 않는 통계)
- ``int``: numfmt.fmt_int / ``df:<d>``: numfmt.fmt_df / ``pct:<d>``: numfmt.fmt_percent
- ``ptext:<A|B|C>``: numfmt.fmt_p(v, 방식, "text") (``p = .024``, ``p < .001``)
- ``pext:<d>``: 유의수준과 구별되도록 늘린 자리 ``p = `` + fmt_stat(v, d, drop_leading_zero=True)
- ``pcap:<d>``: 소수 d 자리로도 유의수준과 구별되지 않아 부등호로 쓴 것 (``p < .050``; d 는 유의수준 표시 자리)
- ``ci:<d>``: 0 과 구별되도록 늘린 자리의 신뢰구간 한계 (fmt_stat(v, d))
- ``label``: 행 키의 원소 그대로 (예: 단계 번호, 값 이름표가 없는 집단 코드)
- ``count``, ``const``: 위 참고
"""

from __future__ import annotations

import string
from dataclasses import dataclass, field, replace
from typing import Any

from interpret.josa import PAIRS, josa

# 기울임 대상 통계 기호
SYMBOLS = {
    "_t": "t",
    "_F": "F",
    "_p": "p",
    "_r": "r",
    "_B": "B",
    "_beta": "β",
    "_R2": "R²",
    "_M": "M",
    "_SD": "SD",
    "_N": "N",
    "_n": "n",
    "_chi2": "χ²",
    "_alpha": "α",
    "_df": "df",
    "_z": "z",
    "_V": "V",
}
SYMBOL_TEXTS = frozenset(SYMBOLS.values())


@dataclass(frozen=True)
class EvidenceRef:
    """근거 하나. span 이 None 이면 판정·선택에만 쓰고 본문에는 수가 나오지 않은 셀.

    source: 결과를 여러 개 받는 생성기에서 어느 결과의 셀인지 (예: 신뢰도의 척도 이름,
    ``"harman"``, ``"sobel"``). 주 결과 하나뿐이면 None.
    """

    address: str
    span: tuple[int, int] | None = None
    fmt: str | None = None
    value: Any = None
    source: str | None = None


@dataclass(frozen=True)
class Statement:
    """유의성(또는 가설 판정)을 말하는 문장 범위와 그 판정.

    role: ``"effect"`` (통계적 유의성을 말하는 문장) 또는 ``"hypothesis"`` (가설 판정 문장).
    """

    verdict: Any
    span: tuple[int, int]
    role: str = "effect"


@dataclass(frozen=True)
class Paragraph:
    text: str
    italic: tuple[tuple[int, int], ...] = ()
    evidence: tuple[EvidenceRef, ...] = ()
    statements: tuple[Statement, ...] = ()

    def addresses(self) -> tuple[str, ...]:
        """근거 셀 주소 (처음 나온 순서, 중복 없음)."""
        return tuple(dict.fromkeys(e.address for e in self.evidence))


def _shift(span, k):
    return None if span is None else (span[0] + k, span[1] + k)


@dataclass(frozen=True)
class Piece:
    """문단 조각. 이어 붙이면 범위가 옮겨진다."""

    text: str = ""
    italic: tuple[tuple[int, int], ...] = ()
    evidence: tuple[EvidenceRef, ...] = ()
    statements: tuple[Statement, ...] = field(default=())

    def __add__(self, other: "Piece | str") -> "Piece":
        if isinstance(other, str):
            other = Piece(other)
        k = len(self.text)
        return Piece(
            self.text + other.text,
            self.italic + tuple(_shift(s, k) for s in other.italic),
            self.evidence + tuple(replace(e, span=_shift(e.span, k)) for e in other.evidence),
            self.statements + tuple(replace(s, span=_shift(s.span, k)) for s in other.statements),
        )

    def __radd__(self, other: str) -> "Piece":
        return Piece(other) + self

    def stating(self, verdict, role: str = "effect") -> "Piece":
        """이 조각 전체를 verdict 의 유의성(판정)을 말하는 문장으로 표시한다."""
        return replace(self, statements=self.statements + (Statement(verdict, (0, len(self.text)), role),))

    def using(self, *refs) -> "Piece":
        """본문에 수가 나오지 않는 근거를 더한다 (EvidenceRef 또는 address·value 가 있는 셀)."""
        out = []
        for r in refs:
            if r is None:
                continue
            if isinstance(r, EvidenceRef):
                out.append(replace(r, span=None))
            else:
                out.append(EvidenceRef(r.address, None, None, r.value))
        return replace(self, evidence=self.evidence + tuple(out))

    def sourced(self, source: str) -> "Piece":
        """출처가 정해지지 않은 근거에 출처(결과 이름)를 붙인다."""
        return replace(self, evidence=tuple(e if e.source is not None else replace(e, source=source)
                                            for e in self.evidence))

    def paragraph(self) -> Paragraph:
        return Paragraph(self.text, self.italic, self.evidence, self.statements)


def text(s: str) -> Piece:
    return Piece(s)


def sym(s: str) -> Piece:
    """기울임 통계 기호 조각."""
    if s not in SYMBOL_TEXTS:
        raise ValueError(f"통계 기호가 아님: {s!r}")
    return Piece(s, ((0, len(s)),))


def number(s: str, address: str, fmt: str, value: Any) -> Piece:
    """결과 셀(또는 options, 설정)의 수를 표시한 조각."""
    return Piece(s, (), (EvidenceRef(address, (0, len(s)), fmt, value),))


def join(pieces, sep: str = ", ") -> Piece:
    out = Piece()
    for i, p in enumerate(pieces):
        if i:
            out = out + sep
        out = out + (p if isinstance(p, Piece) else Piece(p))
    return out


_FORMATTER = string.Formatter()


def fill(template: str, **fields: Any) -> Piece:
    """문장 틀을 채운다.

    - ``{이름}``: fields[이름] (Piece 또는 str)
    - ``{이름:은}``: 그 뒤에 조사를 붙인다 (조사 이름은 interpret.josa.PAIRS 의 키)
    - ``{_t}`` 처럼 밑줄로 시작하는 이름: 기울임 통계 기호 (SYMBOLS)
    문장 틀에는 수를 직접 쓰지 않는다 (수는 모두 근거가 있는 조각으로 넣는다).
    """
    out = Piece()
    for literal, name, spec, conversion in _FORMATTER.parse(template):
        if any(ch.isdigit() for ch in literal):
            raise ValueError(f"문장 틀에 수를 직접 쓸 수 없음: {template!r}")
        out = out + literal
        if name is None:
            continue
        if conversion:
            raise ValueError(f"변환 지정은 쓰지 않음: {template!r}")
        if name.startswith("_"):
            if name not in SYMBOLS:
                raise ValueError(f"알 수 없는 기호: {name!r}")
            piece = sym(SYMBOLS[name])
        else:
            if name not in fields:
                raise KeyError(f"문장 틀의 칸이 채워지지 않음: {name!r} ({template!r})")
            value = fields[name]
            piece = value if isinstance(value, Piece) else Piece(str(value))
        out = out + piece
        if spec:
            if spec not in PAIRS:
                raise ValueError(f"알 수 없는 조사: {spec!r} ({template!r})")
            out = out + josa(piece.text, spec)
    return out
