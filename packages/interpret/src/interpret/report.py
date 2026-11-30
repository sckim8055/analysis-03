"""전체 보고서 조립 (T-40; 계산 없음): 저장된 계획의 끝난 실행 → reporting.report.Report.

``build_report(plan, runs, *, evaluation, hypotheses, measurement, settings, sections, alpha)``

- plan: planner.Plan.to_dict() (분석마다 section·purpose·group, 가설 연결 links)
- runs: {분석 id: {"run_id", "status", "stale", "stale_reasons", "result", "request", "display_order"}}
  (status 는 not_run / pending / running / done / failed …; result 는 done 일 때만)
- evaluation: planner.evaluate 의 결과 (가설 목록 순서) 또는 None
- hypotheses: 가설 목록 dict (경로 이름표용), measurement: 측정 모형 문서 본문 또는 None

규칙
- 끝났고(done) 낡지 않은 실행만 넣는다. 실행하지 않음·진행 중·실패·낡음은 첫 쪽 안내(notice)에 분석 id·목적·
  이유로 적는다 (조용히 빼지 않음).
- 표마다 주석: 판정 기준 (그 분석을 쓰는 매개 가설의 기준), 따로 추정한 분석의 주석
  (sentences.separate_estimation_note), 미검증이면 이유, 요인분석이면 측정 모형의 범위·추출 기준·기준값·
  제외 문항, 집단별 분석이면 집단.
- 표 뒤 문단: interpret.catalog.paragraphs (기울임 범위 포함), 가설 분석이면 그 분석을 쓰는 가설의 판정 문단.
- T-41: 비교 집단 모드의 집단별 실행은 전체 | 집단 A | 집단 B 를 reporting.groups 규칙으로 나란히 놓는다 (행 키가
  같고 12열 이하일 때; 아니면 차례로). 요약표의 가설 칸은 evaluation 의 display_number (없으면 id).
  Harman 판정 기준은 settings.harman_threshold (프로젝트 설정) 가 있으면 그것.
- 요약표 (가설, 경로, 판정, 근거 통계, 비고): evaluation 에서. 근거 통계는 판정 근거 셀의 값을
  reporting.numfmt 로 한 번 표시한 문자열.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from reporting import numfmt
from reporting.catalog import apply_display_order, table_specs
from reporting.groups import Block, combined_table
from reporting.report import SECTION_KEYS, SECTIONS, Report, ReportItem, ReportParagraph, ReportSection
from reporting.table import Cell, Column, Row, Table, render

from interpret import catalog
from interpret.cells import read
from interpret.sentences import InterpretSettings, separate_estimation_note

PURPOSE_SECTION = {
    "frequencies": "sample",
    "reliability": "measurement", "factor": "measurement", "harman": "measurement",
    "descriptives": "descriptives", "examine": "descriptives", "correlations": "descriptives",
}
CRITERION_TEXT = {"bootstrap": "부트스트랩 신뢰구간", "sobel": "Sobel 검정", "baron_kenny": "Baron & Kenny 3단계"}
STATUS_TEXT = {"not_run": "실행하지 않음", "pending": "실행 대기 중", "running": "실행 중", "failed": "실행 실패",
               "cancelled": "실행 취소"}
SYMBOL = {"coeff": "B", "b": "B", "beta": "β", "p": "p", "effect": "효과", "boot_llci": "BootLLCI",
          "boot_ulci": "BootULCI", "index": "지수", "z": "z", "t": "t", "df1": "df1", "r2_change": "ΔR²",
          "f": "F", "outcome": "판정"}
SUMMARY_COLUMNS = ("가설", "경로", "판정", "근거 통계", "비고")


def _section_of(a: Mapping) -> str:
    if a["section"] == "hypotheses":
        return "hypotheses"
    return PURPOSE_SECTION.get(a["purpose"], "descriptives")


def _para(p) -> ReportParagraph:
    return ReportParagraph(p.text, tuple(tuple(s) for s in p.italic))


def _para_dict(d: Mapping) -> ReportParagraph:
    return ReportParagraph(d["text"], tuple(tuple(s) for s in d.get("italic") or ()))


def _group_text(group: Mapping | None) -> str | None:
    if not group:
        return None
    v = float(group["value"])
    return f"{group['variable']} = {int(v) if v.is_integer() else v}"


def _measurement_notes(m: Mapping | None) -> list[str]:
    if not m:
        return []
    scope = m["scope"]
    sc = "묶어서(변수 종류별)" if scope["mode"] == "pooled" else "변수별"
    if scope.get("variables"):
        sc += " — " + ", ".join(scope["variables"])
    ext = m["extraction"]
    def rule_text(e):
        return (f"고유값 {numfmt.fmt_stat(e['min_eigenvalue'], 1)} 이상" if e["rule"] == "eigen"
                else f"요인 수 {e['n_factors']}개 고정")

    et = rule_text(ext)
    blocks = ext.get("blocks") or {}
    if any(b != {k: v for k, v in ext.items() if k != "blocks"} for b in blocks.values()):
        et += " (블록별: " + ", ".join(f"{bid} {rule_text(b)}" for bid, b in blocks.items()) + ")"
    th = m["thresholds"]
    notes = [f"측정 모형: 요인분석 범위 {sc}, 요인 추출 {et}.",
             "문항 제거 기준: 공통성 < {c}, 최대 적재값 < {l}, 교차적재 ≥ {x}, 누적 분산설명력 {v}% 이상.".format(
                 c=numfmt.fmt_stat(th["communality"], 2, drop_leading_zero=True),
                 l=numfmt.fmt_stat(th["loading"], 2, drop_leading_zero=True),
                 x=numfmt.fmt_stat(th["cross_loading"], 2, drop_leading_zero=True),
                 v=numfmt.fmt_stat(th["cumulative_variance"], 0))]
    if m.get("excluded"):
        notes.append("제외 문항: " + ", ".join(f"{e['item']}({e['reason']})" for e in m["excluded"]) + ".")
    return notes


def _criteria_notes(plan: Mapping, analysis_id: str, alpha: float) -> list[str]:
    crits = sorted({x["criterion"] for x in plan["links"]
                    if x.get("criterion") and (x["analysis"] == analysis_id
                                               or any(g.get("analysis") == analysis_id for g in x.get("groups") or []))})
    out = []
    if crits:
        out.append("매개효과 판정 기준: " + ", ".join(CRITERION_TEXT.get(c, c) for c in crits) + ".")
    uses = [x for x in plan["links"] if x["analysis"] == analysis_id
            or any(g.get("analysis") == analysis_id for g in x.get("groups") or [])]
    if uses:
        out.append(f"유의수준 α = {numfmt.fmt_stat(alpha, 2, drop_leading_zero=True)} (양측).")
    return out


def _notice(a: Mapping, run: Mapping | None) -> tuple[str, dict]:
    if run is None or run.get("status") in (None, "not_run"):
        reason = "not_run"
    elif run.get("status") != "done":
        reason = run["status"]
    else:
        reason = "stale"
    if reason == "stale":
        why = ", ".join(run.get("stale_reasons") or [])
        text = f"{a['id']} ({a['purpose']}): 재실행 필요 — 결과가 낡음 ({why})"
    else:
        text = f"{a['id']} ({a['purpose']}): {STATUS_TEXT.get(reason, reason)} — 보고서에 넣지 않음"
    return text, {"analysis_id": a["id"], "reason": reason,
                  "stale_reasons": list((run or {}).get("stale_reasons") or [])}


def _item_tables(a: Mapping, run: Mapping, plan: Mapping, measurement, settings: InterpretSettings,
                 hyp_paras: Sequence[ReportParagraph]) -> list[ReportItem]:
    result = apply_display_order(run["result"], run.get("display_order"))
    request = run["request"]
    kind = request["type"]
    tables = [render(result, spec, settings.display)
              for spec in table_specs(kind, result, harman_threshold=settings.harman_threshold)]
    if not tables:
        return []
    paras = [_para(p) for p in catalog.paragraphs(kind, request, result, settings=settings)]
    extra: list[str] = []
    gt = _group_text(a.get("group"))
    if gt:
        extra.append(f"집단별 분석: {gt} (그 집단만 골라 같은 분석을 실행).")
    extra += _criteria_notes(plan, a["id"], settings.alpha)
    note = separate_estimation_note(bool(a.get("separately_estimated")))
    if note:
        extra.append(note)
    v = result.get("verification") or {}
    if v.get("status") != "verified":
        extra.append(f"미검증 이유: {v.get('reason')}")
    if kind == "factor":
        extra += _measurement_notes(measurement)
    out = []
    for i, t in enumerate(tables):
        title = t.title
        if kind == "reliability" and request.get("scale_name"):
            title = f"{title} ({request['scale_name']})"
        if gt:
            title = f"{title} ({gt})"
        t2 = Table(title=title, columns=t.columns, rows=t.rows, notes=list(t.notes) + extra)
        last = i == len(tables) - 1
        out.append(ReportItem(t2, tuple(paras) + tuple(hyp_paras) if last else (), a["id"], str(run["run_id"])))
    return out


# ---- 요약표 -------------------------------------------------------------------

def _path_text(item: Mapping | None) -> str:
    if item is None:
        return ""
    labels, roles = item["labels"], item["roles"]
    chain = [lab for lab, r in zip(labels, roles) if r not in ("W", "Z")]
    mods = [lab for lab, r in zip(labels, roles) if r in ("W", "Z")]
    path = " → ".join(chain)
    return f"{' · '.join(mods)} × ({path})" if mods else path


def _evidence_text(verdict: Mapping, result: dict | None, p_mode: str) -> str:
    if result is None:
        return ""
    parts = []
    for addr in verdict.get("evidence") or []:
        table, _, rest = addr.partition("/")
        row, _, col = rest.rpartition("/")
        cell = read(result, table, row.split("."), col)
        if not cell.ok or isinstance(cell.value, bool):
            continue
        sym = SYMBOL.get(col, col)
        if col == "p":
            parts.append(numfmt.fmt_p(cell.value, p_mode, "text"))
        elif col == "outcome":
            parts.append(f"판정 코드 {numfmt.fmt_int(cell.value)}")
        elif col == "df1":
            parts.append(f"df1 = {numfmt.fmt_int(cell.value)}")
        else:
            parts.append(f"{sym} = {numfmt.fmt_stat(cell.value, 3)}")
    return ", ".join(parts)


def _remark(h: Mapping, groups_text: str) -> str:
    v = h["verdict"]
    out = list(v.get("notes") or [])
    if v.get("decided_by") == "user":
        out.append(f"사용자 판정 ({v.get('override_reason')})")
    elif v.get("status") == "undetermined" and v.get("reason"):
        out.append(f"보류 이유: {v['reason']}")
    if h.get("separately_estimated"):
        out.append("따로 추정")
    if groups_text:
        out.append(groups_text)
    return "; ".join(out)


def _walk(items):
    for it in items:
        yield it
        yield from _walk(it.get("children") or [])


def summary_table(evaluation: Sequence[Mapping], hypotheses: Mapping | None, results: Mapping[str, dict],
                  settings: InterpretSettings) -> Table:
    items = {it["id"]: it for it in _walk((hypotheses or {}).get("items", []))}
    rows = []

    def row(h: Mapping, groups_text: str = "") -> Row:
        res = results.get(h.get("analysis_id")) if h.get("analysis_id") else None
        texts = (h.get("display_number") or h["id"], _path_text(items.get(h["id"])), h["verdict"]["decision"],
                 _evidence_text(h["verdict"], res, settings.display.p_mode), _remark(h, groups_text))
        return Row(tuple(Cell(t) for t in texts))

    for h in evaluation:
        gtext = "; ".join(f"집단 {g['value']}: {g['verdict']['decision']}" for g in h.get("groups") or [])
        rows.append(row(h, gtext))
        for c in h.get("children") or []:
            rows.append(row(c))
    notes = ["판정: 채택·기각·부분채택·보류 (결정표 D15). 근거 통계는 판정에 쓴 셀의 값."]
    return Table(title="가설 검증 결과 요약", columns=[Column(c) for c in SUMMARY_COLUMNS], rows=rows, notes=notes)


def _combine_groups(parts: list) -> list[ReportItem]:
    """[(블록 이름, 그 실행의 ReportItem 목록)] → 표마다 나란히 (가능하면) 또는 차례로."""
    if len(parts) < 2 or len({len(p[1]) for p in parts}) != 1:
        return [it for _label, made in parts for it in made]
    out: list[ReportItem] = []
    for i in range(len(parts[0][1])):
        blocks = [Block(label, made[i].table, made[i].run_id) for label, made in parts]
        table = combined_table(blocks)
        if table is None:
            out.extend(made[i] for _label, made in parts)
            continue
        paras = tuple(p for _label, made in parts for p in made[i].paragraphs)
        first = parts[0][1][i]
        out.append(ReportItem(table, paras, first.analysis_id, first.run_id))
    return out


# ---- 진입점 -------------------------------------------------------------------

def build_report(plan: Mapping, runs: Mapping[str, Mapping], *, evaluation: Sequence[Mapping] | None = None,
                 hypotheses: Mapping | None = None, measurement: Mapping | None = None,
                 settings: InterpretSettings | None = None, sections: Sequence[str] | None = None,
                 title: str = "분석 결과 보고서") -> Report:
    settings = settings or InterpretSettings()
    wanted = list(SECTION_KEYS) if sections is None else list(sections)
    bad = [s for s in wanted if s not in SECTION_KEYS]
    if bad or not wanted:
        raise ValueError(f"sections: {SECTION_KEYS} 중에서 ({bad})")
    hyp_by_analysis: dict[str, list[ReportParagraph]] = {}
    for h in evaluation or []:
        for one in [h, *(h.get("children") or [])]:
            aid = one.get("analysis_id")
            if aid and one.get("paragraph"):
                hyp_by_analysis.setdefault(aid, []).append(_para_dict(one["paragraph"]))
        for g in h.get("groups") or []:
            if g.get("analysis_id") and g.get("paragraph"):
                hyp_by_analysis.setdefault(g["analysis_id"], []).append(_para_dict(g["paragraph"]))
    items: dict[str, list] = {k: [] for k in SECTION_KEYS}
    groups: dict[str, dict] = {}
    notice, missing = [], []
    results = {}
    for a in plan["analyses"]:
        sec = _section_of(a)
        if sec not in wanted and not (sec == "hypotheses" and "summary" in wanted):
            continue
        run = runs.get(a["id"])
        ok = run is not None and run.get("status") == "done" and not run.get("stale") and run.get("result") is not None
        if not ok:
            text, m = _notice(a, run)
            notice.append(text)
            missing.append(m)
            continue
        results[a["id"]] = run["result"]
        if sec in wanted:
            made = _item_tables(a, run, plan, measurement, settings, hyp_by_analysis.get(a["id"], []))
            base = a.get("base")
            if base is not None and base in groups and groups[base]["section"] == sec:
                groups[base]["parts"].append((_group_text(a.get("group")), made))
                continue
            if any(x.get("base") == a["id"] for x in plan["analyses"]):
                groups[a["id"]] = {"section": sec, "parts": [("전체", made)]}
                items[sec].append(("group", a["id"]))
                continue
            items[sec].extend(made)
    for sec in SECTION_KEYS:
        flat: list[ReportItem] = []
        for entry in items[sec]:
            if isinstance(entry, tuple) and entry and entry[0] == "group":
                flat.extend(_combine_groups(groups[entry[1]]["parts"]))
            else:
                flat.append(entry)
        items[sec] = flat
    if "summary" in wanted:
        if evaluation:
            items["summary"].append(ReportItem(summary_table(evaluation, hypotheses, results, settings)))
        else:
            notice.append("가설 검증 결과 요약: 판정할 가설이 없음")
            missing.append({"analysis_id": None, "reason": "no_hypotheses", "stale_reasons": []})
    secs = tuple(ReportSection(k, t, tuple(items[k])) for k, t in SECTIONS if k in wanted)
    return Report(title=title, notice=tuple(notice), sections=secs, missing=tuple(missing))


__all__ = ["build_report", "summary_table"]
