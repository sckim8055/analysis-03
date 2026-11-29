"""분석 종류 → 해석 문단 목록, 문단의 JSON 형태 (T-16b 서버가 쓰는 덧붙인 도우미, 통계 계산 없음).

``paragraphs(analysis_type, request, result, labels=None, settings=None)``: runner 결과(repro 요청의
``type``)에 맞는 문단 생성기를 부른다. 부분으로 나뉜 결과(표 id 앞 ``p<i>_``)는 부분마다 접두어를
뗀 보기로 문단을 만든 뒤 근거 셀 주소에 접두어를 다시 붙인다 (주소는 결과의 실제 주소).

- reliability → reliability_paragraph ({scale_name: 결과}) / factor → efa_paragraph
- descriptives → descriptives_paragraph / correlations → correlation_paragraph
- regression → regression_paragraph / moderated_regression → moderated_regression_paragraph
  (곱항 이름은 runner 의 이름 규칙: 중심화 ``c_<v>``, 상수 빼기 ``d_<v>``, 그대로 ``<v>``, 곱 ``a×b``)
- ttest_independent, oneway, ttest_paired, crosstabs → 부분마다 해당 생성기
- process → process_paragraph
- frequencies, examine, harman, baron_kenny → 빈 목록 (``PARAGRAPH_TYPES`` 에 없음)

``paragraph_dict(p)``: JSON 으로 직렬화할 수 있는 dict (판정은 dataclasses.asdict).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import asdict, is_dataclass, replace

from interpret import sentences as S
from interpret.paragraph import Paragraph
from interpret.verdict import HypothesisVerdict, Verdict

PARAGRAPH_TYPES = frozenset(
    {"reliability", "factor", "descriptives", "correlations", "regression", "moderated_regression",
     "ttest_independent", "oneway", "ttest_paired", "crosstabs", "process"}
)
_PART_RE = re.compile(r"p(\d+)_")


def _prefixes(result: dict) -> list[str]:
    seen: dict[int, None] = {}
    for t in result.get("tables", []):
        m = _PART_RE.match(t.get("id") or "")
        if m:
            seen.setdefault(int(m.group(1)), None)
    return [f"p{i}_" for i in sorted(seen)]


def _view(result: dict, prefix: str) -> dict:
    tables = [{**t, "id": t["id"][len(prefix):]} for t in result.get("tables", []) if t["id"].startswith(prefix)]
    return {**result, "tables": tables}


def _prefix_verdict(v, prefix: str):
    if isinstance(v, Verdict):
        return replace(v, evidence=tuple(prefix + a for a in v.evidence),
                       missing=tuple((prefix + a, r) for a, r in v.missing))
    if isinstance(v, HypothesisVerdict):
        return replace(v, evidence=tuple(prefix + a for a in v.evidence))
    return v


def _prefix_paragraph(p: Paragraph, prefix: str) -> Paragraph:
    return replace(
        p,
        evidence=tuple(replace(e, address=prefix + e.address) for e in p.evidence),
        statements=tuple(replace(s, verdict=_prefix_verdict(s.verdict, prefix)) for s in p.statements),
    )


def _per_part(result: dict, make) -> list[Paragraph]:
    if result.get("status") != "ok" or not _prefixes(result):
        return [make(result, 0)]
    return [_prefix_paragraph(make(_view(result, prefix), i), prefix)
            for i, prefix in enumerate(_prefixes(result))]


def _term(name: str, transform) -> str:
    if transform == "center":
        return f"c_{name}"
    if isinstance(transform, Mapping) and "subtract" in transform:
        return f"d_{name}"
    return name


def paragraphs(analysis_type: str, request: Mapping, result: dict, labels=None, settings=None) -> list[Paragraph]:
    """분석 종류의 해석 문단 목록 (생성기가 없는 종류는 빈 목록). request 는 정규화한 요청."""
    kw = {"labels": labels, "settings": settings}
    if analysis_type == "reliability":
        return [S.reliability_paragraph({request.get("scale_name") or "척도": result}, **kw)]
    if analysis_type == "factor":
        return [S.efa_paragraph(result, **kw)]
    if analysis_type == "descriptives":
        return [S.descriptives_paragraph(result, **kw)]
    if analysis_type == "correlations":
        return [S.correlation_paragraph(result, **kw)]
    if analysis_type == "regression":
        return [S.regression_paragraph(result, **kw)]
    if analysis_type == "moderated_regression":
        x = _term(request["x"], request.get("x_transform", "center"))
        w = _term(request["w"], request.get("w_transform", "center"))
        return [S.moderated_regression_paragraph(result, x=x, w=w, interaction=[f"{x}×{w}"], **kw)]
    if analysis_type == "process":
        return [S.process_paragraph(result, **kw)]
    if analysis_type == "ttest_independent":
        variables = list(request["variables"])
        return _per_part(result, lambda r, i: S.independent_t_paragraph(
            r, dv=variables[min(i, len(variables) - 1)], group=request["group"], **kw))
    if analysis_type == "oneway":
        variables = list(request["variables"])
        return _per_part(result, lambda r, i: S.anova_paragraph(
            r, dv=variables[min(i, len(variables) - 1)], group=request["factor"], **kw))
    if analysis_type == "ttest_paired":
        pairs = list(request["pairs"])
        return _per_part(result, lambda r, i: S.paired_t_paragraph(
            r, a=pairs[min(i, len(pairs) - 1)][0], b=pairs[min(i, len(pairs) - 1)][1], **kw))
    if analysis_type == "crosstabs":
        combos = [(a, b) for a in request["rows"] for b in request["columns"]]
        return _per_part(result, lambda r, i: S.chi_square_paragraph(
            r, row_var=combos[min(i, len(combos) - 1)][0], col_var=combos[min(i, len(combos) - 1)][1], **kw))
    return []


def _plain(obj):
    if is_dataclass(obj) and not isinstance(obj, type):
        return _plain(asdict(obj))
    if isinstance(obj, dict):
        return {str(k): _plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_plain(v) for v in obj]
    return obj


def verdict_dict(verdict) -> dict:
    """Verdict / HypothesisVerdict → dict (decision 이름 포함)."""
    out = _plain(verdict)
    out["decision"] = verdict.decision
    out["type"] = "leaf" if isinstance(verdict, Verdict) else "hypothesis"
    return out


def paragraph_dict(p: Paragraph) -> dict:
    return {
        "text": p.text,
        "italic": [list(s) for s in p.italic],
        "evidence": [_plain(e) for e in p.evidence],
        "statements": [{"verdict": verdict_dict(s.verdict), "span": list(s.span), "role": s.role}
                       for s in p.statements],
    }
