"""SPSS 22 / PROCESS 4.3.1 신택스 생성기 (순수 함수: 분석 요청 → 명령 문자열).

모든 생성기는 원래 이름이 담긴 요청과 ``AliasMap`` 을 받아 별칭만 쓴 명령을 만든다.
명령 문자열은 마침표로 끝나며, 여러 줄이면 이어지는 줄은 공백 두 칸으로 시작한다(LF 로 잇고,
패키지에 쓸 때 CRLF 로 바꾼다). 사용자 문자열은 ``quote()`` 리터럴로만 들어간다.

요청(dict)의 형식은 ``normalize_request`` 가 검사하고 기본값을 채운다. 알 수 없는 키, 잘못된
타입·값은 ReproError 다 (조용히 무시하지 않음). 형식은 골든 신택스
(golden/synthetic/s1/golden_s1.sps, s2/golden_s2.sps) 의 명령을 그대로 따른다.

분석 종류와 필드 (괄호 안은 기본값)
- ``frequencies``: variables
- ``descriptives``: variables
- ``correlations``: variables (2개 이상)
- ``reliability``: items (2개 이상), reverse ([]), scale_name
- ``examine``: variables, by (None)
- ``ttest_independent``: group, values ([a, b]), variables, ci (0.95)
- ``ttest_paired``: pairs ([[a, b], …]), ci (0.95)
- ``oneway``: variables, factor, alpha (0.05)
- ``crosstabs``: rows, columns
- ``regression``: dv, blocks ([[…], …]), collin (True), durbin (True)
- ``moderated_regression``: dv, x, w, x_transform ("center"), w_transform ("center"),
  collin (True), durbin (False). transform 은 "center"(표본 평균 빼기, AGGREGATE),
  "none", {"subtract": c}(상수 빼기, 예: 1/2 코드를 0/1 더미로). 세 블록: x, w, x×w.
- ``factor``: items, reverse ([]), mineigen (1) 또는 factors (k) 중 하나
- ``harman``: items, reverse ([]) — 회전 없이 요인 1개
- ``process``: model, y, x, m ([]), w (None), z (None), cov ([]), center (0), moments (False),
  mcw (0), jn (False), total (False), normal (False), stand (False), contrast (0), conf (95),
  boot, seed. 매개변수가 있는 모형(4 이상)은 boot 가 필수이고 boot > 0 이면 seed 도 필수.
  매개변수가 없는 모형(1·2·3)은 boot·seed 를 쓰지 않는다 (None 또는 boot=0 만 허용).
- ``baron_kenny``: x, m, y, cov ([]), compare ("beta"), alpha (0.05), sobel_order (2).
  Baron–Kenny 3단계 회귀 + Sobel 검정. 신택스는 REGRESSION 세 개 (M ~ X(+cov), Y ~ X(+cov),
  Y ~ X + M(+cov)) 이고 형식은 ``regression`` 과 같다 (COLLIN TOL·DURBIN 은 쓰지 않음:
  엔진이 계산하지 않는 표). compare·alpha·sobel_order 는 엔진의 판정 규칙·Sobel 차수이며
  SPSS 신택스에는 나오지 않는다.

PROCESS 옵션은 기본값이 아닌 것만 쓰되 프로젝트 규칙 두 가지를 지킨다.
- 조절변수 조건값을 평균±표준편차로 계산했으면(moments=True) 항상 ``/moments=1``
  (PROCESS 기본값은 백분위수).
- 매개변수가 있는 모형은 항상 ``/boot=`` 를 쓴다: boot > 0 이면 ``/boot=B /seed=S``,
  부트스트랩을 껐으면 ``/boot=0``.
옵션 순서: y x m w z cov mcw model center moments jn total normal stand contrast conf boot seed
(골든 신택스의 순서. mcw 는 골든처럼 model 앞에 둔다).
"""

from __future__ import annotations

import copy
import math
from collections.abc import Mapping, Sequence

from repro.aliases import AliasMap, check_alias
from repro.errors import ReproError
from repro.literals import quote, spss_number

WRAP_BYTES = 100
MAX_LINE_BYTES = 256
MAX_BOOT = 100_000  # T-43: 부트스트랩 재표본 수 상한 (서버 설정 문서의 boot 상한과 같음; 요청 정규화에서도 거부)

FIELDS: dict[str, dict[str, object]] = {
    "frequencies": {"variables": None},
    "descriptives": {"variables": None},
    "correlations": {"variables": None},
    "reliability": {"items": None, "reverse": [], "scale_name": None},
    "examine": {"variables": None, "by": None},
    "ttest_independent": {"group": None, "values": None, "variables": None, "ci": 0.95},
    "ttest_paired": {"pairs": None, "ci": 0.95},
    "oneway": {"variables": None, "factor": None, "alpha": 0.05},
    "crosstabs": {"rows": None, "columns": None},
    "regression": {"dv": None, "blocks": None, "collin": True, "durbin": True},
    "moderated_regression": {
        "dv": None, "x": None, "w": None, "x_transform": "center", "w_transform": "center",
        "collin": True, "durbin": False,
    },
    "factor": {"items": None, "reverse": [], "mineigen": None, "factors": None},
    "harman": {"items": None, "reverse": []},
    "process": {
        "model": None, "y": None, "x": None, "m": [], "w": None, "z": None, "cov": [],
        "center": 0, "moments": False, "mcw": 0, "jn": False, "total": False, "normal": False,
        "stand": False, "contrast": 0, "conf": 95, "boot": None, "seed": None,
    },
    "baron_kenny": {"x": None, "m": None, "y": None, "cov": [], "compare": "beta", "alpha": 0.05, "sobel_order": 2},
}
REQUIRED = {"variables", "items", "scale_name", "group", "values", "pairs", "factor", "rows", "columns",
            "dv", "blocks", "x", "w", "model", "y"}
ANALYSIS_TYPES = tuple(FIELDS)


# ---------------------------------------------------------------------------
# 요청 검사
# ---------------------------------------------------------------------------
def _bad(field: str, message: str, **details) -> ReproError:
    return ReproError("invalid_request", f"{field}: {message}", {"field": field, **details})


def _name(value: object, field: str) -> str:
    if not isinstance(value, str) or value == "":
        raise _bad(field, "비어 있지 않은 문자열이어야 함")
    return value


def _names(value: object, field: str, minimum: int = 1) -> list[str]:
    if isinstance(value, str) or not isinstance(value, Sequence):
        raise _bad(field, "이름 목록이어야 함")
    out = [_name(v, field) for v in value]
    if len(out) < minimum:
        raise _bad(field, f"이름이 {minimum}개 이상이어야 함", count=len(out))
    if len(set(out)) != len(out):
        raise _bad(field, "이름이 겹침")
    return out


def _bool(value: object, field: str) -> bool:
    if not isinstance(value, bool):
        raise _bad(field, "bool 이어야 함")
    return value


def _int(value: object, field: str, lo: int, hi: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not lo <= value <= hi:
        raise _bad(field, f"{lo}~{hi} 의 정수여야 함")
    return value


def _number(value: object, field: str, lo: float, hi: float) -> float:
    """열린 구간 (lo, hi) 의 유한한 수."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise _bad(field, "유한한 수여야 함")
    if not lo < float(value) < hi:
        raise _bad(field, f"({lo}, {hi}) 범위여야 함")
    return float(value)


def _code(value: object, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise _bad(field, "유한한 숫자 코드여야 함")
    return float(value)


def _transform(value: object, field: str) -> str | dict:
    if value in ("center", "none"):
        return value
    if isinstance(value, Mapping) and set(value) == {"subtract"}:
        return {"subtract": _code(value["subtract"], field)}
    raise _bad(field, '"center", "none", {"subtract": c} 중 하나여야 함')


def normalize_request(request: Mapping) -> dict:
    """요청을 검사하고 기본값을 채운 새 dict 를 돌려준다 (settings.json 에 그대로 기록)."""
    if not isinstance(request, Mapping):
        raise ReproError("invalid_request", "요청은 dict 여야 함")
    kind = request.get("type")
    if kind not in FIELDS:
        raise ReproError("unknown_analysis", f"알 수 없는 분석 종류: {kind!r}", {"type": repr(kind)})
    fields = FIELDS[kind]
    unknown = sorted(set(request) - set(fields) - {"type"})
    if unknown:
        raise ReproError("invalid_request", f"알 수 없는 필드: {unknown}", {"fields": unknown})
    r = {"type": kind}
    for key, default in fields.items():
        if key in request:
            r[key] = copy.deepcopy(request[key])
        elif key in REQUIRED and not (kind == "process" and key == "w"):
            raise _bad(key, "필수 필드가 없음")
        else:
            r[key] = copy.deepcopy(default)

    if kind in ("frequencies", "descriptives", "examine"):
        r["variables"] = _names(r["variables"], "variables")
        if kind == "examine" and r["by"] is not None:
            r["by"] = _name(r["by"], "by")
    elif kind == "correlations":
        r["variables"] = _names(r["variables"], "variables", 2)
    elif kind in ("reliability", "factor", "harman"):
        r["items"] = _names(r["items"], "items", 2)
        r["reverse"] = _names(r["reverse"], "reverse", 0)
        extra = sorted(set(r["reverse"]) - set(r["items"]))
        if extra:
            raise _bad("reverse", "items 에 없는 문항", names=extra)
        if kind == "reliability":
            if not isinstance(r["scale_name"], str):
                raise _bad("scale_name", "문자열이어야 함")
        if kind == "factor":
            if r["mineigen"] is not None and r["factors"] is not None:
                raise _bad("mineigen", "mineigen 과 factors 중 하나만 지정")
            if r["factors"] is not None:
                r["factors"] = _int(r["factors"], "factors", 1, len(r["items"]))
            else:
                r["mineigen"] = _number(1 if r["mineigen"] is None else r["mineigen"], "mineigen", 0, math.inf)
    elif kind == "ttest_independent":
        r["group"] = _name(r["group"], "group")
        vals = r["values"]
        if isinstance(vals, (str, bytes)) or not isinstance(vals, Sequence) or len(vals) != 2:
            raise _bad("values", "집단 코드 2개여야 함")
        r["values"] = [_code(v, "values") for v in vals]
        if r["values"][0] == r["values"][1]:
            raise _bad("values", "두 집단 코드가 같음")
        r["variables"] = _names(r["variables"], "variables")
        r["ci"] = _number(r["ci"], "ci", 0, 1)
    elif kind == "ttest_paired":
        pairs = r["pairs"]
        if isinstance(pairs, str) or not isinstance(pairs, Sequence) or not pairs:
            raise _bad("pairs", "짝 목록이어야 함")
        r["pairs"] = [_names(p, "pairs", 2) for p in pairs]
        if any(len(p) != 2 for p in r["pairs"]):
            raise _bad("pairs", "짝은 이름 2개")
        r["ci"] = _number(r["ci"], "ci", 0, 1)
    elif kind == "oneway":
        r["variables"] = _names(r["variables"], "variables")
        r["factor"] = _name(r["factor"], "factor")
        r["alpha"] = _number(r["alpha"], "alpha", 0, 1)
    elif kind == "crosstabs":
        r["rows"] = _names(r["rows"], "rows")
        r["columns"] = _names(r["columns"], "columns")
    elif kind == "regression":
        r["dv"] = _name(r["dv"], "dv")
        blocks = r["blocks"]
        if isinstance(blocks, str) or not isinstance(blocks, Sequence) or not blocks:
            raise _bad("blocks", "블록 목록이어야 함")
        r["blocks"] = [_names(b, "blocks") for b in blocks]
        flat = [v for b in r["blocks"] for v in b]
        if len(set(flat)) != len(flat) or r["dv"] in flat:
            raise _bad("blocks", "예측변수가 겹치거나 종속변수와 같음")
        r["collin"] = _bool(r["collin"], "collin")
        r["durbin"] = _bool(r["durbin"], "durbin")
    elif kind == "moderated_regression":
        for key in ("dv", "x", "w"):
            r[key] = _name(r[key], key)
        if len({r["dv"], r["x"], r["w"]}) != 3:
            raise _bad("x", "dv, x, w 가 서로 달라야 함")
        r["x_transform"] = _transform(r["x_transform"], "x_transform")
        r["w_transform"] = _transform(r["w_transform"], "w_transform")
        r["collin"] = _bool(r["collin"], "collin")
        r["durbin"] = _bool(r["durbin"], "durbin")
    elif kind == "process":
        _normalize_process(r)
    elif kind == "baron_kenny":
        for key in ("x", "m", "y"):
            r[key] = _name(r[key], key)
        r["cov"] = _names(r["cov"], "cov", 0)
        roles = [r["x"], r["m"], r["y"], *r["cov"]]
        if len(set(roles)) != len(roles):
            raise _bad("x", "x, m, y, cov 가 서로 달라야 함")
        if r["compare"] not in ("beta", "B"):
            raise _bad("compare", '"beta" 또는 "B" 여야 함')
        r["alpha"] = _number(r["alpha"], "alpha", 0, 1)
        r["sobel_order"] = _int(r["sobel_order"], "sobel_order", 1, 2)
    return r


def _normalize_process(r: dict) -> None:
    r["model"] = _int(r["model"], "model", 1, 92)
    r["y"] = _name(r["y"], "y")
    r["x"] = _name(r["x"], "x")
    r["m"] = _names(r["m"], "m", 0)
    r["cov"] = _names(r["cov"], "cov", 0)
    for key in ("w", "z"):
        if r[key] is not None:
            r[key] = _name(r[key], key)
    has_m = r["model"] >= 4
    if has_m and not r["m"]:
        raise _bad("m", "이 모형에는 매개변수가 필요함", model=r["model"])
    if not has_m and r["m"]:
        raise _bad("m", "모형 1·2·3 에는 매개변수를 쓰지 않음", model=r["model"])
    roles = [r["y"], r["x"], *r["m"], *(v for v in (r["w"], r["z"]) if v is not None), *r["cov"]]
    if len(set(roles)) != len(roles):
        raise _bad("y", "PROCESS 변수 역할이 겹침")
    r["center"] = _int(r["center"], "center", 0, 2)
    r["mcw"] = _int(r["mcw"], "mcw", 0, 5)
    r["contrast"] = _int(r["contrast"], "contrast", 0, 3)
    for key in ("moments", "jn", "total", "normal", "stand"):
        r[key] = _bool(r[key], key)
    r["conf"] = _number(r["conf"], "conf", 0, 100)
    boot, seed = r["boot"], r["seed"]
    if has_m:
        if boot is None:
            raise _bad("boot", "매개 모형은 boot 를 명시해야 함 (끄려면 0)")
        r["boot"] = _int(boot, "boot", 0, MAX_BOOT)
        if r["boot"] > 0:
            if seed is None:
                raise _bad("seed", "boot > 0 이면 seed 가 필요함")
            r["seed"] = _int(seed, "seed", 1, 2**31 - 1)
        elif seed is not None:
            raise _bad("seed", "boot = 0 이면 seed 를 쓰지 않음")
    else:
        if boot not in (None, 0) or isinstance(boot, bool):
            raise _bad("boot", "모형 1·2·3 에는 부트스트랩이 없음")
        if seed is not None:
            raise _bad("seed", "모형 1·2·3 에는 seed 를 쓰지 않음")
        r["boot"] = None


def referenced_variables(request: Mapping) -> list[str]:
    """정규화한 요청이 참조하는 변수 이름 (처음 나온 순서, 중복 없음)."""
    r = request
    kind = r["type"]
    names: list[str] = []
    if kind in ("frequencies", "descriptives", "correlations"):
        names = list(r["variables"])
    elif kind in ("reliability", "factor", "harman"):
        names = list(r["items"])
    elif kind == "examine":
        names = list(r["variables"]) + ([r["by"]] if r["by"] is not None else [])
    elif kind == "ttest_independent":
        names = [r["group"], *r["variables"]]
    elif kind == "ttest_paired":
        names = [v for p in r["pairs"] for v in p]
    elif kind == "oneway":
        names = [*r["variables"], r["factor"]]
    elif kind == "crosstabs":
        names = [*r["rows"], *r["columns"]]
    elif kind == "regression":
        names = [r["dv"], *(v for b in r["blocks"] for v in b)]
    elif kind == "moderated_regression":
        names = [r["dv"], r["x"], r["w"]]
    elif kind == "process":
        names = [r["y"], r["x"], *r["m"], *(v for v in (r["w"], r["z"]) if v is not None), *r["cov"]]
    elif kind == "baron_kenny":
        names = [r["x"], r["m"], r["y"], *r["cov"]]
    return list(dict.fromkeys(names))


def reversed_items(request: Mapping) -> list[str]:
    """요청에서 뒤집은 값으로 쓰는 문항."""
    return list(request.get("reverse", [])) if request["type"] in ("reliability", "factor", "harman") else []


# ---------------------------------------------------------------------------
# 명령 조립
# ---------------------------------------------------------------------------
def _blen(text: str) -> int:
    return len(text.encode("utf-8"))


def command(tokens: Sequence[str]) -> str:
    """토큰을 공백으로 이어 한 명령으로 만든다. 100 바이트를 넘으면 토큰 사이에서 줄을 바꾼다
    (이어지는 줄은 공백 두 칸으로 시작). 끝에 마침표를 붙인다."""
    lines: list[str] = []
    current = ""
    for tok in tokens:
        if current == "":
            current = tok if not lines else "  " + tok
        elif _blen(current) + 1 + _blen(tok) > WRAP_BYTES:
            lines.append(current)
            current = "  " + tok
        else:
            current += " " + tok
    lines.append(current + ".")
    for line in lines:
        if _blen(line) > MAX_LINE_BYTES:
            raise ReproError("line_too_long", "신택스 한 줄이 256 바이트를 넘음")
    return "\n".join(lines)


def comment(text: str) -> str:
    """한 줄 주석 '* text.' — 마침표·따옴표·줄바꿈은 쓸 수 없다 (생성 문구만 넣음)."""
    if any(ch in text for ch in ".'\"\r\n") or text.strip() == "":
        raise ReproError("invalid_comment", "주석에 마침표·따옴표·줄바꿈을 쓸 수 없음")
    return "* " + text + "."


def _ci(value: float) -> str:
    """CI(.95) 꼴 (골든과 같게 앞의 0 을 뺀다)."""
    text = spss_number(value)
    return text[1:] if text.startswith("0.") else text


def _vars(names: Sequence[str], aliases: AliasMap) -> list[str]:
    return [aliases.var(n) for n in names]


def _items(r: Mapping, aliases: AliasMap) -> list[str]:
    return [aliases.item(n, r["reverse"]) for n in r["items"]]


def frequencies(r: Mapping, aliases: AliasMap) -> list[str]:
    return [command(["FREQUENCIES", "VARIABLES=" + _vars(r["variables"], aliases)[0], *_vars(r["variables"], aliases)[1:]])]


def descriptives(r: Mapping, aliases: AliasMap) -> list[str]:
    v = _vars(r["variables"], aliases)
    return [command(["DESCRIPTIVES", "VARIABLES=" + v[0], *v[1:],
                     "/STATISTICS=MEAN", "STDDEV", "MIN", "MAX", "SKEWNESS", "KURTOSIS"])]


def correlations(r: Mapping, aliases: AliasMap) -> list[str]:
    return [command(["CORRELATIONS", "/VARIABLES=" + _vars(r["variables"], aliases)[0],
                     *_vars(r["variables"], aliases)[1:], "/PRINT=TWOTAIL", "NOSIG", "/MISSING=PAIRWISE"])]


def reliability(r: Mapping, aliases: AliasMap) -> list[str]:
    items = _items(r, aliases)
    return [command(["RELIABILITY", "/VARIABLES=" + items[0], *items[1:],
                     "/SCALE(" + quote(r["scale_name"]) + ")", "ALL", "/MODEL=ALPHA", "/SUMMARY=TOTAL"])]


def examine(r: Mapping, aliases: AliasMap) -> list[str]:
    v = _vars(r["variables"], aliases)
    by = ["BY", aliases.var(r["by"])] if r["by"] is not None else []
    return [command(["EXAMINE", "VARIABLES=" + v[0], *v[1:], *by, "/PLOT", "NPPLOT",
                     "/STATISTICS", "DESCRIPTIVES", "/MISSING", "LISTWISE", "/NOTOTAL"])]


def ttest_independent(r: Mapping, aliases: AliasMap) -> list[str]:
    a, b = (spss_number(x) for x in r["values"])
    v = _vars(r["variables"], aliases)
    return [command(["T-TEST", f"GROUPS={aliases.var(r['group'])}({a} {b})", "/VARIABLES=" + v[0], *v[1:],
                     f"/CRITERIA=CI({_ci(r['ci'])})"])]


def ttest_paired(r: Mapping, aliases: AliasMap) -> list[str]:
    left = [aliases.var(p[0]) for p in r["pairs"]]
    right = [aliases.var(p[1]) for p in r["pairs"]]
    tokens = ["T-TEST", "PAIRS=" + left[0], *left[1:], "WITH", *right, "(PAIRED)"]
    if r["ci"] != 0.95:
        tokens.append(f"/CRITERIA=CI({_ci(r['ci'])})")
    return [command(tokens)]


def oneway(r: Mapping, aliases: AliasMap) -> list[str]:
    return [command(["ONEWAY", *_vars(r["variables"], aliases), "BY", aliases.var(r["factor"]),
                     "/STATISTICS", "DESCRIPTIVES", "HOMOGENEITY", "WELCH",
                     "/POSTHOC=SCHEFFE", "GH", f"ALPHA({spss_number(r['alpha'])})"])]


def crosstabs(r: Mapping, aliases: AliasMap) -> list[str]:
    rows = _vars(r["rows"], aliases)
    return [command(["CROSSTABS", "/TABLES=" + rows[0], *rows[1:], "BY", *_vars(r["columns"], aliases),
                     "/STATISTICS=CHISQ", "PHI", "/CELLS=COUNT", "EXPECTED", "ROW"])]


def _regression(dv: str, blocks: Sequence[Sequence[str]], collin: bool, durbin: bool) -> str:
    stats = ["/STATISTICS", "COEFF", "OUTS", "R", "ANOVA", *(["COLLIN", "TOL"] if collin else []), "CHANGE"]
    tokens = ["REGRESSION", "/MISSING", "LISTWISE", *stats, "/DEPENDENT", dv]
    for block in blocks:
        tokens += ["/METHOD=ENTER", *block]
    if durbin:
        tokens += ["/RESIDUALS", "DURBIN"]
    return command(tokens)


def regression(r: Mapping, aliases: AliasMap) -> list[str]:
    blocks = [_vars(b, aliases) for b in r["blocks"]]
    return [_regression(aliases.var(r["dv"]), blocks, r["collin"], r["durbin"])]


MODERATION_NAME_KEYS = ("break", "mean_x", "mean_w", "x", "w", "product")


def moderation_names(index: int) -> dict[str, str]:
    """조절 위계적 회귀 j 번째의 생성 이름 (분석마다 다름: AGGREGATE 가 이름 충돌로 실패하지 않게)."""
    return {
        "break": "one",
        "mean_x": f"mx{index:04d}",
        "mean_w": f"mw{index:04d}",
        "x": f"cx{index:04d}",
        "w": f"cw{index:04d}",
        "product": f"xw{index:04d}",
    }


def moderation_plan(r: Mapping, aliases: AliasMap, names: Mapping[str, str]) -> tuple[list[tuple], str]:
    """(파생변수 명세, REGRESSION 명령). 명세는 moderation_prep 에 넘긴다.

    명세 항목: ("center", 원변수, 평균 이름, 결과 이름), ("subtract", 원변수, 상수, 결과 이름),
    ("product", 항1, 항2, 결과 이름).
    """
    for key in MODERATION_NAME_KEYS:
        check_alias(names[key])
    specs: list[tuple] = []
    terms = {}
    for role in ("x", "w"):
        src = aliases.var(r[role])
        tr = r[f"{role}_transform"]
        if tr == "none":
            terms[role] = src
        elif tr == "center":
            specs.append(("center", src, names[f"mean_{role}"], names[role]))
            terms[role] = names[role]
        else:
            specs.append(("subtract", src, tr["subtract"], names[role]))
            terms[role] = names[role]
    specs.append(("product", terms["x"], terms["w"], names["product"]))
    reg = _regression(aliases.var(r["dv"]), [[terms["x"]], [terms["w"]], [names["product"]]], r["collin"], r["durbin"])
    return specs, reg


def moderation_prep(specs: Sequence[tuple], break_var: str = "one") -> list[str]:
    """평균중심화(상수 break 변수로 AGGREGATE), 상수 빼기, 곱항, EXECUTE."""
    check_alias(break_var)
    out: list[str] = []
    centers = [s for s in specs if s[0] == "center"]
    if centers:
        out.append(command(["COMPUTE", break_var, "=", "1"]))
        out.append(command(["AGGREGATE", "/OUTFILE=*", "MODE=ADDVARIABLES", f"/BREAK={break_var}",
                            *(f"/{s[2]}=MEAN({s[1]})" for s in centers)]))
    for spec in specs:
        kind = spec[0]
        if kind == "center":
            out.append(command(["COMPUTE", spec[3], "=", spec[1], "-", spec[2]]))
        elif kind == "subtract":
            c = spss_number(spec[2])
            op, mag = ("+", spss_number(-spec[2])) if c.startswith("-") else ("-", c)
            out.append(command(["COMPUTE", spec[3], "=", spec[1], op, mag]))
        elif kind == "product":
            out.append(command(["COMPUTE", spec[3], "=", spec[1], "*", spec[2]]))
        else:
            raise ReproError("invalid_spec", f"알 수 없는 파생변수 명세: {kind!r}")
    out.append("EXECUTE.")
    return out


def moderated_regression(r: Mapping, aliases: AliasMap, names: Mapping[str, str] | None = None) -> list[str]:
    specs, reg = moderation_plan(r, aliases, names or moderation_names(1))
    return [*moderation_prep(specs, (names or moderation_names(1))["break"]), reg]


def _factor(items: Sequence[str], criteria: str, rotation: str) -> str:
    return command(["FACTOR", "/VARIABLES", *items, "/MISSING LISTWISE",
                    "/PRINT INITIAL KMO EXTRACTION ROTATION", "/FORMAT SORT",
                    f"/CRITERIA {criteria} ITERATE(25)", "/EXTRACTION PC",
                    "/CRITERIA ITERATE(25)", f"/ROTATION {rotation}", "/METHOD=CORRELATION"])


def factor(r: Mapping, aliases: AliasMap) -> list[str]:
    crit = f"FACTORS({r['factors']})" if r["factors"] is not None else f"MINEIGEN({spss_number(r['mineigen'])})"
    return [_factor(_items(r, aliases), crit, "VARIMAX")]


def harman(r: Mapping, aliases: AliasMap) -> list[str]:
    return [_factor(_items(r, aliases), "FACTORS(1)", "NOROTATE")]


def process(r: Mapping, aliases: AliasMap) -> list[str]:
    def a(name: str) -> str:
        alias = aliases.var(name)
        if len(alias) > 8:
            raise ReproError("invalid_alias", "PROCESS 변수 이름은 8자 이하", {"alias": alias})
        return alias

    parts = [f"y={a(r['y'])}", f"/x={a(r['x'])}"]
    if r["m"]:
        parts.append("/m=" + " ".join(a(v) for v in r["m"]))
    if r["w"] is not None:
        parts.append(f"/w={a(r['w'])}")
    if r["z"] is not None:
        parts.append(f"/z={a(r['z'])}")
    if r["cov"]:
        parts.append("/cov=" + " ".join(a(v) for v in r["cov"]))
    if r["mcw"]:
        parts.append(f"/mcw={r['mcw']}")
    parts.append(f"/model={r['model']}")
    if r["center"]:
        parts.append(f"/center={r['center']}")
    if r["moments"]:
        parts.append("/moments=1")
    for key in ("jn", "total", "normal", "stand"):
        if r[key]:
            parts.append(f"/{key}=1")
    if r["contrast"]:
        parts.append(f"/contrast={r['contrast']}")
    if r["conf"] != 95:
        parts.append(f"/conf={spss_number(r['conf'])}")
    if r["boot"] is not None:
        parts.append(f"/boot={r['boot']}")
        if r["boot"] > 0:
            parts.append(f"/seed={r['seed']}")
    text = "process " + " ".join(parts) + "."
    if _blen(text) > MAX_LINE_BYTES:
        raise ReproError("line_too_long", "PROCESS 명령이 한 줄(256 바이트)을 넘음")
    return [text]


def baron_kenny(r: Mapping, aliases: AliasMap) -> list[str]:
    """Baron–Kenny 3단계: M ~ X(+cov), Y ~ X(+cov), Y ~ X + M(+cov) (각각 블록 하나, 목록별 결측)."""
    x, m, y = (aliases.var(r[k]) for k in ("x", "m", "y"))
    cov = _vars(r["cov"], aliases)
    return [
        _regression(m, [[x, *cov]], False, False),
        _regression(y, [[x, *cov]], False, False),
        _regression(y, [[x, m, *cov]], False, False),
    ]


GENERATORS = {
    "frequencies": frequencies,
    "descriptives": descriptives,
    "correlations": correlations,
    "reliability": reliability,
    "examine": examine,
    "ttest_independent": ttest_independent,
    "ttest_paired": ttest_paired,
    "oneway": oneway,
    "crosstabs": crosstabs,
    "regression": regression,
    "moderated_regression": moderated_regression,
    "factor": factor,
    "harman": harman,
    "process": process,
    "baron_kenny": baron_kenny,
}


def analysis_commands(request: Mapping, aliases: AliasMap, names: Mapping[str, str] | None = None) -> list[str]:
    """요청 하나의 명령 목록 (요청은 normalize_request 로 검사한 뒤 생성)."""
    r = normalize_request(request)
    if r["type"] == "moderated_regression":
        return moderated_regression(r, aliases, names)
    return GENERATORS[r["type"]](r, aliases)


# ---------------------------------------------------------------------------
# 머리말, 자료 열기, 변환, 집단별 실행
# ---------------------------------------------------------------------------
def open_data(file_name: str, dataset_name: str, show: bool = True) -> list[str]:
    """GET FILE, DATASET NAME, 초기화 블록(SPLIT/FILTER/USE/WEIGHT), SHOW."""
    check_alias(dataset_name)
    out = [f"GET FILE={quote(file_name)}.", f"DATASET NAME {dataset_name} WINDOW=FRONT.",
           "SPLIT FILE OFF.", "FILTER OFF.", "USE ALL.", "WEIGHT OFF."]
    if show:
        out.append("SHOW VERSION LOCALE UNICODE.")
    return out


INSERT_PROCESS = "INSERT FILE='process.sps'."


def reverse_compute(alias_out: str, alias_in: str, scale_min: float, scale_max: float) -> str:
    """COMPUTE r = (min+max) - v (합은 숫자로 미리 계산해 쓴다, 예: 8 - xa3)."""
    total = spss_number(float(scale_min) + float(scale_max))
    return command(["COMPUTE", check_alias(alias_out), "=", total, "-", check_alias(alias_in)])


def score_compute(alias_out: str, item_aliases: Sequence[str]) -> str:
    """COMPUTE s = MEAN(a, b, …)."""
    if not item_aliases:
        raise ReproError("invalid_score", "문항이 없는 점수")
    args = [check_alias(a) + "," for a in item_aliases]
    args[0] = "MEAN(" + args[0]
    args[-1] = args[-1][:-1] + ")"
    return command(["COMPUTE", check_alias(alias_out), "=", *args])


def recode_into(alias_in: str, mapping: Sequence[tuple[float, float]], else_value: float | None, alias_out: str) -> str:
    """RECODE v (a=b) … (ELSE=c) INTO new. (패키지에는 쓰지 않음: 재코딩은 dataprep 가 열로 만들어 둔다.)"""
    tokens = ["RECODE", check_alias(alias_in)]
    tokens += [f"({spss_number(a)}={spss_number(b)})" for a, b in mapping]
    if else_value is not None:
        tokens.append(f"(ELSE={spss_number(else_value)})")
    tokens += ["INTO", check_alias(alias_out)]
    return command(tokens)


def variable_labels(pairs: Sequence[tuple[str, str]]) -> str:
    """VARIABLE LABELS — 한 줄에 변수 하나 (라벨은 quote 리터럴)."""
    if not pairs:
        raise ReproError("invalid_labels", "라벨이 없음")
    lines = ["VARIABLE LABELS"]
    for alias, label in pairs:
        lines.append(f"  {check_alias(alias)} {quote(label)}")
    lines[-1] += "."
    for line in lines:
        if _blen(line) > MAX_LINE_BYTES:
            raise ReproError("line_too_long", "신택스 한 줄이 256 바이트를 넘음")
    return "\n".join(lines)


def group_block(group_alias: str, value: float, copy_name: str, main_name: str, inner: Sequence[str]) -> list[str]:
    """집단별 실행: DATASET COPY + SELECT IF (SPLIT FILE 은 쓰지 않음)."""
    for name in (group_alias, copy_name, main_name):
        check_alias(name)
    return [
        f"DATASET COPY {copy_name}.",
        f"DATASET ACTIVATE {copy_name}.",
        f"SELECT IF ({group_alias} = {spss_number(value)}).",
        "EXECUTE.",
        *inner,
        f"DATASET ACTIVATE {main_name}.",
        f"DATASET CLOSE {copy_name}.",
    ]
