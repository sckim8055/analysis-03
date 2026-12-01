"""검증 등록부: SPSS 22 / PROCESS 4.3.1 출력과 셀 단위로 대조된 (분석, 옵션 조합) 목록.

결과의 ``verification`` 은 실제 호출이 아래 등록부의 한 갈래와 **정확히** 같을 때만
``{"level": "verified", "status": "verified", "basis": …, "golden": […]}`` 이고,
그 밖에는 ``{"level": "unverified", "status": "unverified", "reason": <어느 옵션·모양이 밖인지>}`` 다.

등록부를 만든 규칙 (그럴듯함으로 등록하지 않는다)
- 근거는 tests/ 의 골든 테스트가 실제로 대조하는 실행뿐이다 (golden/synthetic/s1/golden_s1.sps,
  s2/golden_s2.sps 의 명령 + expected_spss.json / expected_process.json, 그리고 재현 패키지를 SPSS 22 +
  PROCESS 4.3.1 로 실행한 검증 묶음 3·4 = golden/synthetic/s3, s4 — 근거 이름은 ``S4 D017`` 처럼 세트와
  분석 id; tests/test_golden_bundles.py).
- 갈래(feature)는 엔진의 옵션 값과, 코드가 다른 길로 가는 자료 모양(예: 2×2 교차표, 요인 1개,
  조절변수 종류)이다. 옵션 값은 골든에 나온 값 그대로만 등록한다 (예: PROCESS conf 는 모형 4 에서만 90).
  문항 수·집단 수·사례 수처럼 같은 코드 길을 쓰는 크기는 갈래로 나누지 않는다.
- 엔진이 계산해도 아무 효과가 없는 옵션은 None 으로 바꿔 비교한다
  (PROCESS: 조절변수가 없으면 center·moments, 연속형 조절변수가 없으면 moments).
- 같은 갈래의 골든 실행이 여럿이면, 표·셀 표시는 그 실행들 중 어디에서도 대조하지 않은 것에만 붙인다
  (예: PROCESS 가 상호작용 p ≥ .10 이라 한 실행에서 출력하지 않은 조건부 효과 표도 같은 갈래의 다른 실행에서
  출력·대조했으면 표시하지 않는다).
- 검증된 분석 안에서도 골든과 대조하지 않은 표·셀(SPSS·PROCESS 가 출력하지 않는 셀, 골든 테스트의
  EXCLUDED 목록, 부트스트랩 열처럼 통계적 일치만 확인한 것)은 ``unverified`` 에
  (주소 패턴, 이유) 로 적는다. 주소 패턴은 ``<표 id>/<행 원소를 '.' 로 이은 것>/<열>`` 에 대한
  fnmatch 패턴이다. 패턴 ``<표 id>/*/*`` 은 표 단위 표시가 된다.
  자료에 따라 정해지는 표시(Lilliefors .15–.2 구간, 공선성 진단의 겹친 고유값)는 엔진이
  ``ResultBuilder.mark_unverified`` 로 직접 붙인다.

tests/test_verified.py 가 이 등록부를 골든 테스트와 맞춰 본다: 모든 골든 실행이 verified 이고,
표시되지 않은 모든 수치 셀이 골든 대조 셀이며, 표시된 셀은 대조되지 않은 셀이다.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from fnmatch import fnmatchcase

# ---------------------------------------------------------------------------
# 자료 구조
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Entry:
    """등록부 한 줄: 분석 + 갈래 값 (모두 정확히 같아야 함)."""

    analysis: str
    features: tuple[tuple[str, object], ...]
    golden: tuple[str, ...]  # 골든 근거 식별자 (결과의 verification.golden)
    basis: str  # 사람이 읽는 근거 (결과의 verification.basis)
    unverified: tuple[tuple[str, str], ...] = ()  # (주소 패턴, 이유)

    def feature_dict(self) -> dict:
        return dict(self.features)


@dataclass(frozen=True)
class Verdict:
    """classify 의 판정."""

    status: str  # "verified" | "unverified"
    golden: tuple[str, ...] = ()
    basis: str | None = None
    reason: str | None = None
    unverified: tuple[tuple[str, str], ...] = field(default=())


def _e(analysis: str, features: Mapping, golden, basis: str, unverified=()) -> Entry:
    return Entry(analysis, tuple(sorted(features.items())), tuple(golden), basis, tuple(unverified))


# ---------------------------------------------------------------------------
# 공통 이유 문구
# ---------------------------------------------------------------------------

R_NOT_IN_SPSS = "SPSS 22 출력에 없는 셀이라 골든과 대조하지 않음"
R_RULE = "SPSS 출력이 아닌 제품 판정·선택 규칙 (골든 대조 대상 아님)"
R_NOT_IN_PROCESS = "PROCESS 4.3.1 출력에 없는 셀이라 골든과 대조하지 않음"
R_BOOT = (
    "부트스트랩 열: PROCESS 와 난수 생성기가 달라 같은 값이 나올 수 없음 — "
    "몬테카를로 한계 안의 통계적 일치만 확인 (tests/test_process_bootstrap.py)"
)
R_PROCESS_NOT_PRINTED = (
    "이 옵션 조합의 골든 실행에서 PROCESS 가 출력하지 않은 표 "
    "(상호작용 검정 p 가 탐색 기준보다 커서 조건부 효과를 출력하지 않음 등) — 대조하지 않음"
)

_PROCESS_TOKEN = (
    "PROCESS 4.3.1 출력 토큰(소수 넷째 자리, 다범주 W 코딩표는 셋째 자리)과 대조; "
    "LLCI/ULCI 는 넷째 자리 ±1 승인 예외 (tests/test_process.py)"
)

# ---------------------------------------------------------------------------
# 등록부: SPSS 22
# ---------------------------------------------------------------------------

_SPSS: tuple[Entry, ...] = (
    _e(
        "frequencies",
        {"values": "integer"},
        ["S1 FREQUENCIES", "S2 FREQUENCIES"],
        "골든 S1 FREQUENCIES gender·agegrp·region·xa1, S2 FREQUENCIES grp·g3 "
        "(SPSS 22 셀 단위, tests/test_descriptives.py)",
    ),
    _e(
        "descriptives",
        {},
        ["S1 DESCRIPTIVES", "S2 DESCRIPTIVES", "S3 C04"],
        "골든 S1 DESCRIPTIVES xa·xb·xc·med·wv·yv, S2 DESCRIPTIVES pv·qv·ybv "
        "(SPSS 22 셀 단위, tests/test_descriptives.py), S3 C04 (재현 패키지; tests/test_golden_bundles.py)",
    ),
    _e(
        "correlations",
        {},
        ["S1 CORRELATIONS", "S2 CORRELATIONS", "S3 C05"],
        "골든 S1 CORRELATIONS 6변수, S2 CORRELATIONS 3변수 (Pearson, 양측; "
        "SPSS 22 셀 단위, tests/test_descriptives.py), S3 C05 (재현 패키지; tests/test_golden_bundles.py)",
    ),
    _e(
        "explore",
        {},
        ["S1 EXAMINE 1", "S1 EXAMINE 2", "S2 EXAMINE 1", "S2 EXAMINE 2"],
        "골든 S1 EXAMINE nrm1·nrm2·nrm3·xa 와 nrm1·nrm2 BY region, S2 EXAMINE pv·qv·ybv 와 "
        "ybv BY g3 (SPSS 22 셀 단위, tests/test_normality.py). Lilliefors p 는 Dallal–Wilkinson "
        "7셀, .2 하한 10셀, .10–.15 보간 1셀로 확인",
        [
            ("descriptives/*/q1", R_NOT_IN_SPSS + " (사분위수 범위만 대조)"),
            ("descriptives/*/q3", R_NOT_IN_SPSS + " (사분위수 범위만 대조)"),
            ("normality/*/ks_p_lower_bound", "SPSS 의 각주 표시('*', 하한)와 셀로 대조하지 않음"),
        ],
    ),
    _e(
        "crosstabs",
        {"two_by_two": True},
        ["S2 CROSSTABS grp*g2"],
        "골든 S2 CROSSTABS grp BY g2 (2×2: 연속성 보정, Fisher 정확 검정, 부호 있는 파이; "
        "SPSS 22 셀 단위, tests/test_crosstabs.py)",
        [
            ("crosstabulation/*.col_percent/*", "골든 신택스 /CELLS=COUNT EXPECTED ROW 에 없는 셀"),
            ("crosstabulation/*.total_percent/*", "골든 신택스 /CELLS=COUNT EXPECTED ROW 에 없는 셀"),
            ("chi_square/expected_lt_5/*", "SPSS 각주 문장은 기대 JSON 에 없어 기대빈도 셀로 다시 센 값만 확인"),
            ("chi_square/min_expected/*", "SPSS 각주 문장은 기대 JSON 에 없어 기대빈도 셀로 다시 센 값만 확인"),
        ],
    ),
    _e(
        "crosstabs",
        {"two_by_two": False},
        ["S1 CROSSTABS gender*region", "S1 CROSSTABS gender*agegrp", "S2 CROSSTABS grp*g3"],
        "골든 S1 CROSSTABS gender BY region(2×4)·agegrp(2×3), S2 CROSSTABS grp BY g3(2×3) "
        "(SPSS 22 셀 단위, tests/test_crosstabs.py)",
        [
            ("crosstabulation/*.col_percent/*", "골든 신택스 /CELLS=COUNT EXPECTED ROW 에 없는 셀"),
            ("crosstabulation/*.total_percent/*", "골든 신택스 /CELLS=COUNT EXPECTED ROW 에 없는 셀"),
            ("chi_square/expected_lt_5/*", "SPSS 각주 문장은 기대 JSON 에 없어 기대빈도 셀로 다시 센 값만 확인"),
            ("chi_square/min_expected/*", "SPSS 각주 문장은 기대 JSON 에 없어 기대빈도 셀로 다시 센 값만 확인"),
        ],
    ),
    _e(
        "ttest.independent",
        {},
        ["S1 T-TEST GROUPS", "S2 T-TEST GROUPS", "S3 C07"],
        "골든 S1 T-TEST GROUPS=gender(1 2) xa·med·yv, S2 T-TEST GROUPS=grp(1 2) pv·qv·ybv "
        "(CI 95%; SPSS 22 셀 단위, tests/test_group_tests.py), S3 C07 yv (tests/test_golden_bundles.py)",
        [
            ("levene/*/df1", R_NOT_IN_SPSS + " (독립표본 검정 표에 Levene 자유도가 없음)"),
            ("levene/*/df2", R_NOT_IN_SPSS + " (독립표본 검정 표에 Levene 자유도가 없음)"),
            ("choice/*/*", R_RULE),
        ],
    ),
    _e(
        "ttest.paired",
        {},
        ["S2 T-TEST PAIRS"],
        "골든 S2 T-TEST PAIRS=pv WITH qv (CI 95%; SPSS 22 셀 단위, tests/test_group_tests.py)",
    ),
    _e(
        "anova.oneway",
        {},
        ["S1 ONEWAY BY region", "S1 ONEWAY BY agegrp", "S2 ONEWAY BY g3"],
        "골든 S1 ONEWAY xa·med·yv BY region(4집단)·agegrp(3집단), S2 ONEWAY pv·qv·ybv BY g3(3집단) "
        "(SPSS 22 셀 단위; Games-Howell p·CI 는 승인된 상대오차 1e-5, tests/test_group_tests.py)",
        [
            ("games_howell/*/df", R_NOT_IN_SPSS),
            ("games_howell/*/q", R_NOT_IN_SPSS),
            ("choice/*/*", R_RULE),
        ],
    ),
    _e(
        "reliability.alpha",
        {},
        ["S1 RELIABILITY 1-4", "S2 RELIABILITY 1-2", "S3 C03"],
        "골든 S1 RELIABILITY xa·xa_raw·xc·med, S2 RELIABILITY pv·ybv (문항 3–5개; "
        "SPSS 22 셀 단위, tests/test_reliability.py), S3 C03 xa (tests/test_golden_bundles.py)",
    ),
    _e(
        "regression.hierarchical",
        {"spss_tolerance_ok": True},
        ["S1 REGRESSION 1", "S1 REGRESSION 2", "S1 REGRESSION 3", "S2 REGRESSION 1",
         "S3 C08", "S3 C09", "S3 C10", "S3 C11", "S4 R003", "S4 R004", "S4 R005"],
        "골든 S1 REGRESSION 3개(2·3블록, 조절 위계 포함), S2 REGRESSION 1개(2블록) "
        "(SPSS 22 셀 단위, tests/test_regression.py); S3 C08 (2블록), C09–C11 (조절 3블록, 집단 선택 포함), "
        "S4 R003–R005 (1블록, 집단 선택 포함) (tests/test_golden_bundles.py). 고유값이 겹친 차원의 분산 비율은 제외",
    ),
)

_FACTOR_ROTATION = [
    (
        "rotation/*/*",
        "SPSS 각주 '…반복계산에서 회전이 수렴되었습니다' 본문이 기대 JSON 에 없어 대조하지 않음",
    )
]


def _factor(golden, basis, **features) -> Entry:
    base = {"n_factors": None, "min_eigenvalue": None, "max_iter": 25, "rotation": "varimax"}
    base.update(features)
    rot = [] if base["single_factor"] else _FACTOR_ROTATION
    return _e(
        "factor.pca",
        base,
        golden,
        basis + " (주성분, 베리맥스, ITERATE(25); SPSS 22 셀 단위, tests/test_factor.py)",
        rot,
    )


_FACTOR: tuple[Entry, ...] = (
    _factor(
        ["S1 FACTOR A1", "S1 FACTOR A2", "S1 FACTOR A3", "S3 C02"],
        "골든 S1 FACTOR A1·A2·A3 (MINEIGEN(1), 요인 6·3·3개), S3 C02 (25문항, 요인 6개)",
        min_eigenvalue=1.0,
        single_factor=False,
    ),
    _factor(
        ["S1 FACTOR A7", "S2 FACTOR 1"],
        "골든 S1 FACTOR A7, S2 FACTOR 1 (MINEIGEN(1), 요인 1개 — 회전 없음)",
        min_eigenvalue=1.0,
        single_factor=True,
    ),
    _factor(
        ["S1 FACTOR A6"],
        "골든 S1 FACTOR A6 (MINEIGEN(0.5), 요인 8개)",
        min_eigenvalue=0.5,
        single_factor=False,
    ),
    _factor(
        ["S1 FACTOR A4", "S2 FACTOR 2"],
        "골든 S1 FACTOR A4, S2 FACTOR 2 (FACTORS(2))",
        n_factors=2,
        single_factor=False,
    ),
    _factor(["S2 FACTOR 3"], "골든 S2 FACTOR 3 (FACTORS(3))", n_factors=3, single_factor=False),
    _factor(["S1 FACTOR A5"], "골든 S1 FACTOR A5 (FACTORS(4))", n_factors=4, single_factor=False),
    _e(
        "factor.harman",
        {},
        ["S1 FACTOR A1-A7", "S2 FACTOR 1-3", "S3 C01", "S4 R006"],
        "골든 S1 FACTOR A1–A7, S2 FACTOR 1–3 의 초기 고유값·분산 % 와 같음 "
        "(factor.pca 골든 셀과 같은 값임을 확인, tests/test_factor.py); S3 C01, S4 R006: 패키지의 Harman 신택스 "
        "(FACTORS(1) NOROTATE) 출력 1행 초기·추출 고유값·분산 % 와 대조 (tests/test_golden_bundles.py)",
        [
            ("harman/*/n_eigenvalue_above_1", "골든 셀에서 다시 센 값 (SPSS 출력 셀이 아님)"),
            ("harman/*/threshold", R_RULE),
            ("harman/*/below_threshold", R_RULE),
        ],
    ),
)

# ---------------------------------------------------------------------------
# 등록부: PROCESS 4.3.1 (Baron–Kenny·Sobel 포함)
# ---------------------------------------------------------------------------

_MEDIATION: tuple[Entry, ...] = (
    _e(
        "mediation.baron_kenny",
        {"covariates": True},
        ["S1 PROCESS 1", "S4 R002"],
        "골든 S1 PROCESS 실행 1 (모형 4, 공변량 xb xc, /stand=1) 의 세 회귀 계수·모형 요약·표준화 계수; "
        "PROCESS 4.3.1 출력 토큰(소수 넷째 자리)과 대조 (tests/test_mediation_regression.py). "
        "골든 S4 R002: 같은 세 회귀를 SPSS 22 REGRESSION 3개로 실행한 출력과 셀 단위 대조 (B·SE·베타·t·p, "
        "R·R²·수정 R²·F·df·p, a·b 경로; tests/test_golden_bundles.py)",
        [
            ("judgment/*/*", R_RULE),
        ],
    ),
    _e(
        "mediation.baron_kenny",
        {"covariates": False},
        ["S1 PROCESS 24", "S2 PROCESS 1", "S4 R001"],
        "골든 S1 PROCESS 실행 24, S2 PROCESS 실행 1 (모형 4, 공변량 없음) 의 세 회귀 계수·모형 요약; "
        "PROCESS 4.3.1 출력 토큰(소수 넷째 자리)과 대조 (tests/test_mediation_regression.py). "
        "골든 S4 R001: 같은 세 회귀를 SPSS 22 REGRESSION 3개로 실행한 출력과 셀 단위 대조 (B·SE·베타·t·p, "
        "R·R²·수정 R²·F·df·p, a·b 경로; tests/test_golden_bundles.py)",
        [
            ("judgment/*/*", R_RULE),
        ],
    ),
    _e(
        "mediation.sobel",
        {"input": "data", "order": 2, "covariates": True},
        ["S1 PROCESS 1"],
        "골든 S1 PROCESS 실행 1 (모형 4, 공변량 xb xc) 의 Normal theory test 와 a·b 경로; "
        "PROCESS 4.3.1 출력 토큰(소수 넷째 자리)과 대조 (tests/test_mediation_regression.py)",
    ),
    _e(
        "mediation.sobel",
        {"input": "data", "order": 2, "covariates": False},
        ["S1 PROCESS 24", "S2 PROCESS 1"],
        "골든 S1 PROCESS 실행 24, S2 PROCESS 실행 1 (모형 4) 의 Normal theory test 와 a·b 경로; "
        "PROCESS 4.3.1 출력 토큰(소수 넷째 자리)과 대조 (tests/test_mediation_regression.py)",
    ),
    _e(
        "mediation.sobel",
        {"input": "summary", "order": 2},
        ["S1 PROCESS 1", "S1 PROCESS 24", "S2 PROCESS 1"],
        "골든 S1 PROCESS 실행 1·24, S2 실행 1 의 a, se_a, b, se_b 를 넣으면 sobel_from_data 와 "
        "같은 값이고 그 값이 PROCESS Normal theory test 토큰(소수 넷째 자리)과 같음 "
        "(tests/test_mediation_regression.py)",
    ),
)

PROCESS_BOOT_UNVERIFIED: tuple[tuple[str, str], ...] = (
    ("indirect_boot/*/*", R_BOOT),
    ("index_modmed_boot/*/*", R_BOOT),
    ("contrasts_boot/*/*", R_BOOT),
    ("standardized_boot/*/*", R_BOOT),
    ("bootstrap/*/*", R_NOT_IN_PROCESS + " (재표본 수·다시 뽑은 재표본 수)"),
)

PROCESS_DEFAULTS = {
    "center": None,
    "moments": None,
    "mcw": 0,
    "conf": 95.0,
    "total": 0,
    "normal": 0,
    "stand": 0,
    "jn": 0,
    "contrast": 0,
    "covariates": False,
}


def _process(model, mediators, w, z, runs, tables=(), cells=(), **options) -> Entry:
    """PROCESS 갈래 하나. runs: [(세트, 실행 번호)], tables: 출력되지 않아 대조하지 않은 표."""
    features = {"model": model, "mediators": mediators, "w": w, "z": z, **PROCESS_DEFAULTS}
    for key, value in options.items():
        if key not in PROCESS_DEFAULTS:
            raise KeyError(key)
        features[key] = value
    # 실행 번호(정수)는 S1·S2 골든 .sps 의 process 명령 순서, 문자열은 검증 묶음(S3·S4)의 분석 id
    golden = [f"{s.upper()} PROCESS {i}" if isinstance(i, int) else f"{s.upper()} {i}" for s, i in runs]
    by_set: dict[str, list[str]] = {}
    for s, i in runs:
        by_set.setdefault(s.upper(), []).append(str(i))
    where = "; ".join(f"{s} 실행 {', '.join(ix)}" if ix[0].isdigit() else f"{s} {', '.join(ix)}"
                      for s, ix in by_set.items())
    unverified = [(f"{t}/*/*", R_PROCESS_NOT_PRINTED) for t in tables]
    unverified += [(pattern, reason) for pattern, reason in cells]
    unverified += list(PROCESS_BOOT_UNVERIFIED)
    return _e(
        f"process.model{model}",
        features,
        golden,
        f"골든 PROCESS {where} — 점추정; {_PROCESS_TOKEN}",
        unverified,
    )


C, D, G = "continuous", "dichotomous", "multicategorical"

# 모형 92 + 연속형 W (S4 D031·D063): PROCESS 는 p < .10 인 상호작용의 조건부 효과만 출력한다 — M1 식의
# X*W, Y 식의 M2*W 는 p ≥ .10 이라 출력되지 않았다 (M2 식의 X*W·M1*W, Y 식의 M1*W 는 출력·대조).
# 같은 표의 출력되지 않은 행만 표시한다.
_M92_PARTIAL = (
    ("conditional_x_on_m/m1.*/*", R_PROCESS_NOT_PRINTED),
    ("conditional_m_on_y/m2.*/*", R_PROCESS_NOT_PRINTED),
)

_PROCESS: tuple[Entry, ...] = (
    # 모형 1
    _process(1, 0, C, None, [("s1", 3)], center=0, moments=1, jn=1, covariates=True),
    _process(1, 0, C, None, [("s1", 4)], center=1, moments=0, jn=1),
    _process(1, 0, C, None, [("s1", 5)], center=2, moments=1),
    _process(1, 0, C, None, [("s1", 26)], center=1, moments=1),
    # S2 실행 2 는 상호작용 p ≥ .10 이라 조건부 효과·J-N 표를 출력하지 않았고 S4 D004 가 출력·대조함
    _process(1, 0, C, None, [("s2", 2), ("s4", "D004")], center=1, moments=1, jn=1),
    _process(1, 0, D, None, [("s1", 6), ("s4", "D006")], ["conditional_x_on_y"], center=2),
    _process(1, 0, G, None, [("s2", 3)], ["conditional_x_on_y"], center=0, mcw=1),
    # 모형 2, 3
    _process(2, 0, C, D, [("s1", 22)], center=2, moments=1, covariates=True),
    _process(3, 0, D, C, [("s1", 21)], ["conditional_interaction", "conditional_x_on_y"],
             center=2, moments=1),
    # 모형 4, 6
    _process(4, 1, None, None, [("s1", 1)],
             cells=[("effects/*/ps", R_NOT_IN_PROCESS + " (부분 표준화 효과)")],
             total=1, normal=1, stand=1, covariates=True),
    _process(4, 1, None, None, [("s1", 24), ("s2", 1), ("s4", "D001")], total=1, normal=1),
    _process(4, 1, None, None, [("s1", 23)], conf=90.0),
    _process(6, 2, None, None, [("s1", 2), ("s4", "D035")], total=1, covariates=True),
    # 모형 5, 7, 8, 14, 15, 58, 59
    _process(5, 1, D, None, [("s1", 15)], center=0),
    _process(7, 1, C, None, [("s1", 7)], ["conditional_x_on_m"], center=1, moments=1, covariates=True),
    _process(7, 1, C, None, [("s1", 25)], ["conditional_x_on_m"], center=1, moments=1),
    _process(7, 1, C, None, [("s1", 8)], ["conditional_x_on_m"], center=1, moments=0),
    _process(7, 1, D, None, [("s2", 4)], center=0),
    _process(8, 1, D, None, [("s1", 10)], ["conditional_x_on_m"], center=0),
    _process(8, 1, G, None, [("s1", 19)], ["conditional_x_on_m"], center=0, mcw=1),
    _process(14, 1, C, None, [("s1", 9)], center=1, moments=1, covariates=True),
    _process(14, 1, D, None, [("s1", 11)], ["conditional_m_on_y"], center=0),
    _process(14, 1, G, None, [("s1", 20)], ["conditional_m_on_y"], center=0, mcw=1),
    _process(15, 1, D, None, [("s1", 12)], ["conditional_m_on_y"], center=0),
    _process(58, 1, D, None, [("s1", 13)], ["conditional_m_on_y", "conditional_x_on_m"], center=0),
    _process(59, 1, D, None, [("s1", 14)], ["conditional_m_on_y", "conditional_x_on_m"],
             center=0, covariates=True),
    # 모형 83, 85, 92 (매개변수 2개)
    _process(83, 2, D, None, [("s1", 16)], ["conditional_x_on_m"], center=0),
    _process(85, 2, D, None, [("s1", 17)], ["conditional_x_on_m"], center=0),
    _process(92, 2, D, None, [("s1", 18)],
             ["conditional_m1_on_m2", "conditional_m_on_y", "conditional_x_on_m"], center=0),
    # ---- 검증 묶음 3 (S3): 집단 선택(gender = 2) 실행과 /stand=1 공변량 모형 4 (시드 20개)
    _process(1, 0, C, None, [("s3", "C12")], center=0, moments=1, jn=1),
    _process(7, 1, C, None, [("s3", "C13")], ["conditional_x_on_m"], center=0, moments=1),
    _process(4, 1, None, None, [("s3", f"B{k:02d}") for k in range(1, 21)],
             cells=[("effects/*/ps", R_NOT_IN_PROCESS + " (부분 표준화 효과)")], stand=1, covariates=True),
    # ---- 검증 묶음 4 (S4): 공변량 없음 (D002–D032)
    _process(4, 2, None, None, [("s4", "D002")], total=1, normal=1, contrast=1),
    _process(6, 2, None, None, [("s4", "D003")], total=1),
    _process(1, 0, C, None, [("s4", "D005")], center=2, moments=1, jn=1),
    _process(1, 0, G, None, [("s4", "D007")], ["conditional_x_on_y"], center=2, mcw=1),
    _process(2, 0, C, C, [("s4", "D008")], center=2, moments=1),
    _process(3, 0, C, C, [("s4", "D009")], ["conditional_interaction", "conditional_x_on_y"], center=2, moments=1),
    _process(5, 1, C, None, [("s4", "D010")], center=2, moments=1),
    _process(5, 1, D, None, [("s4", "D011")], center=2),
    _process(7, 1, C, None, [("s4", "D012")], ["conditional_x_on_m"], center=2, moments=1),
    _process(7, 1, D, None, [("s4", "D013")], ["conditional_x_on_m"], center=2),
    _process(7, 1, G, None, [("s4", "D014")], ["conditional_x_on_m"], center=2, mcw=1),
    _process(8, 1, C, None, [("s4", "D015")], ["conditional_x_on_m"], center=2, moments=1),
    _process(8, 1, D, None, [("s4", "D016")], ["conditional_x_on_m"], center=2),
    _process(8, 1, G, None, [("s4", "D017")], ["conditional_x_on_m"], center=2, mcw=1),
    _process(14, 1, C, None, [("s4", "D018")], center=2, moments=1),
    _process(14, 1, D, None, [("s4", "D019")], ["conditional_m_on_y"], center=2),
    _process(14, 1, G, None, [("s4", "D020")], ["conditional_m_on_y"], center=2, mcw=1),
    _process(15, 1, C, None, [("s4", "D021")], center=2, moments=1),
    _process(15, 1, D, None, [("s4", "D022")], ["conditional_m_on_y"], center=2),
    _process(58, 1, C, None, [("s4", "D023")], ["conditional_x_on_m"], center=2, moments=1),
    _process(58, 1, D, None, [("s4", "D024")], ["conditional_m_on_y", "conditional_x_on_m"], center=2),
    _process(59, 1, C, None, [("s4", "D025")], ["conditional_x_on_m"], center=2, moments=1),
    _process(59, 1, D, None, [("s4", "D026")], ["conditional_m_on_y", "conditional_x_on_m"], center=2),
    _process(83, 2, C, None, [("s4", "D027")], ["conditional_x_on_m"], center=2, moments=1),
    _process(83, 2, D, None, [("s4", "D028")], ["conditional_x_on_m"], center=2),
    _process(85, 2, C, None, [("s4", "D029")], ["conditional_x_on_m"], center=2, moments=1),
    _process(85, 2, D, None, [("s4", "D030")], ["conditional_x_on_m"], center=2),
    _process(92, 2, C, None, [("s4", "D031")], cells=_M92_PARTIAL, center=2, moments=1),
    _process(92, 2, D, None, [("s4", "D032")],
             ["conditional_m1_on_m2", "conditional_m_on_y", "conditional_x_on_m"], center=2),
    # ---- 검증 묶음 4 (S4): 공변량 (D033–D064; D035 는 위 S1 실행 2 갈래)
    _process(4, 1, None, None, [("s4", "D033")], total=1, normal=1, covariates=True),
    _process(4, 2, None, None, [("s4", "D034")], total=1, normal=1, contrast=1, covariates=True),
    _process(1, 0, C, None, [("s4", "D036")], center=1, moments=1, jn=1, covariates=True),
    _process(1, 0, C, None, [("s4", "D037")], center=2, moments=1, jn=1, covariates=True),
    _process(1, 0, D, None, [("s4", "D038")], ["conditional_x_on_y"], center=2, covariates=True),
    _process(1, 0, G, None, [("s4", "D039")], ["conditional_x_on_y"], center=2, mcw=1, covariates=True),
    _process(2, 0, C, C, [("s4", "D040")], center=2, moments=1, covariates=True),
    _process(3, 0, C, C, [("s4", "D041")], ["conditional_interaction", "conditional_x_on_y"],
             center=2, moments=1, covariates=True),
    _process(5, 1, C, None, [("s4", "D042")], center=2, moments=1, covariates=True),
    _process(5, 1, D, None, [("s4", "D043")], center=2, covariates=True),
    _process(7, 1, C, None, [("s4", "D044")], ["conditional_x_on_m"], center=2, moments=1, covariates=True),
    _process(7, 1, D, None, [("s4", "D045")], ["conditional_x_on_m"], center=2, covariates=True),
    _process(7, 1, G, None, [("s4", "D046")], ["conditional_x_on_m"], center=2, mcw=1, covariates=True),
    _process(8, 1, C, None, [("s4", "D047")], ["conditional_x_on_m"], center=2, moments=1, covariates=True),
    _process(8, 1, D, None, [("s4", "D048")], ["conditional_x_on_m"], center=2, covariates=True),
    _process(8, 1, G, None, [("s4", "D049")], ["conditional_x_on_m"], center=2, mcw=1, covariates=True),
    _process(14, 1, C, None, [("s4", "D050")], center=2, moments=1, covariates=True),
    _process(14, 1, D, None, [("s4", "D051")], ["conditional_m_on_y"], center=2, covariates=True),
    _process(14, 1, G, None, [("s4", "D052")], ["conditional_m_on_y"], center=2, mcw=1, covariates=True),
    _process(15, 1, C, None, [("s4", "D053")], center=2, moments=1, covariates=True),
    _process(15, 1, D, None, [("s4", "D054")], ["conditional_m_on_y"], center=2, covariates=True),
    _process(58, 1, C, None, [("s4", "D055")], ["conditional_x_on_m"], center=2, moments=1, covariates=True),
    _process(58, 1, D, None, [("s4", "D056")], ["conditional_m_on_y", "conditional_x_on_m"], center=2,
             covariates=True),
    _process(59, 1, C, None, [("s4", "D057")], ["conditional_x_on_m"], center=2, moments=1, covariates=True),
    _process(59, 1, D, None, [("s4", "D058")], ["conditional_m_on_y", "conditional_x_on_m"], center=2,
             covariates=True),
    _process(83, 2, C, None, [("s4", "D059")], ["conditional_x_on_m"], center=2, moments=1, covariates=True),
    _process(83, 2, D, None, [("s4", "D060")], ["conditional_x_on_m"], center=2, covariates=True),
    _process(85, 2, C, None, [("s4", "D061")], ["conditional_x_on_m"], center=2, moments=1, covariates=True),
    _process(85, 2, D, None, [("s4", "D062")], ["conditional_x_on_m"], center=2, covariates=True),
    _process(92, 2, C, None, [("s4", "D063")], cells=_M92_PARTIAL, center=2, moments=1, covariates=True),
    _process(92, 2, D, None, [("s4", "D064")],
             ["conditional_m1_on_m2", "conditional_m_on_y", "conditional_x_on_m"], center=2, covariates=True),
)

REGISTRY: tuple[Entry, ...] = _SPSS + _FACTOR + _MEDIATION + _PROCESS


def _check_registry() -> None:
    seen = set()
    for entry in REGISTRY:
        key = (entry.analysis, entry.features)
        if key in seen:
            raise ValueError(f"등록부에 같은 갈래가 둘: {key}")
        seen.add(key)


_check_registry()

# ---------------------------------------------------------------------------
# 판정
# ---------------------------------------------------------------------------

REASON_ERROR = "오류 결과 (status = error) 는 검증 대상이 아님"
REASON_NOT_CLASSIFIED = "엔진이 검증 갈래를 지정하지 않음 (등록부와 대조하지 않은 결과)"


def entries_for(analysis: str) -> list[Entry]:
    return [e for e in REGISTRY if e.analysis == analysis]


def _fmt(value: object) -> str:
    return "None" if value is None else repr(value)


def classify(analysis: str, features: Mapping[str, object]) -> Verdict:
    """실제 호출의 (분석, 갈래 값) 이 등록부의 한 줄과 정확히 같으면 verified."""
    features = dict(features)
    candidates = entries_for(analysis)
    for entry in candidates:
        if entry.feature_dict() == features:
            return Verdict("verified", entry.golden, basis=entry.basis, unverified=entry.unverified)
    if not candidates:
        return Verdict("unverified", reason=f"{analysis}: 골든 대조 기록이 없는 분석")

    def diffs(entry: Entry) -> list[str]:
        ref = entry.feature_dict()
        out = []
        for key in sorted(set(ref) | set(features)):
            if ref.get(key, "(없음)") != features.get(key, "(없음)"):
                out.append(f"{key}={_fmt(features.get(key))} (골든: {_fmt(ref.get(key))})")
        return out

    best = min(candidates, key=lambda e: (len(diffs(e)), e.golden))
    return Verdict(
        "unverified",
        reason=(
            f"골든에 없는 옵션·모양 조합: {', '.join(diffs(best))} — "
            f"가장 가까운 검증 갈래의 근거: {', '.join(best.golden)}"
        ),
    )


def match_address(pattern: str, table_id: str, row: list[str], col: str) -> bool:
    """주소 패턴(``표/행/열`` fnmatch)이 셀에 맞는지."""
    return fnmatchcase(f"{table_id}/{'.'.join(row)}/{col}", pattern)


def table_pattern(pattern: str) -> str | None:
    """``<표 id>/*/*`` 꼴이면 표 id, 아니면 None (표 단위 표시)."""
    head, sep, tail = pattern.partition("/")
    if sep and tail == "*/*" and not any(ch in head for ch in "*?["):
        return head
    return None
