"""검증 묶음 3·4 (골든 세트 S3·S4) 도우미 (T-51).

두 묶음은 analysis-03 의 재현 패키지(repro)를 사용자가 SPSS 22 + PROCESS 4.3.1 로 실행한 결과다.
- golden/synthetic/s{3,4}/check{3,4}_requests.json: 패키지를 만든 요청 목록 (점수 정의 포함)
- check{3,4}_analysis.sps, check{3,4}_settings.json: 패키지 안의 신택스·설정 (바이트 그대로)
- expected_spss.json / expected_process.json: tools/golden/extract_spv.py 로 뽑은 기대값.
  표·실행마다 ``analysis`` (신택스 주석의 분석 id) 가 붙어 있다.

SPSS·PROCESS 출력의 변수 이름은 패키지 별칭(v0001, r0001, s0001, cx0001 …)이고 SPSS 표에는
변수 라벨이 보인다 (점수 ``점수: xa``, 뒤집은 문항 ``xa3 (역코딩)``, 원문항은 원래 이름).
- ``alias_names``: 별칭 → 우리 이름 (settings.json 의 별칭 표)
- ``spss_labels``: 우리 이름 → SPSS 표에 보이는 라벨 (신택스의 VARIABLE LABELS, 원문항은 data.sav 의
  변수 라벨 = 원래 이름)
- ``moderation_labels``: 조절 회귀의 우리 항 이름 → 신택스가 만든 변수 이름 (settings 의 generated_names)
- ``process_run``: 별칭을 우리 이름으로 바꾼 PROCESS 실행 (golden_data_process 의 대조 함수에 그대로 넘김)

모든 결과는 제품 경로 그대로 만든다: 커밋된 syn_a.sav → dataprep (runner_fixtures.golden_sample("s1"),
패키지 build.py 와 같은 역할·척도 지정) → AnalysisSample → runner.execute(요청).
"""

from __future__ import annotations

import json
import re
from functools import cache

from golden_runner import SYN
from runner import execute
from runner_fixtures import golden_sample

BUNDLES = {"s3": 3, "s4": 4}
GENERATED_AT = {"s3": "2026-11-29T12:00:00Z", "s4": "2026-11-30T03:00:00Z"}  # 패키지 생성 시각 (settings.json)
ENGINE_VERSION = "0.1.0"


def bundle_file(set_name: str, kind: str):
    n = BUNDLES[set_name]
    name = {"requests": f"check{n}_requests.json", "settings": f"check{n}_settings.json",
            "sps": f"check{n}_analysis.sps", "spss": "expected_spss.json",
            "process": "expected_process.json"}[kind]
    return SYN / set_name / name


@cache
def _json(set_name: str, kind: str) -> dict:
    return json.loads(bundle_file(set_name, kind).read_text(encoding="utf-8"))


def requests_doc(set_name: str) -> dict:
    return _json(set_name, "requests")


def settings(set_name: str) -> dict:
    return _json(set_name, "settings")


def expected_spss(set_name: str) -> dict:
    return _json(set_name, "spss")


def expected_process(set_name: str) -> dict:
    return _json(set_name, "process")


def scores(set_name: str) -> list[dict]:
    return requests_doc(set_name)["scores"]


def analyses(set_name: str) -> list[dict]:
    return requests_doc(set_name)["analyses"]


def analysis(set_name: str, aid: str) -> dict:
    return next(a for a in analyses(set_name) if a["id"] == aid)


def ids(set_name: str, kind: str | None = None) -> list[str]:
    return [a["id"] for a in analyses(set_name) if kind is None or a["request"]["type"] == kind]


@cache
def result(set_name: str, aid: str) -> dict:
    """제품 경로(runner.execute) 결과. 같은 요청은 한 번만 실행한다."""
    a = analysis(set_name, aid)
    item = {"id": a["id"], "request": a["request"]}
    if "group" in a:
        item["group"] = a["group"]
    return execute(golden_sample("s1"), scores(set_name), item)


# ---------------------------------------------------------------------------
# 이름
# ---------------------------------------------------------------------------
@cache
def alias_names(set_name: str) -> dict[str, str]:
    """별칭 → 우리 이름 (원문항 v…, 뒤집은 문항 r… → 원래 문항 이름, 점수 s… → 점수 이름)."""
    al = settings(set_name)["aliases"]
    out = {c["alias"]: c["name"] for c in al["columns"]}
    out.update({r["alias"]: r["item"] for r in al["reversed"]})
    out.update({s["alias"]: s["name"] for s in al["scores"]})
    return out


@cache
def _variable_labels(set_name: str) -> dict[str, str]:
    """신택스의 VARIABLE LABELS 블록: 별칭 → 라벨."""
    text = bundle_file(set_name, "sps").read_text(encoding="utf-8-sig")
    block = text[text.index("VARIABLE LABELS"):]
    block = block[: block.index(".\n") + 1]  # read_text 는 CRLF 를 \n 으로 읽는다
    return dict(re.findall(r"^\s+([a-z]\d{4}) '([^']*)'", block, flags=re.MULTILINE))


@cache
def spss_labels(set_name: str) -> dict[str, str]:
    """우리 이름 → SPSS 표의 표시 이름. 라벨이 없는 원문항·집단 변수는 원래 이름 그대로
    (패키지 data.sav 의 변수 라벨 = 원래 이름)."""
    labels = _variable_labels(set_name)
    names = alias_names(set_name)
    out = {c["name"]: c["name"] for c in settings(set_name)["aliases"]["columns"]}
    for alias, label in labels.items():
        out[names[alias]] = label
    return out


def moderation_labels(set_name: str, aid: str) -> dict[str, str]:
    """조절 회귀 결과의 항 이름(c_<x>, c_<w>, c_<x>×c_<w>) → 신택스가 만든 변수 이름 (+ 종속변수 라벨)."""
    entry = next(a for a in settings(set_name)["analyses"] if a["id"] == aid)
    gen, req = entry["generated_names"], entry["request"]
    assert req["x_transform"] == req["w_transform"] == "center", req
    x, w = f"c_{req['x']}", f"c_{req['w']}"
    return {x: gen["x"], w: gen["w"], f"{x}×{w}": gen["product"]}


def process_run(set_name: str, aid: str) -> dict:
    """aid 의 PROCESS 실행 (별칭을 우리 이름으로 바꾼 사본)."""
    run = next(r for r in expected_process(set_name)["runs"] if r.get("analysis") == aid)
    names = alias_names(set_name)
    pattern = re.compile(r"\b(" + "|".join(sorted(map(re.escape, names), key=len, reverse=True)) + r")\b")

    def fix(o):
        if isinstance(o, str):
            return pattern.sub(lambda m: names[m.group(1)], o)
        if isinstance(o, list):
            return [fix(x) for x in o]
        if isinstance(o, dict):
            return {k: fix(v) for k, v in o.items()}
        return o

    return fix(run)


def spss_tables(set_name: str, aid: str) -> list[dict]:
    """aid 의 SPSS 표 (파일 순서)."""
    return [t for t in expected_spss(set_name)["tables"] if t.get("analysis") == aid]


def spss_prefixes(set_name: str, aid: str) -> list[str]:
    """aid 의 명령 그룹 접두사 (``regression#4`` …) — 신택스 순서."""
    out: list[str] = []
    for t in spss_tables(set_name, aid):
        prefix = t["id"].split("/")[0]
        if prefix not in out:
            out.append(prefix)
    return out
