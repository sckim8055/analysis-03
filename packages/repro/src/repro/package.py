"""재현 패키지 만들기: data.sav + analysis.sps + settings.json + README.txt (zip).

``build_files(sample, analyses=…, scores=…, engine_version=…, generated_at=…)`` 는
{파일 이름: 바이트} 를, ``build_package(…)`` 는 같은 내용의 zip 바이트를 돌려준다.
파일을 디스크에 쓰지 않는다 (호출한 쪽이 zip 바이트를 저장하거나 내려보낸다).
신택스는 마지막에 ``validate_syntax`` 를 통과해야 하며, 실패하면 예외만 나고 아무것도 만들지 않는다.

analyses 항목
- ``id``: 분석 id (영문·숫자·_·-, 1~32자. 주석에 들어가므로 그 밖의 문자는 거부)
- ``result_hash``: 우리 엔진 결과의 해시 ``sha256:<64자리 16진수>``. 서버는 T-40 부터 statcore 의 내용 해시
  (``statcore.serialize.result_hash``: 계산 환경 기록 engine.environment 를 뺀 해시 — 환경과 무관)를 넣는다.
  저장된 결과 바이트의 해시(store 의 result_sha256)는 환경 기록까지 포함하므로 다를 수 있다 (README 에 설명).
- ``request``: 분석 요청 (repro.syntax 참고)
- ``group`` (선택): ``{"variable": 열 이름, "value": 코드}`` — 그 집단만 골라 실행
  (DATASET COPY + SELECT IF)
- ``title`` (선택): 사람이 읽는 제목·가설 문장. settings.json 과 README 에만 들어간다.

scores 항목: ``{"name": 점수 이름, "items": [문항…], "reverse": [뒤집을 문항…]}``.
점수는 data.sav 에 저장하지 않고 신택스에서 COMPUTE 로 계산한다.

data.sav 에 넣는 열: 역할이 item·demographic 인 열 전부(분석 표본 열 순서) + 분석이 참조하는
역할 other 열. 별칭 v0001… 이 이름, '원래 이름: 라벨' 이 변수 라벨이 된다.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from collections.abc import Mapping, Sequence

import numpy as np

from repro.aliases import AliasMap
from repro.check import validate_syntax
from repro.errors import ReproError
from repro.literals import clean_text, safe_text, spss_number
from repro.readme import CD_FORM, CD_RULE, readme_text
from repro.savfile import SavColumn, write_sav_bytes
from repro.syntax import (
    INSERT_PROCESS,
    analysis_commands,
    comment,
    group_block,
    moderation_names,
    normalize_request,
    open_data,
    referenced_variables,
    reverse_compute,
    reversed_items,
    score_compute,
    variable_labels,
)

SETTINGS_FORMAT = "repro.settings.v1"
DATA_FILE = "data.sav"
SYNTAX_FILE = "analysis.sps"
SETTINGS_FILE = "settings.json"
README_FILE = "README.txt"
PACKAGE_FILES = (README_FILE, SYNTAX_FILE, DATA_FILE, SETTINGS_FILE)
MAIN_DATASET = "dmain"
# 사용자가 직접 입력할 CD 명령의 꼴 (F10: 따옴표 없이 실행해 모든 명령이 실패한 일이 있어, 작은따옴표와 마지막
# 마침표를 꼴 그대로 보이고 규칙을 따로 적는다). README 와 analysis.sps 맨 앞 주석이 같은 줄을 쓴다.
CD_EXAMPLE = "* " + CD_FORM  # 주석 한 줄 (따옴표는 한 줄 안에서 짝이 맞고 마침표는 끝에만 있음)
CD_HEADER = (
    comment("먼저 할 일 — 이 파일들과 process 파일이 있는 폴더를 작업 폴더로 지정하는 아래 꼴의 CD 명령 한 줄을 "
            "신택스 창 맨 위에 직접 입력하고 그 줄만 먼저 실행하세요"),
    CD_EXAMPLE,
    comment(CD_RULE),
    comment("C:\\폴더 경로 자리에 이 폴더의 경로를 넣습니다 (탐색기 주소 표시줄의 경로를 복사해 붙여 넣으면 됩니다)"),
)
ZIP_DATE = (1980, 1, 1, 0, 0, 0)
SAV_LABEL_BYTES = 255
SAV_VALUE_LABEL_BYTES = 120

_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,32}")
_HASH_RE = re.compile(r"sha256:[0-9a-f]{64}")
_HEX_RE = re.compile(r"[0-9a-f]{64}")
_VERSION_RE = re.compile(r"\d{1,4}(\.\d{1,4}){0,3}")
_TIME_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(Z|[+-]\d{2}:\d{2})")


def _sha(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _check_header_values(engine_version: object, generated_at: object, sample) -> None:
    if not isinstance(engine_version, str) or not _VERSION_RE.fullmatch(engine_version):
        raise ReproError("invalid_version", "engine_version 은 '0.1.0' 꼴이어야 함")
    if not isinstance(generated_at, str) or not _TIME_RE.fullmatch(generated_at):
        raise ReproError("invalid_time", "generated_at 은 'YYYY-MM-DDTHH:MM:SSZ' 꼴이어야 함 (소수 초 없음)")
    if not isinstance(sample.sample_hash, str) or not _HEX_RE.fullmatch(sample.sample_hash):
        raise ReproError("invalid_sample", "표본 해시 형식이 아님")


def _normalize_scores(scores: Sequence[Mapping]) -> list[dict]:
    out: list[dict] = []
    for s in scores:
        if not isinstance(s, Mapping) or set(s) - {"name", "items", "reverse"} or not {"name", "items"} <= set(s):
            raise ReproError("invalid_score", "점수 정의는 {name, items, reverse} 여야 함")
        name = s["name"]
        if not isinstance(name, str) or name == "":
            raise ReproError("invalid_score", "점수 이름이 비었음")
        items = s["items"]
        reverse = s.get("reverse", [])
        if isinstance(items, str) or not items or any(not isinstance(i, str) for i in items):
            raise ReproError("invalid_score", "점수 문항 목록이 잘못됨", {"score": name})
        if isinstance(reverse, str) or any(r not in items for r in reverse):
            raise ReproError("invalid_score", "reverse 에 문항 목록에 없는 이름이 있음", {"score": name})
        if len(set(items)) != len(items):
            raise ReproError("invalid_score", "점수 문항이 겹침", {"score": name})
        out.append({"name": name, "items": list(items), "reverse": [i for i in items if i in set(reverse)]})
    names = [s["name"] for s in out]
    if len(set(names)) != len(names):
        raise ReproError("invalid_score", "점수 이름이 겹침")
    return out


def _normalize_analyses(analyses: Sequence[Mapping]) -> list[dict]:
    out: list[dict] = []
    for a in analyses:
        if not isinstance(a, Mapping):
            raise ReproError("invalid_analysis", "분석 항목은 dict 여야 함")
        extra = sorted(set(a) - {"id", "result_hash", "request", "group", "title"})
        if extra:
            raise ReproError("invalid_analysis", f"알 수 없는 필드: {extra}")
        aid = a.get("id")
        if not isinstance(aid, str) or not _ID_RE.fullmatch(aid):
            raise ReproError("invalid_analysis_id", "분석 id 는 영문·숫자·_·- 1~32자")
        rh = a.get("result_hash")
        if not isinstance(rh, str) or not _HASH_RE.fullmatch(rh):
            raise ReproError("invalid_result_hash", "result_hash 는 'sha256:<64자리 16진수>'", {"id": aid})
        group = a.get("group")
        if group is not None:
            if not isinstance(group, Mapping) or set(group) != {"variable", "value"}:
                raise ReproError("invalid_group", "group 은 {variable, value}", {"id": aid})
            spss_number(group["value"])  # 유한한 숫자인지 검사
            if not isinstance(group["variable"], str):
                raise ReproError("invalid_group", "group.variable 은 열 이름", {"id": aid})
            group = {"variable": group["variable"], "value": float(group["value"])}
        title = a.get("title")
        if title is not None and not isinstance(title, str):
            raise ReproError("invalid_analysis", "title 은 문자열", {"id": aid})
        out.append({"id": aid, "result_hash": rh, "request": normalize_request(a.get("request")),
                     "group": group, "title": title})
    ids = [a["id"] for a in out]
    if len(set(ids)) != len(ids):
        raise ReproError("duplicate_analysis_id", "분석 id 가 겹침")
    if not out:
        raise ReproError("no_analyses", "분석이 없음")
    return out


def _value_labels(meta, name: str) -> dict[float, str]:
    out: dict[float, str] = {}
    for code, text in sorted(meta.value_labels.items()):
        try:
            value = float(code)
        except ValueError:
            raise ReproError("value_label_not_numeric", "숫자 열에 숫자가 아닌 값 라벨 코드",
                             {"column": name, "code": code}) from None
        out[value] = safe_text(text, SAV_VALUE_LABEL_BYTES)
    return out


def _format(values: np.ndarray) -> str:
    if values.size and np.all(values == np.round(values)):
        top = float(np.max(np.abs(values)))
        if top < 1e15:
            digits = len(str(int(top))) + 1
            return f"F{max(8, digits)}.0"
    return "F12.4"


def _measure(role: str) -> str:
    return {"item": "scale", "demographic": "nominal"}.get(role, "scale")


def build_files(
    sample,
    *,
    analyses: Sequence[Mapping],
    scores: Sequence[Mapping] = (),
    engine_version: str,
    generated_at: str,
    notice: Sequence[str] = (),
) -> dict[str, bytes]:
    """패키지의 네 파일 {이름: 바이트}. notice: README 에 적을 '넣지 않은 분석' 줄 (T-40)."""
    _check_header_values(engine_version, generated_at, sample)
    score_defs = _normalize_scores(scores)
    items = _normalize_analyses(analyses)
    score_names = {s["name"] for s in score_defs}
    sample_names = sample.names
    known = set(sample_names)

    # ---- 참조 확인과 .sav 에 넣을 열 ----
    referenced: list[str] = []
    for s in score_defs:
        referenced += s["items"]
    for a in items:
        referenced += referenced_variables(a["request"])
        if a["group"] is not None:
            referenced.append(a["group"]["variable"])
    for name in referenced:
        if name not in known and name not in score_names:
            raise ReproError("unknown_variable", "표본에 없는 변수", {"name": name})
    for a in items:
        if a["group"] is not None and a["group"]["variable"] not in known:
            raise ReproError("invalid_group", "group.variable 은 표본의 열이어야 함", {"id": a["id"]})
    columns = [n for n in sample_names
               if sample.meta(n).role in ("item", "demographic") or (n in referenced and n not in score_names)]

    rev: set[str] = set()
    for s in score_defs:
        rev |= set(s["reverse"])
    for a in items:
        rev |= set(reversed_items(a["request"]))
    item_meta = {}
    for name in [i for sd in score_defs for i in sd["items"]]:
        if name not in known:
            raise ReproError("not_item", "점수 문항은 표본의 열이어야 함", {"name": name})
    for name in [s for sd in score_defs for s in sd["items"]] + [n for n in rev]:
        meta = sample.meta(name)
        if meta.role != "item" or meta.scale_min is None or meta.scale_max is None:
            raise ReproError("not_item", "점수·역문항에는 척도가 정해진 문항(role=item)만 쓸 수 있음", {"name": name})
        item_meta[name] = meta
    for a in items:
        if a["request"]["type"] in ("reliability", "factor", "harman"):
            for name in a["request"]["items"]:
                if name in score_names or sample.meta(name).role != "item":
                    raise ReproError("not_item", "문항 분석에는 role=item 열만 쓸 수 있음", {"name": name, "id": a["id"]})

    aliases = AliasMap.generate(columns, rev, [s["name"] for s in score_defs])

    # ---- 신택스 ----
    syntax_text, derived = _syntax(sample, items, score_defs, aliases, item_meta, engine_version, generated_at)
    validate_syntax(syntax_text)
    sps = b"\xef\xbb\xbf" + syntax_text.encode("utf-8")

    # ---- data.sav ----
    sav_columns = []
    column_rows = []
    for name in columns:
        meta = sample.meta(name)
        values = sample.column(name)
        label = name if not meta.label else f"{name}: {meta.label}"
        sav_columns.append(SavColumn(
            alias=aliases.column(name), values=values, label=safe_text(label, SAV_LABEL_BYTES),
            value_labels=_value_labels(meta, name), measure=_measure(meta.role), format=_format(values),
        ))
        column_rows.append({
            "alias": aliases.column(name), "name": clean_text(name), "label": None if meta.label is None else clean_text(meta.label),
            "role": meta.role, "scale_min": meta.scale_min, "scale_max": meta.scale_max,
            "value_labels": {k: clean_text(v) for k, v in sorted(meta.value_labels.items())},
        })
    sav = write_sav_bytes(sav_columns)

    alias_doc = {
        "columns": column_rows,
        "reversed": [
            {"alias": aliases.reversed_item(n), "item": clean_text(n), "item_alias": aliases.column(n),
             "scale_min": item_meta[n].scale_min, "scale_max": item_meta[n].scale_max}
            for n in columns if n in rev
        ],
        "scores": [
            {"alias": aliases.var(s["name"]), "name": clean_text(s["name"]),
             "items": [clean_text(i) for i in s["items"]], "reverse": [clean_text(i) for i in s["reverse"]],
             "item_aliases": [aliases.item(i, s["reverse"]) for i in s["items"]]}
            for s in score_defs
        ],
    }
    analyses_doc = []
    for a in items:
        req = _clean_json(a["request"])
        analyses_doc.append({
            "id": a["id"], "result_hash": a["result_hash"], "title": None if a["title"] is None else clean_text(a["title"]),
            "request": req,
            "group": None if a["group"] is None else {"variable": clean_text(a["group"]["variable"]),
                                                       "alias": aliases.column(a["group"]["variable"]),
                                                       "value": a["group"]["value"]},
            "seed": a["request"].get("seed"),
            "generated_names": derived.get(a["id"], {}),
        })
    readme = readme_text(
        engine_version=engine_version, generated_at=generated_at, sample_hash=sample.sample_hash, n=sample.n,
        aliases=alias_doc, analyses=analyses_doc, uses_process=any(a["request"]["type"] == "process" for a in items),
        notice=[clean_text(str(x)) for x in notice],
    )
    readme_bytes = b"\xef\xbb\xbf" + readme.replace("\n", "\r\n").encode("utf-8")
    settings = {
        "format": SETTINGS_FORMAT,
        "engine_version": engine_version,
        "generated_at": generated_at,
        "sample": {"n": sample.n, "sample_hash": sample.sample_hash, "snapshot_hash": sample.snapshot_hash},
        "files": {DATA_FILE: _sha(sav), SYNTAX_FILE: _sha(sps), README_FILE: _sha(readme_bytes)},
        "aliases": alias_doc,
        "analyses": analyses_doc,
        "seeds": {a["id"]: a["request"]["seed"] for a in items if a["request"].get("seed") is not None},
        "spss": {"version": "22", "process_version": "4.3.1", "main_dataset": MAIN_DATASET},
    }
    settings_bytes = (json.dumps(settings, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
    return {README_FILE: readme_bytes, SYNTAX_FILE: sps, DATA_FILE: sav, SETTINGS_FILE: settings_bytes}


def _clean_json(value):
    """settings.json 에 넣을 사용자 문자열의 제어 문자를 지운다."""
    if isinstance(value, str):
        return clean_text(value)
    if isinstance(value, list):
        return [_clean_json(v) for v in value]
    if isinstance(value, dict):
        return {k: _clean_json(v) for k, v in value.items()}
    return value


def _syntax(sample, items, score_defs, aliases: AliasMap, item_meta, engine_version, generated_at) -> tuple[str, dict]:
    blocks: list[list[str]] = []
    header = [
        "* Encoding: UTF-8.",
        *CD_HEADER,  # F10: 인코딩 표시(SPSS 가 첫 줄에서 읽음) 바로 다음의 첫 주석 줄들
        comment("analysis-03 재현 패키지 분석 신택스 (README 를 먼저 읽으세요)"),
        comment(f"엔진 버전 {engine_version.replace('.', '_')} (점은 밑줄로 표기)"),
        comment(f"표본 해시 {sample.sample_hash}"),
        comment(f"표본 크기 n {sample.n}"),
        comment(f"생성 시각 {generated_at}"),
    ]
    blocks.append(header)
    setup = open_data(DATA_FILE, MAIN_DATASET)
    if any(a["request"]["type"] == "process" for a in items):
        setup.append(INSERT_PROCESS)
    blocks.append(setup)

    rev_names = list(aliases.reversed)
    transforms: list[str] = []
    labels: list[tuple[str, str]] = []
    if rev_names:
        transforms.append(comment("역문항 뒤집기 (최솟값 + 최댓값 - 원값)"))
        for name in rev_names:
            meta = item_meta[name]
            transforms.append(reverse_compute(aliases.reversed_item(name), aliases.column(name), meta.scale_min, meta.scale_max))
            labels.append((aliases.reversed_item(name), f"{name} (역코딩)"))
    if score_defs:
        transforms.append(comment("척도 점수 (문항 평균)"))
        for s in score_defs:
            transforms.append(score_compute(aliases.var(s["name"]), [aliases.item(i, s["reverse"]) for i in s["items"]]))
            labels.append((aliases.var(s["name"]), f"점수: {s['name']}"))
    if transforms:
        transforms.append("EXECUTE.")
        transforms.append(variable_labels(labels))
        blocks.append(transforms)

    derived: dict[str, dict] = {}
    n_mod = 0
    n_group = 0
    for a in items:
        req = a["request"]
        names = None
        if req["type"] == "moderated_regression":
            n_mod += 1
            names = moderation_names(n_mod)
            derived[a["id"]] = dict(names)
        cmds = analysis_commands(req, aliases, names)
        block = [comment(f"분석 {a['id']} 결과 해시 {a['result_hash']}")]
        if a["group"] is not None:
            n_group += 1
            copy_name = f"dg{n_group:04d}"
            derived.setdefault(a["id"], {})["dataset"] = copy_name
            block.append(comment("집단별 실행 (DATASET COPY 후 SELECT IF 로 한 집단만 남김)"))
            block += group_block(aliases.column(a["group"]["variable"]), a["group"]["value"], copy_name, MAIN_DATASET, cmds)
        else:
            block += cmds
        blocks.append(block)

    lines: list[str] = []
    for block in blocks:
        for cmd in block:
            lines.extend(cmd.split("\n"))
        lines.append("")
    return "\r\n".join(lines), derived


def zip_files(files: Mapping[str, bytes]) -> bytes:
    """결정적인 zip: 고정 시각, 이름 순 정렬, 같은 압축 수준."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, date_time=ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 0
            info.external_attr = 0
            zf.writestr(info, files[name], compresslevel=9)
    return buf.getvalue()


def build_package(sample, **kwargs) -> bytes:
    """재현 패키지 zip 바이트 (build_files 와 같은 인자)."""
    files = build_files(sample, **kwargs)
    if sorted(files) != sorted(PACKAGE_FILES):
        raise ReproError("package_files", "패키지 파일 목록이 다름")
    return zip_files(files)
