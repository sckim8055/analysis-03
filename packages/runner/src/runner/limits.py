"""분석 요청의 범주 수 한도 검사 (T-43). 한도 값은 ``statcore.limits`` 하나에서만 정한다.

``check_categories(r, data)`` 는 정규화한 요청과 자료(runner.resolve.Data; 집단 선택 뒤)를 받아, 범주로 쓰는
변수의 서로 다른 값(결측 제외) 수가 한도를 넘으면 ``RunnerError`` 를 던진다. 엔진(statcore)도 같은 한도를
스스로 검사하지만, runner 는 엔진을 부르기 전에 (그리고 서버는 작업을 큐에 넣기 전에) 먼저 거부한다.

- frequencies: 변수마다 ≤ MAX_FREQUENCY_CATEGORIES
- crosstabs: 행·열 변수마다 ≤ MAX_CROSSTAB_CATEGORIES, 표마다 행 범주 × 열 범주 ≤ MAX_CROSSTAB_CELLS
- oneway: 집단 변수(factor) ≤ MAX_ANOVA_GROUPS
- examine: BY 변수 ≤ MAX_GROUP_CATEGORIES
- ttest_independent: 집단 코드 두 개만 쓴다 (두 코드 밖 사례는 뺌) — 범주 수 검사가 필요 없다.

``check_request(sample, scores, analysis)`` 는 서버의 요청 정규화에서 쓰는 같은 검사 (execute 와 같은 순서로
요청 정규화, 점수 정의, 집단 선택을 한 뒤 check_categories).
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np

from repro.syntax import normalize_request
from runner.resolve import Data, RunnerError, normalize_scores
from statcore import limits


def _check(data: Data, name: str, maximum: int, what: str, code: str = limits.TOO_MANY_CATEGORIES,
           *, integer_codes: bool = False) -> int:
    """서로 다른 값의 수. integer_codes=True 이면 정수가 아닌 값이 있을 때 검사하지 않는다 (엔진이 정수가 아닌
    코드 오류를 배열을 만들기 전에 먼저 알린다; 반환 0)."""
    v = data.var(name)
    v = np.unique(v[~np.isnan(v)])
    if integer_codes and not bool(np.all(v == np.floor(v))):
        return 0
    k = int(v.shape[0])
    if k > maximum:
        raise RunnerError(code, limits.categories_detail(name, k, maximum, what))
    return k


def check_categories(r: Mapping, data: Data) -> None:
    kind = r["type"]
    if kind == "frequencies":
        for name in r["variables"]:
            _check(data, name, limits.MAX_FREQUENCY_CATEGORIES, "빈도분석")
    elif kind == "crosstabs":
        counts = {name: _check(data, name, limits.MAX_CROSSTAB_CATEGORIES, "교차분석", integer_codes=True)
                  for name in dict.fromkeys([*r["rows"], *r["columns"]])}
        for row in r["rows"]:
            for col in r["columns"]:
                if row != col and counts[row] * counts[col] > limits.MAX_CROSSTAB_CELLS:
                    raise RunnerError(limits.TOO_MANY_CELLS, limits.cells_detail(
                        row, counts[row], col, counts[col], limits.MAX_CROSSTAB_CELLS))
    elif kind == "oneway":
        _check(data, r["factor"], limits.MAX_ANOVA_GROUPS, "일원분산분석", limits.TOO_MANY_GROUPS,
               integer_codes=True)
    elif kind == "examine" and r.get("by") is not None:
        _check(data, r["by"], limits.MAX_GROUP_CATEGORIES, "탐색(BY 집단)", limits.TOO_MANY_GROUPS)


def check_request(sample, scores, analysis: Mapping) -> None:
    """서버가 작업을 넣기 전에 부르는 검사. 한도를 넘으면 RunnerError (다른 입력 문제는 execute 가 결과로 알린다)."""
    r = normalize_request(analysis["request"])
    if r["type"] not in ("frequencies", "crosstabs", "oneway", "examine"):
        return
    data = Data(sample, normalize_scores(scores, sample))
    group = analysis.get("group")
    names = [n for n in _names(r) if n is not None]
    data.check_known(names + ([group["variable"]] if group else []))
    if group is not None:
        data.select_group(group["variable"], float(group["value"]))
    check_categories(r, data)


def _names(r: Mapping) -> list:
    kind = r["type"]
    if kind == "frequencies":
        return list(r["variables"])
    if kind == "crosstabs":
        return [*r["rows"], *r["columns"]]
    if kind == "oneway":
        return [r["factor"]]
    return [r.get("by")]
