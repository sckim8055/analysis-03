"""T-51 검증 묶음 3·4 (골든 세트 S3·S4): 사용자가 SPSS 22 + PROCESS 4.3.1 로 실행한 재현 패키지 결과.

S1·S2 와 같은 방식으로 셀마다 대조한다 (허용 오차는 기본값만: 상대 1e-7 / 절대 1e-9, PROCESS 는 4자리 토큰과
승인된 LLCI/ULCI ±1 규칙). 요청은 golden/synthetic/s{3,4}/check{3,4}_requests.json 그대로이고 결과는 제품 경로
(커밋된 syn_a.sav → dataprep → AnalysisSample → runner.execute) 와 엔진 직접 호출(tests/golden_cases.py 의
S3·S4 케이스, PROCESS 는 여기서도 따로) 두 가지로 만든다.

- 개인 정보: golden/ 아래 모든 파일에 드라이브 문자 경로, '내 드라이브', 'Papers', 경로를 준 CD 명령이 없다
  (tools/golden/extract_spv.private_findings — 추출 단계도 같은 함수로 막는다).
- 출처: 커밋된 신택스·설정의 sha256 이 패키지 설정과 같고, 커밋된 요청 목록으로 repro 가 바이트 그대로 다시
  만든다.
- SPSS 표: 분석마다 mapping·대조 대상 표·제외 셀(이유)·대조하지 않는 표(이유)·비교 셀 수.
- PROCESS: 모든 비부트스트랩 토큰을 대조하고, 부트스트랩 열은 기존 몬테카를로 한계(tests/test_process_bootstrap.py)
  로만 본다. B01–B20 은 시드 20개(PROCESS)와 우리 시드 200개의 분포를 비교한다 (보고 + 느슨한 단언).
"""

from __future__ import annotations

import hashlib
import json
import importlib.util
import math
import sys
from dataclasses import dataclass, field

import golden_data_bundles as gb
import numpy as np
import pytest
from golden_data import raw as golden_raw
from golden_data import scores as golden_scores
from golden_data_process import (
    BOOT_COLMAP,
    BOOT_COLS,
    block_targets,
    boot_targets,
    centered_from_notes,
    compare_run,
    parse_command,
    printed_focal_tables,
    process_token,
)
from golden_runner import (
    ROOT,
    assert_golden,
    assert_valid_result,
    load_expected,
    uncovered_expected,
)
from repro import build_files
from repro.syntax import normalize_request
from runner_fixtures import golden_sample, part_view
from statcore.context import make_context
from statcore.process import bootstrap as pb
from statcore.process import derive_seed, prepare, process_model
from statcore.regression import CONSTANT
from statcore.result import get_cell
from test_descriptives import DESC_COLS, _corr_mapping
from test_factor import FACTOR_SUBTYPES, _factor_mapping, _row_order, _sort_order
from test_group_tests import GROUP_STAT_COLS, PAIRED_TEST_COLS, _independent_mapping
from test_regression import COEF_COLS, _reg_mapping
from test_reliability import _mapping as rel_mapping

_spec = importlib.util.spec_from_file_location("golden_extract_spv", ROOT / "tools" / "golden" / "extract_spv.py")
extract_spv = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = extract_spv  # dataclass 가 모듈을 찾을 수 있게
_spec.loader.exec_module(extract_spv)

SETS = ("s3", "s4")
SE_REL, CI_REL, ABS = 0.08, 0.25, 0.00006  # tests/test_process_bootstrap.py 의 몬테카를로 한계 (그대로)


# ---------------------------------------------------------------------------
# 개인 정보
# ---------------------------------------------------------------------------
# 이 티켓 전부터 있던 S1·S2·S3 신택스의 중립 자리표시자 CD 줄과 그 줄을 설명하는 README (개인 경로가 아님;
# tests/test_synthetic_golden.py 가 신택스에 이 한 줄만 있는지 확인한다). 이 네 파일의 이 문자열만 예외로 둔다.
LEGACY_CD_PLACEHOLDER = "CD 'C:\\golden'."
LEGACY_SPS = {"s1/golden_s1.sps", "s2/golden_s2.sps", "s3/golden_s3.sps"}
LEGACY_DOC = {"README.md"}
BINARY_SUFFIXES = {".sav", ".zsav", ".spv"}


def _golden_files():
    """golden/ 아래 저장소 파일 (golden/real 은 .gitignore 로 커밋이 막혀 있어 빼고, 파이썬 캐시도 뺀다)."""
    base = ROOT / "golden"
    return sorted(p for p in base.rglob("*") if p.is_file() and p.relative_to(base).parts[0] != "real"
                  and "__pycache__" not in p.parts)


def test_no_private_paths_under_golden():
    """golden/ 아래 모든 파일: 드라이브 문자 경로·'내 드라이브'·'Papers'·경로를 준 CD 명령이 없다."""
    checked = 0
    for path in _golden_files():
        rel = path.relative_to(ROOT / "golden" / "synthetic").as_posix() if "synthetic" in path.parts else path.name
        data = path.read_bytes()
        if path.suffix.lower() in BINARY_SUFFIXES:
            # 이진 파일은 표지 문자열만 (UTF-8 / UTF-16LE 바이트) 찾는다
            for marker in extract_spv.PRIVATE_MARKERS:
                for enc in ("utf-8", "utf-16-le"):
                    assert marker.encode(enc) not in data, (rel, marker)
            checked += 1
            continue
        text = data.decode("utf-8-sig")
        if rel in LEGACY_SPS:
            lines = [ln for ln in text.splitlines() if ln.strip() != LEGACY_CD_PLACEHOLDER]
            assert len(lines) == len(text.splitlines()) - 1, rel  # 자리표시자 줄은 정확히 하나
            text = "\n".join(lines)
        elif rel in LEGACY_DOC:
            text = text.replace(LEGACY_CD_PLACEHOLDER, "")
        assert extract_spv.private_findings(text) == [], rel
        checked += 1
    assert checked >= 20


@pytest.mark.parametrize("text, n", [
    ("CD 'X:\\a\\b'.", 2), ("C:/data", 1), ("내 드라이브/x", 1), ("Papers", 1), ("  cd \"/home/u\".", 1),
    ("* 예시   CD '이 파일들이 들어 있는 폴더 경로'.", 0), ("Custom Seed: 20261130", 0), ("Y : yv", 0),
])
def test_private_findings_detector(text, n):
    assert len(extract_spv.private_findings(text)) == n


# ---------------------------------------------------------------------------
# 출처: 커밋된 파일이 패키지와 같고 요청 목록으로 다시 만들 수 있음
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("set_name", SETS)
def test_bundle_provenance(set_name):
    st = gb.settings(set_name)
    sps = gb.bundle_file(set_name, "sps").read_bytes()
    assert st["files"]["analysis.sps"] == "sha256:" + hashlib.sha256(sps).hexdigest()
    assert sps.startswith(b"\xef\xbb\xbf") and sps.count(b"\n") == sps.count(b"\r\n")
    assert st["sample"]["sample_hash"] == golden_sample("s1").sample_hash
    assert st["sample"]["n"] == 320
    # 요청 목록 = 설정의 분석 (정규화 후), 집단 선택도 같음
    reqs = gb.analyses(set_name)
    assert [a["id"] for a in reqs] == [a["id"] for a in st["analyses"]]
    for a, s in zip(reqs, st["analyses"]):
        assert normalize_request(a["request"]) == s["request"], a["id"]
        g = s["group"]
        assert a.get("group") == (None if g is None else {"variable": g["variable"], "value": g["value"]})
    # repro 로 다시 만들면 신택스·설정이 바이트 그대로
    files = build_files(golden_sample("s1"), analyses=[{**a, "result_hash": "sha256:" + "0" * 64} for a in reqs],
                        scores=gb.scores(set_name), engine_version=gb.ENGINE_VERSION,
                        generated_at=gb.GENERATED_AT[set_name])
    # 머리말 주석(안내 문구)은 그 뒤로 바뀔 수 있다: 실행되는 명령(주석 아닌 줄)이 바이트 그대로인지 본다.
    def commands(data: bytes) -> list[bytes]:
        return [ln for ln in data.split(b"\r\n") if ln.strip() and not ln.startswith(b"*")]

    assert commands(files["analysis.sps"]) == commands(sps)
    made = json.loads(files["settings.json"])
    kept = json.loads(gb.bundle_file(set_name, "settings").read_bytes())
    for name in ("analysis.sps", "README.txt"):  # 안내 문구가 든 두 파일의 해시는 문구와 함께 바뀜
        made["files"].pop(name, None)
        kept["files"].pop(name, None)
    assert made == kept


@pytest.mark.parametrize("set_name", SETS)
def test_every_analysis_has_output(set_name):
    """신택스 주석의 분석 id 로 모든 요청이 SPSS 표 또는 PROCESS 실행에 짝지어진다."""
    table_ids = {t.get("analysis") for t in gb.expected_spss(set_name)["tables"]}
    run_ids = [r.get("analysis") for r in gb.expected_process(set_name)["runs"]]
    assert table_ids - {None} | set(run_ids) == set(gb.ids(set_name))
    assert {t["command"] for t in gb.expected_spss(set_name)["tables"] if "analysis" not in t} == {"SHOW"}
    assert run_ids == gb.ids(set_name, "process")
    assert gb.expected_process(set_name)["skipped_runs"] == [
        {"reason": "process.sps 불러오기 (PROCESS is now ready for use.)"}]
    assert all("unparsed" not in r for r in gb.expected_process(set_name)["runs"])


# ---------------------------------------------------------------------------
# SPSS 표: 분석별 mapping
# ---------------------------------------------------------------------------
R_NO_CELLS = "수치 셀이 없음 (입력 변수 이름 목록만 있음)"
R_RESIDUALS = "잔차 통계는 대상 아님 (S1·S2 와 같음: tests/test_regression.py)"
R_CPS = "케이스 처리 요약: 엔진이 내지 않는 셀 (유효·제외 사례 수와 %) — S1·S2 와 같게 대조하지 않음"
R_HARMAN_REST = ("Harman 결과(factor.harman)는 첫 성분의 고유값·분산 % 만 계산한다 — 이 표의 나머지 셀은 "
                 "같은 문항의 요인 1개 주성분 요청(factor, factors=1)으로 따로 대조 (test_harman_spss_output_*)")
R_TIED = ("고유값이 겹친 차원(1단계 1·2차원)의 분산 비율: 자료로 정해지는 값이 아님 — 재현하지 못함 "
          "(SPSS .5/.5, 우리 1/0; S1 REGRESSION 2 와 같은 경우, 엔진이 셀 단위 미검증 표시)")
R_BK_NOT_COMPUTED = "Baron–Kenny 결과에 없는 셀 (추정값의 표준오차·제곱합·평균 제곱·총 자유도)"


@dataclass
class SpssCheck:
    view: dict
    mapping: list
    index: int | None = None  # runner 결과의 부분 번호 (p<i>_)
    rename: dict = field(default_factory=dict)  # 우리 이름 → SPSS 라벨 (view 에 적용한 것)
    targeted: list = field(default_factory=list)  # 셀 단위로 모두 덮는 기대 표
    excluded: list = field(default_factory=list)  # 대상 표 안에서 제외한 셀 (주소)
    excluded_reason: str = ""
    not_targeted: dict = field(default_factory=dict)  # 대조하지 않는 기대 표 → 이유
    extra_ours: frozenset = frozenset()  # 값이 아닌 방법(행 순서 등)으로 대조한 우리 셀


def _labels(set_name: str, names=None) -> dict:
    lab = gb.spss_labels(set_name)
    return {k: v for k, v in lab.items() if (names is None or k in names) and k != v}


def _prefix(set_name, aid, k=0) -> str:
    return gb.spss_prefixes(set_name, aid)[k]


def _tables_of(set_name, prefix) -> list[str]:
    return [t["id"] for t in gb.expected_spss(set_name)["tables"] if t["id"].startswith(prefix + "/")]


def _check_factor(set_name, aid, res, req, k=None):
    pre = _prefix(set_name, aid)
    rename = _labels(set_name, req["reverse"])
    view = part_view(res, rename=rename)
    names = [rename.get(i, i) for i in req["items"]]
    present = {t.split("/")[1].removesuffix("#1") for t in _tables_of(set_name, pre)}
    if k is None:  # 요인 수 = SPSS 성분 행렬의 열 수
        k = len({tuple(c["col"]) for t in gb.spss_tables(set_name, aid) if t["subtype"] == "Factor Matrix"
                 for c in t["cells"]})
    mapping = _factor_mapping(int(pre.split("#")[1]), names, len(names), k)
    targeted = [f"{pre}/{s}#1" for s in FACTOR_SUBTYPES if s in present]
    sort_cells = frozenset(("sort_order", (i,), "position") for i in req["items"])
    return SpssCheck(view, mapping, rename=rename, targeted=targeted, extra_ours=sort_cells)


def _check_harman(set_name, aid, res, req):
    pre = _prefix(set_name, aid)
    tv = f"{pre}/total_variance_explained#1"
    row = ["first_factor"]
    mapping = [
        (("harman", row, "eigenvalue"), (tv, ["1"], ["초기 고유값", "총계"])),
        (("harman", row, "eigenvalue"), (tv, ["1"], ["추출 제곱합 로딩", "총계"])),
        (("harman", row, "percent_of_variance"), (tv, ["1"], ["초기 고유값", "분산의 %"])),
        (("harman", row, "percent_of_variance"), (tv, ["1"], ["추출 제곱합 로딩", "분산의 %"])),
    ]
    return SpssCheck(res, mapping, not_targeted={t: R_HARMAN_REST for t in _tables_of(set_name, pre)})


def _check_reliability(set_name, aid, res, req):
    pre = _prefix(set_name, aid)
    rename = _labels(set_name, req["reverse"])
    mapping = rel_mapping(int(pre.split("#")[1]), [rename.get(i, i) for i in req["items"]])
    return SpssCheck(part_view(res, rename=rename), mapping, rename=rename,
                     targeted=[f"{pre}/reliability_statistics#1", f"{pre}/item_total_statistics#1"],
                     not_targeted={f"{pre}/case_processing_summary#1": R_CPS})


def _check_descriptives(set_name, aid, res, req):
    rename = _labels(set_name, req["variables"])
    table = f"{_prefix(set_name, aid)}/descriptive_statistics#1"
    mapping = [(("descriptives", [rename[v]], col), (table, [rename[v]], exp_col))
               for v in req["variables"] for col, exp_col in DESC_COLS.items()]
    return SpssCheck(part_view(res, rename=rename), mapping, rename=rename, targeted=[table],
                     excluded=[(table, ("유효한 N(목록별)",), ("N", "통계"))],
                     excluded_reason="목록별 유효 N 은 입력 표본 크기(inputs.n)이며 엔진이 계산하는 셀이 아님")


def _check_correlations(set_name, aid, res, req):
    rename = _labels(set_name, req["variables"])
    assert _prefix(set_name, aid) == "correlations#1"
    mapping = _corr_mapping([rename[v] for v in req["variables"]])
    return SpssCheck(part_view(res, rename=rename), mapping, rename=rename, targeted=["correlations#1/correlations#1"])


def _check_ttest_independent(set_name, aid, res, req):
    index = 1 if any(t["id"].startswith("p1_") for t in res["tables"]) else None  # runner 결과는 부분 1
    pre = _prefix(set_name, aid)
    (var,) = req["variables"]
    label = gb.spss_labels(set_name)[var]
    # 이 패키지의 data.sav 는 집단 변수에 표시 형식 소수 자릿수가 없어 범주 이름이 '1', '2' (S1 은 '1.00')
    mapping = [(o, (t[0], [x.removesuffix(".00") for x in t[1]], t[2]))
               for o, t in _independent_mapping(pre, label, tuple(int(v) for v in req["values"]))]
    return SpssCheck(part_view(res, index), mapping, index=index,
                     targeted=[f"{pre}/group_statistics#1", f"{pre}/independent_samples_test#1"])


def _check_regression(set_name, aid, res, req, *, moderation=False):
    pre = _prefix(set_name, aid)
    rename = _labels(set_name)
    if moderation:
        rename = {**rename, **gb.moderation_labels(set_name, aid)}
    view = part_view(res, rename=rename)
    collin, durbin = req["collin"], req["durbin"]
    mapping = _reg_mapping(view, pre, tol=collin, collin=collin, durbin=durbin)
    excluded = []
    if moderation:
        # 1단계(상수 + 평균중심화한 X): 두 열이 직교라 척도화 교차곱의 고유값이 둘 다 1 로 겹친다 (S1 REGRESSION 2
        # 와 같은 경우). 고유벡터가 유일하지 않아 분산 비율이 반올림 오차로 정해진다 (SPSS .5/.5, 우리 1/0).
        # 엔진이 이 셀에 미검증 표시를 직접 붙인다 (test_moderation_tied_eigenvalue_cells_marked).
        cx = gb.moderation_labels(set_name, aid)[f"c_{req['x']}"]
        excluded = [(f"{pre}/collinearity_diagnostics#1", ("1", d), ("분산 비율", term))
                    for d in ("1", "2") for term in ("(상수)", cx)]
        drop = set(excluded)
        mapping = [(o, t) for o, t in mapping if (t[0], tuple(t[1]), tuple(t[2])) not in drop]
    not_targeted = {f"{pre}/variables_entered_removed#1": R_NO_CELLS}
    if f"{pre}/residuals_statistics#1" in _tables_of(set_name, pre):
        not_targeted[f"{pre}/residuals_statistics#1"] = R_RESIDUALS
    targeted = [t for t in _tables_of(set_name, pre) if t not in not_targeted]
    return SpssCheck(view, mapping, rename=rename, targeted=targeted, not_targeted=not_targeted,
                     excluded=excluded, excluded_reason=R_TIED if excluded else "")


BK_SUMMARY = {"r": [["R"]], "r2": [["R 제곱"], ["통계 변경", "R 제곱 변화량"]], "adj_r2": [["조정된 R 제곱"]],
              "f": [["통계 변경", "F 변화량"]], "df1": [["통계 변경", "df1"]], "df2": [["통계 변경", "df2"]],
              "p": [["통계 변경", "유의수준 F 변화량"]]}
BK_ANOVA = {"f": ("회귀분석", ["F"]), "df1": ("회귀분석", ["df"]), "df2": ("잔차", ["df"]), "p": ("회귀분석", ["유의수준"])}
BK_COEF = {"b": COEF_COLS["b"], "se": COEF_COLS["se"], "beta": COEF_COLS["beta"], "t": COEF_COLS["t"],
           "p": COEF_COLS["p"]}


def _check_baron_kenny(set_name, aid, res, req):
    """세 단계 = 신택스의 세 REGRESSION (M~X(+공변량), Y~X(+공변량), Y~X+M(+공변량))."""
    rename = _labels(set_name)
    prefixes = gb.spss_prefixes(set_name, aid)
    assert len(prefixes) == 3
    mapping = []
    for step, pre in enumerate(prefixes, start=1):
        s = str(step)
        for t in res["tables"]:
            if t["id"] != "coefficients":
                continue
            for c in t["cells"]:
                if c["row"][0] != s:
                    continue
                term = "(상수)" if c["row"][1] == CONSTANT else rename.get(c["row"][1], c["row"][1])
                mapping.append((("coefficients", c["row"], c["col"]), (f"{pre}/coefficients#1", ["1", term], BK_COEF[c["col"]])))
        for col, exp_cols in BK_SUMMARY.items():
            for ec in exp_cols:
                mapping.append((("model_summary", [s], col), (f"{pre}/model_summary#1", ["1"], ec)))
        for col, (row, ec) in BK_ANOVA.items():
            mapping.append((("model_summary", [s], col), (f"{pre}/anova#1", ["1", row], ec)))
    # a = 1단계 X 계수, b = 3단계 M 계수 (paths·sobel 표는 제품 경로에서 sobel_from_data 를 합친 결과에만 있음)
    x, m = rename[req["x"]], rename[req["m"]]
    has_sobel = any(t["id"] == "paths" for t in res["tables"])
    for path, pre, term in (("a", prefixes[0], x), ("b", prefixes[2], m)) if has_sobel else ():
        mapping.append((("paths", [path], "estimate"), (f"{pre}/coefficients#1", ["1", term], COEF_COLS["b"])))
        mapping.append((("paths", [path], "se"), (f"{pre}/coefficients#1", ["1", term], COEF_COLS["se"])))
    targeted = [f"{pre}/{t}#1" for pre in prefixes for t in ("model_summary", "anova", "coefficients")]
    excluded = []
    for pre in prefixes:
        excluded.append((f"{pre}/model_summary#1", ("1",), ("표준 추정값 오류",)))
        excluded += [(f"{pre}/anova#1", ("1", r), ("제곱합",)) for r in ("회귀분석", "잔차", "총계")]
        excluded += [(f"{pre}/anova#1", ("1", r), ("평균 제곱",)) for r in ("회귀분석", "잔차")]
        excluded.append((f"{pre}/anova#1", ("1", "총계"), ("df",)))
    not_targeted = {f"{pre}/variables_entered_removed#1": R_NO_CELLS for pre in prefixes}
    # Sobel 셀은 SPSS REGRESSION 출력에 없고 같은 X·M·Y·공변량의 PROCESS 실행(R001 ↔ D001, R002 ↔ D033)의
    # Normal theory test 토큰과 대조한다 (test_sobel_equals_process_normal_theory)
    sobel = frozenset(("sobel", ("indirect",), c) for c in ("effect", "se", "z", "p") if has_sobel)
    return SpssCheck(res, mapping, targeted=targeted, excluded=excluded, excluded_reason=R_BK_NOT_COMPUTED,
                     not_targeted=not_targeted, extra_ours=sobel)


def spss_check(set_name: str, aid: str, res: dict) -> SpssCheck:
    req = normalize_request(gb.analysis(set_name, aid)["request"])
    kind = req["type"]
    if kind == "factor":
        return _check_factor(set_name, aid, res, req)
    if kind == "harman":
        return _check_harman(set_name, aid, res, req)
    if kind == "reliability":
        return _check_reliability(set_name, aid, res, req)
    if kind == "descriptives":
        return _check_descriptives(set_name, aid, res, req)
    if kind == "correlations":
        return _check_correlations(set_name, aid, res, req)
    if kind == "ttest_independent":
        return _check_ttest_independent(set_name, aid, res, req)
    if kind in ("regression", "moderated_regression"):
        return _check_regression(set_name, aid, res, req, moderation=kind == "moderated_regression")
    if kind == "baron_kenny":
        return _check_baron_kenny(set_name, aid, res, req)
    raise AssertionError(kind)


def ours_addresses(check: SpssCheck) -> frozenset:
    """mapping 의 우리 쪽 주소 → 원래 결과의 주소 (부분 접두어, 이름 되돌림)."""
    inverse = {v: k for k, v in check.rename.items()}
    prefix = "" if check.index is None else f"p{check.index}_"
    out = {(prefix + o[0], tuple(inverse.get(x, x) for x in o[1]), o[2]) for o, _t in check.mapping}
    return frozenset(out | {(prefix + t, r, c) for t, r, c in check.extra_ours})


SPSS_IDS = [("s3", a) for a in ("C01", "C02", "C03", "C04", "C05", "C07", "C08", "C09", "C10", "C11")] + \
           [("s4", a) for a in ("R001", "R002", "R003", "R004", "R005", "R006")]
# 분석별 대조 셀 수 (mapping 쌍 수) — 대조 범위가 줄지 않았는지 확인
SPSS_COMPARED = {
    ("s3", "C01"): 4, ("s3", "C02"): 501, ("s3", "C03"): 18, ("s3", "C04"): 54, ("s3", "C05"): 102,
    ("s3", "C07"): 24, ("s3", "C08"): 162, ("s3", "C09"): 175, ("s3", "C10"): 175, ("s3", "C11"): 175,
    ("s4", "R001"): 72, ("s4", "R002"): 102, ("s4", "R003"): 69, ("s4", "R004"): 69, ("s4", "R005"): 69,
    ("s4", "R006"): 4,
}


def _assert_spss(set_name, aid, res) -> SpssCheck:
    expected = load_expected(set_name)
    check = spss_check(set_name, aid, res)
    assert_golden(check.view, check.mapping, expected)
    uncovered = uncovered_expected(expected, check.targeted, check.mapping)
    assert sorted(uncovered) == sorted(check.excluded), sorted(set(uncovered) ^ set(check.excluded))[:10]
    # 이 분석의 모든 기대 표가 대상이거나 이유와 함께 대상 밖
    all_tables = {t["id"] for t in gb.spss_tables(set_name, aid)}
    assert all_tables == set(check.targeted) | set(check.not_targeted), all_tables ^ (set(check.targeted) | set(check.not_targeted))
    assert not (set(check.targeted) & set(check.not_targeted))
    return check


@pytest.mark.parametrize("set_name, aid", SPSS_IDS, ids=[f"{s}_{a}" for s, a in SPSS_IDS])
def test_spss_full_chain(set_name, aid):
    res = gb.result(set_name, aid)
    assert_valid_result(res)
    assert res["status"] == "ok", res["messages"]
    assert res["inputs"]["sample_hash"] == golden_sample("s1").sample_hash
    check = _assert_spss(set_name, aid, res)
    assert len(check.mapping) == SPSS_COMPARED[(set_name, aid)]
    if gb.analysis(set_name, aid)["request"]["type"] == "factor":
        names = gb.analysis(set_name, aid)["request"]["items"]
        order_table = f"{_prefix(set_name, aid)}/rotated_factor_matrix#1"
        labels = gb.spss_labels(set_name)
        assert [labels[n] for n in _sort_order(res, names)] == _row_order(load_expected(set_name), order_table)
    check_verification(res, ours_addresses(check))


@pytest.mark.parametrize("aid", ["C09", "C10", "C11"])
def test_moderation_tied_eigenvalue_cells_marked(aid):
    """제외한 겹친 고유값 셀 = 엔진이 셀 단위 미검증 표시를 붙인 셀 (그 밖의 회귀 셀에는 표시 없음)."""
    res = gb.result("s3", aid)
    req = normalize_request(gb.analysis("s3", aid)["request"])
    marked = {a for a in marked_cells(res) if a[0] == "collinearity_diagnostics"}
    x = f"c_{req['x']}"
    assert marked == {("collinearity_diagnostics", ("1", d, t), "variance_proportion")
                      for d in ("1", "2") for t in ("(constant)", x)}


def engine_spss(set_name: str, aid: str) -> dict:
    """엔진 직접 호출 (runner 없이): 원자료와 .sps 정의 척도 점수(golden_data), 집단은 배열에서 직접 고름.

    runner 와 같은 옵션을 쓴다: 문항 분석은 7점 척도로 뒤집기, 요인분석은 주성분·베리맥스·ITERATE(25),
    조절 회귀는 (집단 안) 평균중심화와 곱항 c_x×c_w 를 여기서 직접 만든다.
    """
    from statcore.descriptives import correlations, descriptives
    from statcore.factor import efa, harman_single_factor
    from statcore.group_tests import independent_t
    from statcore.mediation_regression import baron_kenny
    from statcore.regression import hierarchical_regression
    from statcore.reliability import cronbach_alpha

    a = gb.analysis(set_name, aid)
    req = normalize_request(a["request"])
    data = golden_raw("s1")
    data.update(golden_scores("s1"))
    group = a.get("group")
    ctx_group = None
    if group is not None:
        keep = data[group["variable"]] == group["value"]
        data = {k: v[keep] for k, v in data.items()}
        ctx_group = {"var": group["variable"], "value": float(group["value"])}
    n = next(iter(data.values())).shape[0]
    ctx = make_context(n, group=ctx_group)
    kind = req["type"]
    if kind in ("factor", "harman", "reliability"):
        items = {i: data[i] for i in req["items"]}
        scale = {"reverse": list(req["reverse"]), "scale_min": 1, "scale_max": 7}
        if kind == "factor":
            return efa(ctx, items, rotation="varimax", max_iter=25, min_eigenvalue=req["mineigen"], **scale)
        if kind == "harman":
            return harman_single_factor(ctx, items, **scale)
        return cronbach_alpha(ctx, items, **scale)
    if kind == "descriptives":
        return descriptives(ctx, {v: data[v] for v in req["variables"]})
    if kind == "correlations":
        return correlations(ctx, {v: data[v] for v in req["variables"]})
    if kind == "ttest_independent":
        (var,) = req["variables"]
        a_, b_ = (int(v) for v in req["values"])
        return independent_t(ctx, data[var], data[req["group"]], a_, b_)
    if kind == "regression":
        return hierarchical_regression(ctx, data[req["dv"]], req["dv"],
                                       [{v: data[v] for v in blk} for blk in req["blocks"]])
    if kind == "moderated_regression":
        x, w = data[req["x"]], data[req["w"]]
        cx, cw = x - x.sum() / n, w - w.sum() / n
        xn, wn = f"c_{req['x']}", f"c_{req['w']}"
        return hierarchical_regression(ctx, data[req["dv"]], req["dv"],
                                       [{xn: cx}, {wn: cw}, {f"{xn}×{wn}": cx * cw}])
    if kind == "baron_kenny":
        cov = {c: data[c] for c in req["cov"]}
        return baron_kenny(ctx, data[req["x"]], data[req["m"]], data[req["y"]], (req["x"], req["m"], req["y"]),
                           covariates=cov)
    raise AssertionError(kind)


@pytest.mark.parametrize("set_name, aid", SPSS_IDS, ids=[f"{s}_{a}" for s, a in SPSS_IDS])
def test_spss_engine_level(set_name, aid):
    """엔진 직접 호출도 같은 SPSS 셀과 맞고, 대조한 셀 값이 제품 경로 결과와 같다."""
    res = engine_spss(set_name, aid)
    assert_valid_result(res)
    assert res["status"] == "ok", res["messages"]
    check = _assert_spss(set_name, aid, res)
    full = gb.result(set_name, aid)
    full_check = spss_check(set_name, aid, full)
    ours_full = {(t[0], tuple(t[1]), tuple(t[2])): get_cell(full_check.view, *o) for o, t in full_check.mapping}
    ours_eng = {(t[0], tuple(t[1]), tuple(t[2])): get_cell(check.view, *o) for o, t in check.mapping}
    assert ours_eng == {k: v for k, v in ours_full.items() if k in ours_eng}


def test_spss_group_selection_n():
    """집단 선택 실행(C10·C11, R004·R005)의 사례 수 = SPSS 의 총 자유도 + 1."""
    for set_name, aid, value in (("s3", "C10", 1), ("s3", "C11", 2), ("s4", "R004", 1), ("s4", "R005", 2)):
        res = gb.result(set_name, aid)
        assert res["inputs"]["group"] == {"var": "gender", "value": float(value)}
        pre = _prefix(set_name, aid)
        total_df = next(c["value"] for t in gb.spss_tables(set_name, aid) if t["id"] == f"{pre}/anova#1"
                        for c in t["cells"] if c["row"][1] == "총계" and c["col"] == ["df"])
        assert res["inputs"]["n"] == total_df + 1


# ---------------------------------------------------------------------------
# 대응표본 t, CI(.9): 엔진 미지원 — SPSS 출력은 기록만 하고 미검증으로 남긴다
# ---------------------------------------------------------------------------
PAIRED_90_TABLES = ("t_test#1/paired_samples_statistics#1", "t_test#1/paired_samples_correlations#1",
                    "t_test#1/paired_samples_test#1")
PAIRED_90_CELLS = 19  # SPSS 가 출력한 수치 셀 수 (통계 8 + 상관 3 + 검정 8)


def test_paired_ci90_unsupported_and_recorded():
    res = gb.result("s3", "C06")
    assert_valid_result(res)
    assert res["status"] == "error"
    err = next(m for m in res["messages"] if m["level"] == "error")
    assert err["code"] == "unsupported_option" and err["detail"]["option"] == "ci" and err["detail"]["value"] == 0.9
    assert res["verification"]["status"] == "unverified"
    tables = gb.spss_tables("s3", "C06")
    assert tuple(t["id"] for t in tables) == PAIRED_90_TABLES
    assert sum(len(t["cells"]) for t in tables) == PAIRED_90_CELLS
    test_cols = {tuple(c["col"]) for c in tables[2]["cells"]}
    assert ("대응 차이", "차이의 90% 신뢰구간", "하한") in test_cols


def test_paired_ci90_other_cells_match_ci95_request():
    """보고용: 같은 쌍을 CI(.95) 로 요청하면 신뢰구간 두 셀 밖의 17셀이 CI(.9) 출력과 같다 (미검증 유지)."""
    a, b = gb.analysis("s3", "C06")["request"]["pairs"][0]
    from runner import execute
    res = execute(golden_sample("s1"), gb.scores("s3"), {"id": "C06b", "request": {"type": "ttest_paired",
                                                                                    "pairs": [[a, b]]}})
    assert res["status"] == "ok"
    la, lb = gb.spss_labels("s3")[a], gb.spss_labels("s3")[b]
    ps, pc, pt = PAIRED_90_TABLES
    mapping = [(("paired_statistics", [o], col), (ps, ["쌍 1", n], ec))
               for o, n in (("a", la), ("b", lb)) for col, ec in GROUP_STAT_COLS.items()]
    mapping += [(("paired_correlation", ["a", "b"], c), (pc, ["쌍 1", f"{la} & {lb}"], ec))
                for c, ec in (("n", ["N"]), ("r", ["상관"]), ("p", ["유의수준"]))]
    mapping += [(("paired_test", ["difference"], col), (pt, ["쌍 1", f"{la} - {lb}"], ec))
                for col, ec in PAIRED_TEST_COLS.items() if col not in ("ci_low", "ci_high")]
    expected = load_expected("s3")
    assert_golden(part_view(res, 1), mapping, expected)
    assert len(uncovered_expected(expected, PAIRED_90_TABLES, mapping)) == 2  # 90% 신뢰구간 두 셀만 남음


# ---------------------------------------------------------------------------
# Harman: SPSS 가 출력한 FACTORS(1) NOROTATE 표 전체 = 요인 1개 주성분 (보고용 대조, 등록부와 무관)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("set_name, aid", [("s3", "C01"), ("s4", "R006")])
def test_harman_spss_output_equals_one_factor_pca(set_name, aid):
    from runner import execute
    req = gb.analysis(set_name, aid)["request"]
    res = execute(golden_sample("s1"), gb.scores(set_name),
                  {"id": "h1", "request": {"type": "factor", "items": req["items"], "reverse": req["reverse"],
                                           "factors": 1}})
    assert res["status"] == "ok"
    check = _check_factor(set_name, aid, res, normalize_request({**req, "type": "factor", "factors": 1}), k=1)
    expected = load_expected(set_name)
    assert_golden(check.view, check.mapping, expected)
    present = [t for t in _tables_of(set_name, _prefix(set_name, aid))]
    assert uncovered_expected(expected, present, check.mapping) == []
    assert len(check.mapping) == 4 + 2 * 25 + 3 * 25 + 3 + 25
    # Harman 의 '고유값 1 초과 성분 수' = SPSS 초기 고유값에서 다시 센 값
    tv = f"{_prefix(set_name, aid)}/total_variance_explained#1"
    above = sum(1 for c in next(t for t in expected["tables"] if t["id"] == tv)["cells"]
                if c["col"] == ["초기 고유값", "총계"] and c["value"] > 1.0)
    assert get_cell(gb.result(set_name, aid), "harman", ["first_factor"], "n_eigenvalue_above_1") == above


# ---------------------------------------------------------------------------
# Sobel (R001·R002) ↔ PROCESS Normal theory test (D001·D033: 같은 X, M, Y, 공변량)
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("bk, proc", [("R001", "D001"), ("R002", "D033")])
def test_sobel_equals_process_normal_theory(bk, proc):
    res = gb.result("s4", bk)
    run = gb.process_run("s4", proc)
    req, preq = gb.analysis("s4", bk)["request"], gb.analysis("s4", proc)["request"]
    assert (req["x"], [req["m"]], req["y"], req.get("cov", [])) == (preq["x"], preq["m"], preq["y"], preq.get("cov", []))
    block = next(b for b in run["blocks"] if b["heading"] == "Normal theory test for indirect effect(s):")
    (row,) = block["rows"]
    for col, ours in (("Effect", "effect"), ("se", "se"), ("Z", "z"), ("p", "p")):
        assert process_token(get_cell(res, "sobel", ["indirect"], ours)) == row["text"][block["header"].index(col)]


# ---------------------------------------------------------------------------
# PROCESS
# ---------------------------------------------------------------------------
PROCESS_KEYS = [(s, a) for s in SETS for a in gb.ids(s, "process")]
_PIDS = [f"{s}_{a}" for s, a in PROCESS_KEYS]
# 실행별 비교 토큰 수 (부트스트랩 열 제외)
PROCESS_COMPARED = {
    ("s3", "C12"): 214, ("s3", "C13"): 74, **{("s3", f"B{k:02d}"): 84 for k in range(1, 21)},
    ("s4", "D001"): 80, ("s4", "D002"): 112, ("s4", "D003"): 110, ("s4", "D004"): 214, ("s4", "D005"): 214,
    ("s4", "D006"): 36, ("s4", "D007"): 57, ("s4", "D008"): 130, ("s4", "D009"): 60, ("s4", "D010"): 104,
    ("s4", "D011"): 76, ("s4", "D012"): 74, ("s4", "D013"): 72, ("s4", "D014"): 96, ("s4", "D015"): 127,
    ("s4", "D016"): 97, ("s4", "D017"): 140, ("s4", "D018"): 95, ("s4", "D019"): 72, ("s4", "D020"): 96,
    ("s4", "D021"): 121, ("s4", "D022"): 91, ("s4", "D023"): 111, ("s4", "D024"): 89, ("s4", "D025"): 137,
    ("s4", "D026"): 108, ("s4", "D027"): 113, ("s4", "D028"): 109, ("s4", "D029"): 189, ("s4", "D030"): 155,
    ("s4", "D031"): 261, ("s4", "D032"): 188, ("s4", "D033"): 116, ("s4", "D034"): 136, ("s4", "D035"): 134,
    ("s4", "D036"): 220, ("s4", "D037"): 220, ("s4", "D038"): 42, ("s4", "D039"): 63, ("s4", "D040"): 136,
    ("s4", "D041"): 66, ("s4", "D042"): 116, ("s4", "D043"): 88, ("s4", "D044"): 86, ("s4", "D045"): 84,
    ("s4", "D046"): 108, ("s4", "D047"): 139, ("s4", "D048"): 109, ("s4", "D049"): 152, ("s4", "D050"): 107,
    ("s4", "D051"): 84, ("s4", "D052"): 108, ("s4", "D053"): 133, ("s4", "D054"): 103, ("s4", "D055"): 123,
    ("s4", "D056"): 101, ("s4", "D057"): 149, ("s4", "D058"): 120, ("s4", "D059"): 131, ("s4", "D060"): 127,
    ("s4", "D061"): 207, ("s4", "D062"): 173, ("s4", "D063"): 279, ("s4", "D064"): 206,
}
# LLCI/ULCI 넷째 자리 ±1 (승인 예외) 개수 — S3·S4 에서는 0
PROCESS_CI_PM1: dict = {}
# PROCESS 의 'mean centered' NOTE 는 W, X, M 순서로 적고 우리 options.centered 는 W, M, X 순서 — 집합으로 대조.
# (이름 목록의 순서일 뿐 수치와 무관; 보고서에 기록)


def process_compared(res: dict, run: dict) -> frozenset:
    cells = set()
    for block in run["blocks"]:
        for _i, table, row, colmap in block_targets(res, block):
            cells |= {(table, tuple(row), colmap[c]) for c in block["header"] if c not in BOOT_COLS}
    return frozenset(cells)


def _assert_process(key, res, run) -> None:
    assert res["status"] == "ok", res["messages"]
    assert_valid_result(res)
    assert res["analysis"] == f"process.model{run['model']}"
    assert res["inputs"]["n"] == run["n"]
    stats = compare_run(res, run)
    assert stats.unmapped == [], stats.unmapped
    assert stats.mismatches == [], "\n".join(map(str, stats.mismatches))
    assert len(stats.ci_pm1) == PROCESS_CI_PM1.get(key, 0), stats.ci_pm1
    assert stats.exact + len(stats.ci_pm1) == stats.compared == PROCESS_COMPARED[key]
    total = sum(len(r["text"]) for b in run["blocks"] for r in b["rows"])
    boot = sum(1 for b in run["blocks"] for r in b["rows"] for c in b["header"] if c in BOOT_COLS)
    assert stats.boot_skipped == boot and stats.compared + boot == total
    # 중심화한 변수 (center=2: 이분·다범주 W 는 중심화하지 않음), 곱항 정의
    assert sorted(res["options"]["centered"]) == sorted(centered_from_notes(run))
    ours = []
    for eq, terms in res["options"]["product_terms"].items():
        name = res["options"]["y"] if eq == "y" else res["options"]["m"][int(eq[1:]) - 1]
        for term, names in terms.items():
            ours.append({"section": f"OUTCOME VARIABLE: {name}", "term": term, "definition": " x ".join(names)})
    key_ = lambda d: (d["section"], d["term"])
    assert sorted(ours, key=key_) == sorted(run["product_terms"], key=key_)
    # 출력 규칙: 조절된 식마다 '초점 예측변수 조건부 효과' 블록 수 = p < .10 인 상호작용 수 (상호작용이 둘 이상인 식)
    for eq in ("y", "m2"):
        printed = printed_focal_tables(res, eq)
        if len(get_rows(res, f"eq_{eq}_interactions")) < 2:
            continue
        name = res["options"]["y"] if eq == "y" else res["options"]["m"][1]
        blocks = [b for b in run["blocks"] if b["section"] == f"OUTCOME VARIABLE: {name}"
                  and b["heading"] == "Conditional effects of the focal predictor at values of the moderator(s):"]
        assert len(blocks) == len(printed), (key, eq)


def get_rows(res, table_id):
    return [c["row"] for t in res["tables"] if t["id"] == table_id for c in t["cells"] if c["col"] == "p"]


@pytest.mark.parametrize("key", PROCESS_KEYS, ids=_PIDS)
def test_process_full_chain(key):
    res = gb.result(*key)
    run = gb.process_run(*key)
    _assert_process(key, res, run)
    req = normalize_request(gb.analysis(*key)["request"])
    assert res["inputs"]["seed"] == req["seed"]
    check_verification(res, process_compared(res, run))


def test_compared_elsewhere_tables_were_compared_here():
    """tests/test_runner_golden.COMPARED_ELSEWHERE: S2 실행 2 에서 출력되지 않은 표를 S4 D004 가 대조했다."""
    from test_runner_golden import COMPARED_ELSEWHERE

    for tables, (set_name, aid) in COMPARED_ELSEWHERE.values():
        res = gb.result(set_name, aid)
        compared = process_compared(res, gb.process_run(set_name, aid))
        for t in tables:
            numeric = {(t, tuple(c["row"]), c["col"]) for tt in res["tables"] if tt["id"] == t
                       for c in tt["cells"] if c["value"] is not None}
            assert numeric and numeric <= compared, t


def engine_process(set_name: str, aid: str, boot: bool = False) -> dict:
    """엔진 직접 호출: 원자료 + .sps 정의 척도 점수(golden_data), 집단은 배열에서 직접 고름."""
    run = gb.process_run(set_name, aid)
    kwargs = parse_command(run["command"])
    data = golden_raw("s1")
    data.update(golden_scores("s1"))
    group = gb.analysis(set_name, aid).get("group")
    ctx_group = None
    if group is not None:
        keep = data[group["variable"]] == group["value"]
        data = {k: v[keep] for k, v in data.items()}
        ctx_group = {"var": group["variable"], "value": float(group["value"])}
    n = next(iter(data.values())).shape[0]
    if boot:
        req = normalize_request(gb.analysis(set_name, aid)["request"])
        kwargs.update(boot=req["boot"], seed=req["seed"])
    return process_model(make_context(n, group=ctx_group, seed=kwargs.get("seed")), data, **kwargs)


@pytest.mark.parametrize("key", PROCESS_KEYS, ids=_PIDS)
def test_process_engine_level(key):
    res = engine_process(*key)
    _assert_process(key, res, gb.process_run(*key))
    # 점추정 표는 제품 경로 결과와 같은 값 (부트스트랩 표 제외)
    full = gb.result(*key)
    boot = {"indirect_boot", "index_modmed_boot", "contrasts_boot", "standardized_boot", "bootstrap"}
    cells = lambda r: {(t["id"], tuple(c["row"]), c["col"]): c["value"]
                       for t in r["tables"] if t["id"] not in boot for c in t["cells"]}
    assert cells(res) == cells(full)


BOOT_KEYS = [k for k in PROCESS_KEYS if any(b.get("bootstrap") for b in gb.process_run(*k)["blocks"])]


def _boot_ratios(res, run) -> list[tuple]:
    out = []
    for block in run["blocks"]:
        if not block.get("bootstrap"):
            continue
        for i, table, row, colmap in boot_targets(res, block):
            values = block["rows"][i]["values"]
            se_p = values[block["header"].index("BootSE")]
            for col, ours_col in colmap.items():
                ours = get_cell(res, table, row, ours_col)
                theirs = values[block["header"].index(col)]
                bound = (SE_REL if col == "BootSE" else CI_REL) * se_p + ABS
                out.append((block["heading"], table, tuple(row), col, ours, theirs, abs(ours - theirs) / bound))
    return out


@pytest.mark.parametrize("key", BOOT_KEYS, ids=[f"{s}_{a}" for s, a in BOOT_KEYS])
def test_process_bootstrap_monte_carlo_bounds(key):
    """부트스트랩 열은 몬테카를로 한계로만 본다 (같은 seed 라도 난수 생성기가 달라 같은 값이 아님)."""
    res = gb.result(*key)
    run = gb.process_run(*key)
    rows = _boot_ratios(res, run)
    tokens = sum(1 for b in run["blocks"] if b.get("bootstrap") for _r in b["rows"] for c in b["header"]
                 if c in BOOT_COLMAP)
    assert len(rows) == tokens > 0
    over = [r for r in rows if r[-1] > 1.0]
    assert over == [], "\n".join(map(str, over))
    # 부트스트랩 표시는 검증 등록과 무관하게 남는다 (통계적 일치만 확인)
    if res["verification"]["status"] == "verified":
        tables = {t["id"]: t for t in res["tables"]}
        for t in ("indirect_boot", "index_modmed_boot", "contrasts_boot", "standardized_boot"):
            if t in tables:
                assert tables[t]["verification"]["status"] == "unverified"


# ---------------------------------------------------------------------------
# B01–B20: PROCESS 시드 20개와 우리 시드 200개의 부트스트랩 분포 (T-51 3항)
# ---------------------------------------------------------------------------
B_IDS = [f"B{k:02d}" for k in range(1, 21)]
OUR_SEEDS = 200
BOOT_PROJECT_SEED = 20261129
# 백분위 정의 (1부터 센 순서통계량 번호; B = 5000, α = .05 → Bα/2 = 125, B(1 − α/2) = 4875)
PERCENTILE_DEFS = {
    "엔진: lo ⌊Bα/2⌋=125, hi ⌊B(1−α/2)⌋+1=4876": (125, 4876),
    "lo ⌊Bα/2⌋=125, hi ⌊B(1−α/2)⌋=4875": (125, 4875),
    "lo ⌊Bα/2⌋+1=126, hi ⌊B(1−α/2)⌋+1=4876": (126, 4876),
    "lo 126, hi 4875": (126, 4875),
}


def our_seed(k: int) -> int:
    """우리 k 번째 시드 (요청의 seed 범위 1 ~ 2³¹−1 안)."""
    return derive_seed(BOOT_PROJECT_SEED, "t51-b", k) % (2**31 - 1) + 1


def _b_matrix():
    data = golden_raw("s1")
    data.update(golden_scores("s1"))
    roles = {"Y": "yv", "X": "xa", "M1": "med"}
    matrix, spec, _c = prepare(4, roles, data, ("xb", "xc"), center=0, mcw=0, moments=0, total=0)
    return matrix, spec


@pytest.fixture(scope="module")
def boot_study():
    """PROCESS B01–B20 값과 우리 200개 시드의 (BootSE, 순서통계량) — 간접효과·완전 표준화 간접효과."""
    process = {q: [] for q in ("ind", "std")}
    for aid in B_IDS:
        run = gb.process_run("s3", aid)
        for block in run["blocks"]:
            if block["heading"] == "Indirect effect(s) of X on Y:":
                q = "ind"
            elif block["heading"] == "Completely standardized indirect effect(s) of X on Y:":
                q = "std"
            else:
                continue
            (row,) = block["rows"]
            process[q].append([row["values"][block["header"].index(c)] for c in ("BootSE", "BootLLCI", "BootULCI")])
    matrix, spec = _b_matrix()
    ours = {q: {name: [] for name in PERCENTILE_DEFS} for q in ("ind", "std")}
    for k in range(OUR_SEEDS):
        seed = our_seed(k)
        out = pb.run_bootstrap(matrix, spec, boot=5000, seed=seed, stand=True, contrast_pairs=[])
        for j, q in enumerate(("ind", "std")):
            v = out.estimates[:, j]
            s = np.sort(v)
            se = float(np.std(v, ddof=1))
            for name, (lo, hi) in PERCENTILE_DEFS.items():
                ours[q][name].append([se, float(s[lo - 1]), float(s[hi - 1])])
    return {q: np.array(v) for q, v in process.items()}, {q: {n: np.array(a) for n, a in d.items()} for q, d in ours.items()}


def _z(p: np.ndarray, o: np.ndarray) -> float:
    return float((p.mean() - o.mean()) / math.sqrt(p.var(ddof=1) / p.size + o.var(ddof=1) / o.size))


def test_bootstrap_engine_definition_equals_runner(boot_study):
    """연구에 쓴 직접 재추출(prepare + run_bootstrap, 엔진 정의) = 제품 경로 결과 (같은 seed)."""
    from runner import execute
    req = dict(gb.analysis("s3", "B01")["request"])
    seed = our_seed(0)
    res = execute(golden_sample("s1"), gb.scores("s3"), {"id": "b", "request": {**req, "seed": seed}})
    _process_vals, ours = boot_study
    name = next(iter(PERCENTILE_DEFS))
    for q, table, row in (("ind", "indirect_boot", ["ind1"]), ("std", "standardized_boot", ["indirect", "ind1"])):
        got = [get_cell(res, table, row, c) for c in ("boot_se", "boot_llci", "boot_ulci")]
        assert got == list(ours[q][name][0])


def test_bootstrap_seed_distribution_report(boot_study):
    """PROCESS 20 시드 vs 우리 200 시드: 평균, SD, 두 표본 z, 차이(BootSE 단위). 정의별로 보고 (-s).

    단언: 엔진 정의의 |z| < 4 (같은 분포라면 거의 확실히 성립). 백분위 정의 판정은 보고만 한다.
    """
    process, ours = boot_study
    lines = ["수량  열        정의                                      PROCESS 평균(SD)        우리 평균(SD)          z      차이/BootSE"]
    zs = {}
    for q in ("ind", "std"):
        se_mean = process[q][:, 0].mean()
        for j, col in enumerate(("BootSE", "BootLLCI", "BootULCI")):
            for name, arr in ours[q].items():
                if col == "BootSE" and name != next(iter(PERCENTILE_DEFS)):
                    continue
                p, o = process[q][:, j], arr[:, j]
                z = _z(p, o)
                zs[(q, col, name)] = z
                lines.append(f"{q:4s}  {col:8s}  {name:40s}  {p.mean():.5f} ({p.std(ddof=1):.5f})  "
                             f"{o.mean():.5f} ({o.std(ddof=1):.5f})  {z:+6.2f}  {(p.mean() - o.mean()) / se_mean:+.4f}")
    print("\n" + "\n".join(lines))
    engine = next(iter(PERCENTILE_DEFS))
    assert all(abs(z) < 4 for (q, col, name), z in zs.items() if name == engine), zs


# ---------------------------------------------------------------------------
# 검증 표시 (tests/test_runner_golden.check_verification 과 같은 규칙, 갈래 단위 합집합은 test_verified)
# ---------------------------------------------------------------------------
def marked_cells(result: dict) -> set:
    return {(t["id"], tuple(c["row"]), c["col"]) for t in result["tables"] for c in t["cells"]
            if "verification" in t or "verification" in c}


def check_verification(result: dict, compared: frozenset) -> None:
    """verified 이고, 대조한 셀은 표시가 없고, 표시 없는 수치 셀은 대조한 셀 (부트스트랩 표 제외)."""
    v = result["verification"]
    assert v["level"] == v["status"] == "verified", v
    cells = {(t["id"], tuple(c["row"]), c["col"]): c for t in result["tables"] for c in t["cells"]}
    assert compared <= set(cells), sorted(compared - set(cells))[:5]
    marked = marked_cells(result)
    assert not (marked & compared), sorted(marked & compared)[:5]
    unmarked = {a for a, c in cells.items() if c["value"] is not None and a not in marked}
    assert unmarked <= compared, sorted(unmarked - compared)[:10]
