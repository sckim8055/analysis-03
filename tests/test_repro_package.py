"""T-19 재현 패키지: zip 구성, 결정성, BOM·CRLF, .sav 왕복, 경로·사용자 문자열 없음, settings.json."""

from __future__ import annotations

import getpass
import io
import json
import re
import socket
import zipfile

import numpy as np
import pyreadstat
import pytest

from dataprep import ChangeLog, apply, read_sav, suggest_roles, AnalysisSample
from repro import build_files, build_package, validate_syntax
from repro.aliases import ALIAS_RE, RESERVED
from repro.errors import ReproError
from repro_fixtures import ROOT, small_sample

H = "sha256:" + "ab" * 32
KOREAN_LABELS = {"q1": "직무 만족 1", "q2": "직무 만족 2", "q3": "직무 만족 3 (역)", "q4": "직무 만족 4",
                 "gender": "성별", "age": "연령대"}
KOREAN_VALUES = {"gender": {1: "남자", 2: "여자"}, "age": {1: "20대", 2: "30대", 3: "40대 이상"},
                 "q1": {1: "전혀 아니다", 5: "매우 그렇다"}}
ANALYSES = [
    {"id": "rel1", "result_hash": H, "title": "직무 만족 신뢰도",
     "request": {"type": "reliability", "items": ["q1", "q2", "q3", "q4"], "reverse": ["q3"], "scale_name": "직무 만족"}},
    {"id": "desc1", "result_hash": H, "request": {"type": "descriptives", "variables": ["만족"]}},
    {"id": "t1", "result_hash": H,
     "request": {"type": "ttest_independent", "group": "gender", "values": [1, 2], "variables": ["만족"]}},
    {"id": "mod1", "result_hash": H,
     "request": {"type": "moderated_regression", "dv": "만족", "x": "q1", "w": "q2"}},
    {"id": "mod2", "result_hash": H, "group": {"variable": "gender", "value": 2},
     "request": {"type": "moderated_regression", "dv": "만족", "x": "q1", "w": "gender",
                 "w_transform": {"subtract": 1}}},
    {"id": "p4", "result_hash": H, "title": "가설 1: 매개 효과",
     "request": {"type": "process", "model": 4, "y": "만족", "x": "q1", "m": ["q2"], "boot": 5000, "seed": 20261129}},
    {"id": "p1g", "result_hash": H, "group": {"variable": "gender", "value": 1},
     "request": {"type": "process", "model": 1, "y": "만족", "x": "q1", "w": "q2", "moments": True}},
    {"id": "h1", "result_hash": H, "request": {"type": "harman", "items": ["q1", "q2", "q3", "q4"], "reverse": ["q3"]}},
]
SCORES = [{"name": "만족", "items": ["q1", "q2", "q3", "q4"], "reverse": ["q3"]}]
KW = dict(analyses=ANALYSES, scores=SCORES, engine_version="0.1.0", generated_at="2026-11-29T09:30:00+09:00")


@pytest.fixture(scope="module")
def sample():
    return small_sample(labels=KOREAN_LABELS, value_labels=KOREAN_VALUES)


@pytest.fixture(scope="module")
def package(sample):
    return build_package(sample, **KW)


def _files(package: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(package)) as zf:
        return {i.filename: zf.read(i) for i in zf.infolist()}


def test_zip_has_exactly_four_files_sorted_fixed_time(package):
    with zipfile.ZipFile(io.BytesIO(package)) as zf:
        infos = zf.infolist()
        assert [i.filename for i in infos] == ["README.txt", "analysis.sps", "data.sav", "settings.json"]
        assert all(i.date_time == (1980, 1, 1, 0, 0, 0) for i in infos)
        assert zf.testzip() is None
    assert "process.sps" not in _files(package)


def test_deterministic(sample, package):
    assert build_package(sample, **KW) == package
    other = small_sample(labels=KOREAN_LABELS, value_labels=KOREAN_VALUES)
    assert build_package(other, **KW) == package


def test_bom_and_crlf(package):
    files = _files(package)
    for name in ("analysis.sps", "README.txt"):
        data = files[name]
        assert data.startswith(b"\xef\xbb\xbf")
        assert b"\n" not in data.replace(b"\r\n", b"")
        assert b"\r" not in data.replace(b"\r\n", b"")
        assert data.endswith(b"\r\n")


def test_syntax_structure(package):
    sps = _files(package)["analysis.sps"].decode("utf-8-sig")
    cmds = validate_syntax(sps)
    texts = [" ".join(c.text.split()) for c in cmds]
    assert texts[0] == "* Encoding: UTF-8."
    i = texts.index("GET FILE='data.sav'.")
    assert texts[i + 1:i + 8] == ["DATASET NAME dmain WINDOW=FRONT.", "SPLIT FILE OFF.", "FILTER OFF.", "USE ALL.",
                                  "WEIGHT OFF.", "SHOW VERSION LOCALE UNICODE.", "INSERT FILE='process.sps'."]
    assert "COMPUTE r0001 = 6 - v0003." in texts
    assert "COMPUTE s0001 = MEAN(v0001, v0002, r0001, v0004)." in texts
    assert not any(t.upper().startswith("CD ") for t in texts)
    assert not any(t.upper().startswith("SPLIT FILE") and "OFF" not in t.upper() for t in texts)
    assert "process y=s0001 /x=v0001 /m=v0002 /model=4 /boot=5000 /seed=20261129." in texts
    # 분석마다 id 와 해시가 든 주석이 앞에 온다
    for a in ANALYSES:
        assert f"* 분석 {a['id']} 결과 해시 {H}." in texts
    # 주석에는 끝 마침표 말고는 마침표가 없다
    for c in cmds:
        if c.keyword == "*":
            assert c.text.count(".") == 1 and c.text.endswith(".")
    # 집단별 실행은 DATASET COPY + SELECT IF, 조절 회귀 이름은 분석마다 다름
    assert "SELECT IF (v0005 = 2)." in texts and "SELECT IF (v0005 = 1)." in texts
    assert "DATASET COPY dg0001." in texts and "DATASET CLOSE dg0002." in texts
    assert any("/mx0001=MEAN(v0001)" in t for t in texts) and any("/mx0002=MEAN(v0001)" in t for t in texts)
    assert "COMPUTE cw0002 = v0005 - 1." in texts


def test_no_process_insert_without_process(sample):
    files = build_files(sample, analyses=ANALYSES[:2], scores=SCORES, engine_version="0.1.0",
                        generated_at="2026-11-29T00:00:00Z")
    assert b"INSERT" not in files["analysis.sps"]


def _read_sav(tmp_path, data: bytes):
    path = tmp_path / "data.sav"
    path.write_bytes(data)
    return pyreadstat.read_sav(str(path), output_format="dict")


def test_sav_round_trip(sample, package, tmp_path):
    data, meta = _read_sav(tmp_path, _files(package)["data.sav"])
    names = ["q1", "q2", "q3", "q4", "gender", "age"]
    aliases = [f"v{i:04d}" for i in range(1, 7)]
    assert meta.column_names == aliases
    for alias, name in zip(aliases, names):
        got = np.asarray(data[alias], dtype=np.float64)
        want = sample.column(name)
        assert got.tobytes() == want.tobytes()  # 비트 단위로 같음
        assert meta.column_names_to_labels[alias] == f"{name}: {KOREAN_LABELS[name]}"
    assert meta.variable_value_labels["v0005"] == {1.0: "남자", 2.0: "여자"}
    assert meta.variable_value_labels["v0006"] == {1.0: "20대", 2.0: "30대", 3.0: "40대 이상"}
    assert meta.variable_value_labels["v0001"] == {1.0: "전혀 아니다", 5.0: "매우 그렇다"}
    assert meta.original_variable_types["v0001"] == "F8.0"
    assert meta.variable_measure["v0001"] == "scale" and meta.variable_measure["v0005"] == "nominal"
    for alias in meta.column_names:
        assert ALIAS_RE.fullmatch(alias) and alias.upper() not in RESERVED


def test_sav_non_integer_values_bit_exact(tmp_path):
    from dataprep import Dataset

    vals = [0.1, 1 / 3, 2.0000000000000004, -0.0, 1e-300, 123456.789]
    ds = Dataset({"x": vals, "g": [1.0, 2.0, 1.0, 2.0, 1.0, 2.0]},
                 codebook={"x": {"role": "demographic"}, "g": {"role": "demographic"}})
    smp = AnalysisSample.confirm(apply(ds, []))
    files = build_files(smp, analyses=[{"id": "d", "result_hash": H,
                                        "request": {"type": "descriptives", "variables": ["x"]}}],
                        engine_version="0.1.0", generated_at="2026-11-29T00:00:00Z")
    data, meta = _read_sav(tmp_path, files["data.sav"])
    assert np.asarray(data["v0001"], dtype=np.float64).tobytes() == np.array(vals, dtype=np.float64).tobytes()


PLACEHOLDER_PATH = "C:\\폴더 경로"


def test_no_paths_or_user_strings(package, tmp_path):
    forbidden = [str(tmp_path), str(ROOT), "/home/", "/Users/", "/tmp", "C:\\", "D:\\"]
    for s in (getpass.getuser(), socket.gethostname()):
        if s and len(s) >= 3:
            forbidden.append(s)
    for name, data in _files(package).items():
        text = data.decode("utf-8", errors="replace") if name != "data.sav" else data.decode("latin-1")
        if name != "data.sav":
            # F10: 작업 폴더 명령의 꼴 (CD 'C:\폴더 경로'.) 은 고정된 자리표시 경로라 빼고 본다 (실제 경로는 여전히 금지)
            assert text.count(PLACEHOLDER_PATH) == (2 if name in ("README.txt", "analysis.sps") else 0)
            text = text.replace(PLACEHOLDER_PATH, "")
        for f in forbidden:
            assert f not in text, (name, f)
        if name != "data.sav":
            assert not re.search(r"\b[A-Za-z]:\\", text), name


def test_settings_json(sample, package):
    files = _files(package)
    settings = json.loads(files["settings.json"].decode("utf-8"))
    assert settings["format"] == "repro.settings.v1"
    assert settings["engine_version"] == "0.1.0"
    assert settings["sample"] == {"n": sample.n, "sample_hash": sample.sample_hash, "snapshot_hash": sample.snapshot_hash}
    import hashlib

    for name in ("data.sav", "analysis.sps", "README.txt"):
        assert settings["files"][name] == "sha256:" + hashlib.sha256(files[name]).hexdigest()
    assert [c["alias"] for c in settings["aliases"]["columns"]] == [f"v{i:04d}" for i in range(1, 7)]
    assert settings["aliases"]["reversed"] == [
        {"alias": "r0001", "item": "q3", "item_alias": "v0003", "scale_min": 1.0, "scale_max": 5.0}]
    assert settings["aliases"]["scores"][0]["alias"] == "s0001"
    assert settings["aliases"]["scores"][0]["name"] == "만족"
    assert settings["seeds"] == {"p4": 20261129}
    by_id = {a["id"]: a for a in settings["analyses"]}
    # 모든 옵션(기본값 포함)이 기록된다
    assert by_id["p4"]["request"] == {
        "type": "process", "model": 4, "y": "만족", "x": "q1", "m": ["q2"], "w": None, "z": None, "cov": [],
        "center": 0, "moments": False, "mcw": 0, "jn": False, "total": False, "normal": False, "stand": False,
        "contrast": 0, "conf": 95.0, "boot": 5000, "seed": 20261129}
    assert by_id["mod2"]["generated_names"]["dataset"] == "dg0001"
    assert by_id["mod2"]["generated_names"]["x"] == "cx0002"
    assert by_id["p4"]["title"] == "가설 1: 매개 효과"


def test_readme(package):
    readme = _files(package)["README.txt"].decode("utf-8-sig")
    assert "process.sps" in readme and "CD '" in readme
    assert "v0005  gender — 성별" in readme
    assert "s0001  점수 만족 = 평균(v0001, v0002, r0001, v0004)" in readme


def test_unknown_variables_and_bad_scores(sample):
    base = dict(engine_version="0.1.0", generated_at="2026-11-29T00:00:00Z")
    with pytest.raises(ReproError):
        build_files(sample, analyses=[{"id": "a", "result_hash": H,
                                       "request": {"type": "descriptives", "variables": ["nope"]}}], **base)
    with pytest.raises(ReproError):  # 점수 이름이 열 이름과 같음
        build_files(sample, analyses=ANALYSES[:1], scores=[{"name": "q1", "items": ["q1", "q2"]}], **base)
    with pytest.raises(ReproError):  # 역문항에 demographic
        build_files(sample, analyses=[{"id": "a", "result_hash": H, "request": {
            "type": "reliability", "items": ["q1", "gender"], "reverse": ["gender"], "scale_name": "x"}}], **base)
    with pytest.raises(ReproError):  # group 변수가 점수
        build_files(sample, analyses=[{"id": "a", "result_hash": H, "group": {"variable": "만족", "value": 1},
                                       "request": {"type": "descriptives", "variables": ["q1"]}}], scores=SCORES, **base)
    with pytest.raises(ReproError):  # id 겹침
        build_files(sample, analyses=[ANALYSES[0], ANALYSES[0]], **base)


def test_syn_a_end_to_end():
    """합성 S1 자료로 패키지를 만들면 골든과 같은 꼴의 명령이 별칭으로 나온다."""
    upload, raw = read_sav(ROOT / "golden" / "synthetic" / "s1" / "syn_a.sav")
    log = ChangeLog(raw, operator="test")
    for name, sug in suggest_roles(raw).items():
        if sug["role"] != "other":
            log.set_role(name, sug["role"])
        if sug["role"] == "item":
            log.set_scale(name, sug["scale_min"], sug["scale_max"])
    smp = AnalysisSample.confirm(apply(raw, log))
    assert smp.ok
    scores = [{"name": "xa", "items": ["xa1", "xa2", "xa3", "xa4"], "reverse": ["xa3"]},
              {"name": "med", "items": ["m1", "m2", "m3", "m4", "m5"], "reverse": ["m4"]},
              {"name": "yv", "items": ["y1", "y2", "y3", "y4", "y5"]}]
    files = build_files(smp, analyses=[
        {"id": "P01", "result_hash": H, "request": {"type": "process", "model": 4, "y": "yv", "x": "xa", "m": ["med"],
                                                    "total": True, "boot": 5000, "seed": 20261129}},
        {"id": "F1", "result_hash": H, "request": {"type": "factor", "items": ["xa1", "xa2", "xa3", "xa4"], "reverse": ["xa3"]}},
    ], scores=scores, engine_version="0.1.0", generated_at="2026-11-29T00:00:00Z")
    cmds = validate_syntax(files["analysis.sps"].decode("utf-8-sig"))
    texts = [" ".join(c.text.split()) for c in cmds]
    assert "process y=s0003 /x=s0001 /m=s0002 /model=4 /total=1 /boot=5000 /seed=20261129." in texts
    assert any(t.startswith("COMPUTE r0001 = 8 - v") for t in texts)


def test_pandas_only_in_savfile():
    src = ROOT / "packages" / "repro" / "src" / "repro"
    users = sorted(p.name for p in src.glob("*.py") if re.search(r"^\s*(import|from)\s+pandas", p.read_text(encoding="utf-8"), re.M))
    assert users == ["savfile.py"]
