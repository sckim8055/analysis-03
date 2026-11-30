"""T-43 (1): 범주 수·표 크기 한도 — 엔진(statcore)이 배열을 만들기 전에, runner·서버가 큐에 넣기 전에 거부하고,
reporting 은 큰 표를 렌더링하지 않는다. 보안 검토의 실험(서로 다른 코드 1000 × 1000 인 교차표로 워커가 메모리 부족으로
죽음)을 작은 규모로 되풀이한다 (tracemalloc 로 최대 메모리를 잰다).
"""

from __future__ import annotations

import time
import tracemalloc

import numpy as np
import pytest

import statcore
from reporting.table import MAX_RENDER_CELLS, ColumnSpec, TableSpec, TableTooLarge, render
from statcore import limits
from statcore.context import make_context
from statcore.crosstabs import crosstab
from statcore.descriptives import frequencies
from statcore.group_tests import independent_t, oneway_anova
from statcore.result import ResultBuilder
from golden_runner import assert_valid_result


def _ctx(n: int) -> dict:
    return make_context(n, sample_hash="0" * 64)


def _error_code(res: dict) -> tuple[str, dict]:
    assert res["status"] == "error" and res["tables"] == []
    assert_valid_result(res)
    errors = [m for m in res["messages"] if m["level"] == "error"]
    assert len(errors) == 1
    return errors[0]["code"], errors[0]["detail"]


def test_reviewer_experiment_crosstab_1000_codes_refused_before_allocation():
    """보안 검토 ct.py: x = 0..n-1, y = 거꾸로 (서로 다른 코드 n 개씩). n=1000 이 워커를 죽였다."""
    n = 1000
    x = np.arange(n, dtype=float)
    y = x[::-1].copy()
    tracemalloc.start()
    t = time.perf_counter()
    res = crosstab(_ctx(n), x, y, "a", "b")
    elapsed = time.perf_counter() - t
    _cur, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    code, detail = _error_code(res)
    assert code == limits.TOO_MANY_CATEGORIES
    assert detail["variable"] == "a" and detail["distinct"] == 1000 and detail["max"] == 50
    assert "'a'" in detail["message"] and "1000개" in detail["message"]
    assert peak < 5 * 1024 * 1024, peak  # 1000×1000 표(셀 500 만 개)를 만들지 않음
    assert elapsed < 2.0


@pytest.mark.parametrize("k,ok", [(50, True), (51, False)])
def test_crosstab_category_boundary(k, ok):
    n = 2 * k
    x = np.repeat(np.arange(1, k + 1, dtype=float), 2)
    y = np.tile(np.array([1.0, 2.0]), k)
    res = crosstab(_ctx(n), x, y, "row", "col")
    if ok:
        assert res["status"] == "ok"
    else:
        code, detail = _error_code(res)
        assert code == "too_many_categories" and detail["distinct"] == 51


def test_crosstab_cells_limit_and_non_integer_first(monkeypatch):
    monkeypatch.setattr(limits, "MAX_CROSSTAB_CELLS", 9)
    x = np.array([1, 2, 3, 4] * 3, dtype=float)
    y = np.array([1, 2, 3] * 4, dtype=float)
    code, detail = _error_code(crosstab(_ctx(12), x, y, "r", "c"))
    assert code == "too_many_cells" and detail["cells"] == 12 and detail["max"] == 9
    # 연속 변수는 범주 수가 아니라 정수가 아닌 코드로 알린다 (예전과 같음)
    z = np.linspace(0.5, 100.5, 12)
    code, _ = _error_code(crosstab(_ctx(12), x, z, "r", "z"))
    assert code == "non_integer_code"


@pytest.mark.parametrize("k,ok", [(200, True), (201, False)])
def test_frequencies_boundary(k, ok):
    res = frequencies(_ctx(k), "v", np.arange(k, dtype=float))
    if ok:
        assert res["status"] == "ok"
    else:
        code, detail = _error_code(res)
        assert code == "too_many_categories" and detail["distinct"] == 201 and detail["max"] == 200


@pytest.mark.parametrize("k,ok", [(4, True), (5, False)])
def test_anova_group_boundary(monkeypatch, k, ok):
    # 집단 50 개의 일원분산분석은 Games-Howell 사후검정(스튜던트화 범위 분포)이 쌍 2450 개라 약 200 초 걸린다
    # (T-43 보고서 참고). 경계 검사는 한도를 4 로 낮춰 같은 코드 경로로 한다.
    monkeypatch.setattr(limits, "MAX_ANOVA_GROUPS", 4)
    g = np.repeat(np.arange(1, k + 1, dtype=float), 3)
    y = np.sin(np.arange(g.shape[0], dtype=float))
    res = oneway_anova(_ctx(g.shape[0]), y, g)
    if ok:
        assert res["status"] == "ok"
    else:
        code, detail = _error_code(res)
        assert code == "too_many_groups" and detail["distinct"] == 5 and detail["max"] == 4


def test_group_factor_limit_in_t_test():
    g = np.arange(300, dtype=float)
    code, detail = _error_code(independent_t(_ctx(300), np.ones(300), g, 1, 2))
    assert code == "too_many_groups" and detail["distinct"] == 300 and detail["max"] == 200


def test_limits_exposed_values():
    assert limits.as_dict() == {"crosstab_categories": 50, "crosstab_cells": 2500, "frequency_categories": 200,
                                "group_categories": 200, "anova_groups": 20}
    assert MAX_RENDER_CELLS == 20_000


# ---------------------------------------------------------------------------
# runner: 엔진을 부르기 전에
# ---------------------------------------------------------------------------


def _sample(cols: dict, roles: dict | None = None):
    import dataprep

    roles = roles or {}
    ds = dataprep.Dataset(cols, codebook={k: {"role": roles.get(k, "demographic")} for k in cols})
    snap = dataprep.apply(ds, [])
    sample = dataprep.AnalysisSample.confirm(snap)
    assert sample.ok, sample.offenses
    return sample


def test_runner_rejects_before_calling_engine(monkeypatch):
    import sys

    import runner

    ex = sys.modules["runner.execute"]

    n = 400
    sample = _sample({"a": [float(i) for i in range(n)], "b": [float(i % 7) for i in range(n)],
                      "y": [float(i % 5) for i in range(n)]}, {"y": "other"})

    def boom(*a, **k):
        raise AssertionError("엔진을 부르면 안 됨")

    monkeypatch.setattr(ex, "crosstab", boom)
    monkeypatch.setattr(ex, "frequencies", boom)
    res = runner.execute(sample, [], {"id": "c", "request": {"type": "crosstabs", "rows": ["a"], "columns": ["b"]}})
    code, detail = _error_code(res)
    assert code == "too_many_categories" and detail["variable"] == "a" and detail["distinct"] == 400
    res = runner.execute(sample, [], {"id": "f", "request": {"type": "frequencies", "variables": ["b", "a"]}})
    code, detail = _error_code(res)
    assert code == "too_many_categories" and detail["variable"] == "a"
    monkeypatch.setattr(ex, "oneway_anova", boom)
    res = runner.execute(sample, [], {"id": "o", "request": {"type": "oneway", "variables": ["y"], "factor": "a"}})
    code, detail = _error_code(res)
    assert code == "too_many_groups" and detail["distinct"] == 400


def test_runner_check_request_used_by_server():
    from runner.limits import check_request
    from runner.resolve import RunnerError

    sample = _sample({"a": [float(i) for i in range(100)], "b": [float(i % 2) for i in range(100)]})
    with pytest.raises(RunnerError) as e:
        check_request(sample, [], {"request": {"type": "crosstabs", "rows": ["a"], "columns": ["b"]}, "group": None})
    assert e.value.code == "too_many_categories" and e.value.detail["distinct"] == 100
    # 한도 안이면 아무 일도 없음
    check_request(sample, [], {"request": {"type": "frequencies", "variables": ["a", "b"]}, "group": None})


# ---------------------------------------------------------------------------
# reporting: 큰 표는 렌더링하지 않음
# ---------------------------------------------------------------------------


def _wide_result(rows: int) -> dict:
    ctx = _ctx(rows)
    b = ResultBuilder("frequencies", ctx["engine"], ctx["inputs"], {})
    b.set_spss_table("t", "t")
    for i in range(rows):
        b.add_cell("t", [f"r{i}"], "count", i, "count")
    return b.build()


def test_render_refuses_tables_over_cell_limit(monkeypatch):
    import reporting.table as rt

    spec = TableSpec(table_id="t", title="표", label_headers=("행",), columns=(ColumnSpec("n", "count"),))
    monkeypatch.setattr(rt, "MAX_RENDER_CELLS", 100)
    render(_wide_result(50), spec)  # 50 행 × 2 열 = 100 칸: 렌더링함
    with pytest.raises(TableTooLarge) as e:
        render(_wide_result(51), spec)
    assert e.value.code == "table_too_large" and e.value.detail["cells"] == 102 and e.value.detail["max"] == 100


# ---------------------------------------------------------------------------
# 서버: 큐에 넣기 전에 422, /meta 에 한도
# ---------------------------------------------------------------------------
from server_fixtures import API, api, fake_opener, migrated_schema, pg_dsn, pg_schema, store  # noqa: E402,F401


def test_server_rejects_before_enqueue_and_meta_lists_limits(api):
    meta = api.get(f"{API}/meta").json()
    assert meta["limits"] == {**limits.as_dict(), "render_cells": MAX_RENDER_CELLS}
    assert meta["max_cells"] == 5_000_000 and meta["max_columns"] == 1_000
    pid = api.post(f"{API}/projects", json={"name": "ct"}).json()["id"]
    csv = "a,b\n" + "".join(f"{i},{(i * 7919) % 400 + 1}\n" for i in range(1, 401))  # 보안 검토 ct_api.py (작게)
    up = api.post(f"{API}/projects/{pid}/uploads", files={"file": ("ct.csv", csv.encode(), "text/csv")})
    assert up.status_code == 201, up.text
    sid = up.json()["snapshot"]["id"]
    ops = [{"op": "set_role", "params": {"column": k, "role": "demographic"}} for k in ("a", "b")]
    sid = api.post(f"{API}/projects/{pid}/snapshots/{sid}/changes", json={"operations": ops}).json()["snapshot_id"]
    assert api.post(f"{API}/projects/{pid}/snapshots/{sid}/confirm-sample", json={}).json()["confirmed"]
    r = api.post(f"{API}/projects/{pid}/analyses", json={"sample_snapshot_id": sid, "analysis": {
        "id": "ct", "request": {"type": "crosstabs", "rows": ["a"], "columns": ["b"]}}})
    assert r.status_code == 422, r.text
    err = r.json()["error"]
    assert err["code"] == "too_many_categories" and err["detail"]["variable"] == "a"
    assert err["detail"]["distinct"] == 400 and "400개" in err["detail"]["message"]
    assert [j for j in api.store.list_jobs(pid) if j.kind == "analysis"] == []  # 작업을 넣지 않음
