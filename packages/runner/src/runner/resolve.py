"""이름 → 숫자 열 (원자료 열, 역문항을 뒤집은 값, 척도 점수) 과 집단 선택.

규칙은 repro 가 내보내는 신택스와 같다.
- 역문항: ``COMPUTE r = (min+max) - v`` — 코드북의 문항 척도(scale_min, scale_max)를 쓴다.
- 척도 점수: ``COMPUTE s = MEAN(a, b, …)`` — 결측이 아닌 문항의 평균, 모든 문항이 결측일 때만 결측.
  (statcore.scores.scale_score 는 결측을 오류로 보므로 쓰지 않고 여기서 계산한다. 결측이 없으면
  scale_score 와 같은 식 Σ/k 라서 비트 단위로 같다.)
- 집단: ``SELECT IF (g = v)`` — g == v 인 행만 남긴다 (g 가 결측인 행은 빠진다).

결측은 NaN 으로 나타낸다. dataprep.AnalysisSample 은 item·demographic 열에 결측이 없음을 보장하고,
role 이 other 인 열은 결측이 있으면 ``column()`` 이 column_not_numeric 오류를 내므로 실제 표본에서는
NaN 이 들어오지 않는다. 그래도 ``column()`` 이 NaN 을 돌려주는 표본(같은 인터페이스)이 오면
분석마다 그 SPSS 명령의 결측 규칙을 따른다 (runner.execute 참고).

사용자가 일으킨 문제는 예외 대신 ``RunnerError(code, detail)`` 로 알리고, execute 가 statcore 의
오류 결과(status "error")로 바꾼다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np

from dataprep import DataprepError


class RunnerError(Exception):
    """오류 결과로 바꿀 사용자 문제 (code, JSON 으로 직렬화할 수 있는 detail)."""

    def __init__(self, code: str, detail: dict | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.detail = dict(detail or {})


def spss_mean(columns: Sequence[np.ndarray]) -> np.ndarray:
    """SPSS ``MEAN(a, b, …)``: 행마다 결측(NaN)이 아닌 값의 산술평균. 모두 결측이면 NaN."""
    if len(columns) == 0:
        raise ValueError("문항이 없음")
    stacked = np.column_stack([np.asarray(c, dtype=np.float64) for c in columns])
    present = ~np.isnan(stacked)
    count = present.sum(axis=1)
    total = np.where(present, stacked, 0.0).sum(axis=1)
    out = np.full(stacked.shape[0], np.nan)
    ok = count > 0
    out[ok] = total[ok] / count[ok]
    return out


def normalize_scores(scores: object, sample) -> list[dict]:
    """점수 정의 [{name, items, reverse}] 를 검사한다 (repro 패키지와 같은 규칙).

    - 이름은 비어 있지 않은 문자열, 서로 다르고 표본의 열 이름과 같으면 안 됨 (score_name_clash)
    - 문항은 표본의 열이고 role 이 item 이며 척도가 정해져 있어야 함 (not_item)
    - reverse 는 items 의 부분집합
    """
    if scores is None:
        return []
    if isinstance(scores, (str, bytes, Mapping)) or not isinstance(scores, Sequence):
        raise RunnerError("invalid_score", {"problem": "점수 정의는 목록이어야 함"})
    columns = set(sample.names)
    out: list[dict] = []
    for s in scores:
        if not isinstance(s, Mapping) or set(s) - {"name", "items", "reverse"} or not {"name", "items"} <= set(s):
            raise RunnerError("invalid_score", {"problem": "점수 정의는 {name, items, reverse} 여야 함"})
        name = s["name"]
        if not isinstance(name, str) or name == "":
            raise RunnerError("invalid_score", {"problem": "점수 이름이 비었음"})
        items = s["items"]
        reverse = s.get("reverse", [])
        if isinstance(items, (str, bytes)) or not isinstance(items, Sequence) or not items \
                or any(not isinstance(i, str) for i in items):
            raise RunnerError("invalid_score", {"score": name, "problem": "문항 목록이 잘못됨"})
        if isinstance(reverse, (str, bytes)) or not isinstance(reverse, Sequence) \
                or any(r not in items for r in reverse):
            raise RunnerError("invalid_score", {"score": name, "problem": "reverse 에 문항 목록에 없는 이름이 있음"})
        if len(set(items)) != len(items):
            raise RunnerError("invalid_score", {"score": name, "problem": "문항이 겹침"})
        if name in columns:
            raise RunnerError("score_name_clash", {"name": name})
        for item in items:
            if item not in columns:
                raise RunnerError("unknown_variable", {"name": item, "score": name})
            meta = sample.meta(item)
            if meta.role != "item" or meta.scale_min is None or meta.scale_max is None:
                raise RunnerError("not_item", {"name": item, "score": name,
                                               "problem": "점수 문항은 척도가 정해진 role=item 열이어야 함"})
        out.append({"name": name, "items": list(items), "reverse": [i for i in items if i in set(reverse)]})
    names = [s["name"] for s in out]
    if len(set(names)) != len(names):
        raise RunnerError("invalid_score", {"problem": "점수 이름이 겹침"})
    return out


class Data:
    """표본 + 점수 정의에서 이름을 숫자 배열(결측 = NaN)로 바꾼다. 행 선택(mask)을 적용한 복사본을 준다."""

    def __init__(self, sample, score_defs: Sequence[Mapping]) -> None:
        self._sample = sample
        self._scores = {s["name"]: s for s in score_defs}
        self._columns = set(sample.names)
        self._cache: dict[tuple, np.ndarray] = {}
        self.mask = np.ones(sample.n, dtype=bool)

    # ---- 원래 길이(표본 전체)의 배열 ----
    def _column_full(self, name: str) -> np.ndarray:
        key = ("column", name)
        if key not in self._cache:
            if name not in self._columns:
                raise RunnerError("unknown_variable", {"name": name})
            try:
                values = self._sample.column(name)
            except DataprepError as exc:
                if exc.code == "column_not_numeric":
                    cells = exc.details.get("cells", [])
                    raise RunnerError("column_not_numeric", {"column": name, "cells": cells[:20],
                                                             "count": len(cells)}) from None
                raise RunnerError(exc.code, {"name": name, **exc.details}) from None
            arr = np.array(values, dtype=np.float64, copy=True)
            if np.isinf(arr).any():
                raise RunnerError("non_finite", {"column": name})
            self._cache[key] = arr
        return self._cache[key]

    def scale(self, name: str) -> tuple[float, float]:
        """역문항 뒤집기에 쓰는 코드북 척도. role=item 이고 척도가 있어야 한다."""
        if name not in self._columns:
            raise RunnerError("unknown_variable", {"name": name})
        meta = self._sample.meta(name)
        if meta.role != "item" or meta.scale_min is None or meta.scale_max is None:
            raise RunnerError("not_item", {"name": name, "problem": "역문항에는 척도가 정해진 role=item 열만 쓸 수 있음"})
        return float(meta.scale_min), float(meta.scale_max)

    def _reversed_full(self, name: str) -> np.ndarray:
        key = ("reversed", name)
        if key not in self._cache:
            lo, hi = self.scale(name)
            self._cache[key] = (lo + hi) - self._column_full(name)
        return self._cache[key]

    def _score_full(self, name: str) -> np.ndarray:
        key = ("score", name)
        if key not in self._cache:
            s = self._scores[name]
            rev = set(s["reverse"])
            cols = [self._reversed_full(i) if i in rev else self._column_full(i) for i in s["items"]]
            self._cache[key] = spss_mean(cols)
        return self._cache[key]

    def _var_full(self, name: str) -> np.ndarray:
        if name in self._scores:
            return self._score_full(name)
        return self._column_full(name)

    def _partial_full(self, name: str) -> np.ndarray:
        """점수의 행마다: 결측 문항이 있지만 모두 결측은 아닌가 (SPSS MEAN 이 일부 문항으로 평균한 행)."""
        key = ("partial", name)
        if key not in self._cache:
            s = self._scores[name]
            rev = set(s["reverse"])
            cols = [self._reversed_full(i) if i in rev else self._column_full(i) for i in s["items"]]
            missing = np.column_stack([np.isnan(c) for c in cols]).sum(axis=1)
            self._cache[key] = (missing > 0) & (missing < len(cols))
        return self._cache[key]

    # ---- 공개: 선택된 행의 복사본 ----
    def partial_missing(self, name: str) -> int:
        """점수 name 을 일부 문항만으로 평균한 행 수 (선택된 행). 검증 표시용 (runner.execute)."""
        return int(self._partial_full(name)[self.mask].sum())

    def is_score(self, name: str) -> bool:
        return name in self._scores

    def check_known(self, names: Sequence[str]) -> None:
        unknown = [n for n in names if n not in self._columns and n not in self._scores]
        if unknown:
            raise RunnerError("unknown_variable", {"names": unknown})

    def var(self, name: str) -> np.ndarray:
        """점수 이름이면 점수, 아니면 원자료 열 (선택된 행)."""
        return self._var_full(name)[self.mask].copy()

    def item(self, name: str, reverse: Sequence[str]) -> np.ndarray:
        """문항 분석의 문항: role=item 열. reverse 에 있으면 뒤집은 값 (선택된 행)."""
        if name in self._scores:
            raise RunnerError("not_item", {"name": name, "problem": "문항 분석에는 점수가 아닌 role=item 열만 쓸 수 있음"})
        if name not in self._columns:
            raise RunnerError("unknown_variable", {"name": name})
        if self._sample.meta(name).role != "item":
            raise RunnerError("not_item", {"name": name, "problem": "문항 분석에는 role=item 열만 쓸 수 있음"})
        full = self._reversed_full(name) if name in set(reverse) else self._column_full(name)
        return full[self.mask].copy()

    def select_group(self, variable: str, value: float) -> int:
        """SELECT IF (variable = value). 남은 행 수를 돌려준다 (0 이면 empty_group)."""
        if variable in self._scores:
            raise RunnerError("invalid_group", {"variable": variable, "problem": "집단 변수는 표본의 열이어야 함 (점수 불가)"})
        g = self._column_full(variable)
        mask = g == value  # NaN 은 False (SELECT IF 와 같음)
        count = int(mask.sum())
        if count == 0:
            observed = sorted({float(v) for v in g[~np.isnan(g)]})
            raise RunnerError("empty_group", {"variable": variable, "value": value, "observed": observed[:50]})
        self.mask = mask
        return count

    @property
    def n(self) -> int:
        return int(self.mask.sum())
