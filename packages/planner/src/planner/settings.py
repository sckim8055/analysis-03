"""계획 설정 (기본값과 검사).

키 (괄호 안은 기본값)
- ``unit`` ("variable"): 분석 단위. "variable" 은 변수 수준 가설(부모 항목)만, "sub_factor" 는 하위가설
  (H1-1 …; 자식이 없는 항목은 그 항목 자체)을 분석한다.
- ``sub_factor_entry`` ("simultaneous"): 하위요인 투입 방식. "simultaneous" 는 X 의 하위요인 하나를 분석할 때
  같은 X 의 나머지 하위요인을 공변량으로 넣고 (회귀 모형은 모든 X 의 하위요인을 한 식에 넣음: 표 4-19 방식),
  "single" 은 하위요인 하나씩 (그런 공변량 없음).
- ``mediation_criterion`` ("bootstrap"): 매개 가설의 판정 기준 (bootstrap / sobel / baron_kenny).
  가설 문서의 ``criteria[id].method`` 가 가설마다 이 값을 바꾼다.
- ``boot`` (5000): PROCESS 부트스트랩 표본 수 (0 = 끔, 그 밖에는 1000 이상 — 엔진의 최소값).
- ``conf`` (95): 신뢰수준 (%).
- ``moments`` (True): 연속형 조절변수의 조건값을 평균 ± 1 SD 로 (False 이면 PROCESS 기본 백분위수).
- ``center`` (2): PROCESS 평균중심화 (0 없음, 1 모든 곱항 변수, 2 연속형만). 조절변수가 있는 모형에만 쓴다.
- ``comparison_group`` (None): 비교 집단 변수. 주면 ``comparison_codes`` (집단 코드 목록) 도 있어야 한다.
- ``efa_scope`` ("pooled"): 요인분석 범위 ("pooled" = 변수 종류별 문항 전체, "variable" = 변수별).
- ``efa_extraction`` ("eigen"): 요인 수 ("eigen" = 고유값 기준 ``efa_mineigen``, "designed" = 설계한 하위요인 수).
- ``efa_mineigen`` (1.0), ``group_efa`` (False): 비교 집단별 요인분석·Harman 도 계획할지.
- ``multicategorical`` ({}): 다범주 조절변수 → PROCESS mcw 코드 (1 지시, 2 순차, 3 Helmert, 4 효과).
- ``comparison_sizes`` (None): 비교 집단 코드 → 표본의 그 집단 사례 수 (서버가 표본에서 채운다; 키는
  ``comparison_codes`` 의 코드를 문자열로 쓴 것, 예: ``{"1": 250, "2": 258}``). 주면 집단 n 검사를 한다
  (planner.build 의 비교 집단 문서). None 이면 검사하지 않고 ``comparison_sizes_missing`` (warning) 을 남긴다.
- ``project_seed`` (None): 부트스트랩 시드를 파생할 프로젝트 시드. None 이면 시드 없이 계획한다
  (서버는 언제나 프로젝트 시드를 준다).
"""

from __future__ import annotations

import math
from collections.abc import Mapping

UNITS = ("variable", "sub_factor")
ENTRIES = ("simultaneous", "single")
CRITERIA = ("bootstrap", "sobel", "baron_kenny")
EFA_SCOPES = ("pooled", "variable")
EFA_EXTRACTIONS = ("eigen", "designed")
MIN_BOOT = 1000  # statcore.process 의 최소 부트스트랩 표본 수 (boot_too_small)

DEFAULTS: dict = {
    "unit": "variable",
    "sub_factor_entry": "simultaneous",
    "mediation_criterion": "bootstrap",
    "boot": 5000,
    "conf": 95,
    "moments": True,
    "center": 2,
    "comparison_group": None,
    "comparison_codes": None,
    "efa_scope": "pooled",
    "efa_extraction": "eigen",
    "efa_mineigen": 1.0,
    "group_efa": False,
    "multicategorical": {},
    "comparison_sizes": None,
    "project_seed": None,
}


def code_key(code) -> str:
    """집단 코드 → comparison_sizes 의 키 (정수 값은 정수 표기: 1.0 → "1")."""
    v = float(code)
    return str(int(v)) if v.is_integer() else repr(v)


class PlanSettingsError(ValueError):
    """잘못된 계획 설정 (프로그램·입력 오류: 계획을 만들지 않는다)."""


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_number(v) -> bool:
    return (isinstance(v, (int, float)) and not isinstance(v, bool)) and math.isfinite(v)


def normalize_settings(settings: Mapping | None) -> dict:
    """기본값을 채우고 검사한 새 dict (모르는 키·잘못된 값이면 PlanSettingsError)."""
    settings = dict(settings or {})
    unknown = sorted(set(settings) - set(DEFAULTS))
    if unknown:
        raise PlanSettingsError(f"모르는 설정: {unknown}")
    s = {k: settings.get(k, v) for k, v in DEFAULTS.items()}
    for key, allowed in (("unit", UNITS), ("sub_factor_entry", ENTRIES), ("mediation_criterion", CRITERIA),
                         ("efa_scope", EFA_SCOPES), ("efa_extraction", EFA_EXTRACTIONS)):
        if s[key] not in allowed:
            raise PlanSettingsError(f"{key}: {allowed} 중 하나 ({s[key]!r})")
    if not _is_int(s["boot"]) or s["boot"] < 0 or 0 < s["boot"] < MIN_BOOT:
        raise PlanSettingsError(f"boot: 0 또는 {MIN_BOOT} 이상의 정수 ({s['boot']!r})")
    if not _is_number(s["conf"]) or not 0 < s["conf"] < 100:
        raise PlanSettingsError(f"conf: 0 과 100 사이 ({s['conf']!r})")
    if not isinstance(s["moments"], bool) or not isinstance(s["group_efa"], bool):
        raise PlanSettingsError("moments, group_efa 는 bool")
    if not _is_int(s["center"]) or s["center"] not in (0, 1, 2):
        raise PlanSettingsError(f"center: 0, 1, 2 중 하나 ({s['center']!r})")
    if not _is_number(s["efa_mineigen"]) or s["efa_mineigen"] < 0:
        raise PlanSettingsError(f"efa_mineigen: 0 이상의 수 ({s['efa_mineigen']!r})")
    mcw = s["multicategorical"]
    if not isinstance(mcw, Mapping) or any(not isinstance(k, str) or not _is_int(v) or not 1 <= v <= 4
                                           for k, v in mcw.items()):
        raise PlanSettingsError("multicategorical: {변수: 1~4 의 mcw 코드}")
    s["multicategorical"] = dict(sorted(mcw.items()))
    g = s["comparison_group"]
    if g is not None and (not isinstance(g, str) or not g):
        raise PlanSettingsError("comparison_group: 변수 이름 또는 None")
    codes = s["comparison_codes"]
    if codes is not None:
        if isinstance(codes, (str, bytes)) or not isinstance(codes, (list, tuple)) or not codes \
                or not all(_is_number(c) for c in codes):
            raise PlanSettingsError("comparison_codes: 숫자 코드 목록")
        normalized = sorted({float(c) for c in codes})
        s["comparison_codes"] = [int(c) if c.is_integer() else c for c in normalized]
    if g is None and codes is not None:
        raise PlanSettingsError("comparison_codes 는 comparison_group 과 함께 씀")
    sizes = s["comparison_sizes"]
    if sizes is not None:
        if not isinstance(sizes, Mapping) or any(not isinstance(k, str) or not _is_int(v) or v < 0
                                                 for k, v in sizes.items()):
            raise PlanSettingsError("comparison_sizes: {코드 문자열: 0 이상의 정수}")
        if codes is None or sorted(sizes) != sorted(code_key(c) for c in s["comparison_codes"]):
            raise PlanSettingsError("comparison_sizes: comparison_codes 의 코드마다 하나씩")
        s["comparison_sizes"] = dict(sorted(sizes.items()))
    seed = s["project_seed"]
    if seed is not None and (not _is_int(seed) or seed < 0):
        raise PlanSettingsError("project_seed: 0 이상의 정수 또는 None")
    return s
