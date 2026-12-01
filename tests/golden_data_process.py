"""PROCESS 골든 대조 도우미 (T-12·T-13·T-14).

- 실행 명령(.sps 의 ``process …``)을 ``process_model`` 인자로 바꾸고 같은 자료로 실행한다.
- 출력 블록의 (실행, 구역, 제목, 순번, 행, 열) 마다 우리 셀을 찾아 PROCESS 식 표시 토큰으로 비교한다.
  - 비교 규칙: 우리 값을 PROCESS 처럼 소수 넷째 자리까지(정수부 0 생략, ``-.0000`` 은 ``.0000``)
    표시한 문자열 = 출력 토큰. 다범주 W 코딩표만 PROCESS 가 셋째 자리까지 출력한다.
  - 검토자 승인 예외: LLCI/ULCI 열은 넷째 자리 1 단위 차이 허용 (PROCESS 의 근사 t 임계값).
    허용한 개수를 따로 센다.
  - 부트스트랩 블록은 여기서는 점추정 열(``Effect``/``Index``)과 조절변수 값 열만 비교한다.
    BootSE, BootLLCI, BootULCI 는 몬테카를로 한계로 따로 비교한다 (T-15, ``boot_targets``,
    tests/test_process_bootstrap.py).
- 기대값을 테스트에 직접 적지 않는다. 모든 기대값은 expected_process.json 에서 읽는다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np

from golden_data import raw, scores
from golden_data_regression import _process, process_fmt
from statcore.context import make_context
from statcore.process import process_model

# .sps 에서 SELECT IF 로 고른 집단에서 실행한 명령 (golden_s1.sps 의 P25: SELECT IF (gender = 1)).
SUBGROUP_RUNS = {("s1", 25): ("gender", 1.0), ("s1", 26): ("gender", 1.0)}

# process 명령 인자 중 이 엔진에 넘기지 않는 것과 이유
IGNORED_ARGS = {
    "boot": "부트스트랩 반복 수 — 점추정에는 영향 없음 (부트스트랩 대조는 parse_boot 로 따로 넘김)",
    "seed": "PROCESS 의 난수 시드 — 난수 생성기가 달라 그대로 쓸 수 없음 (parse_boot)",
}
_LIST_ARGS = ("m", "cov")
_STR_ARGS = ("y", "x", "w", "z")
_FLOAT_ARGS = ("conf",)

BOOT_COLS = frozenset({"BootSE", "BootLLCI", "BootULCI"})
CI_COLS = frozenset({"LLCI", "ULCI"})
CENTER_NOTE = "NOTE: The following variables were mean centered prior to analysis: "


def process_token(x: float, decimals: int = 4) -> str:
    """PROCESS 표시 토큰. ``process_fmt`` (4자리) 에 음의 0 처리와 자릿수 지정을 더한 것."""
    if decimals == 4:
        text = process_fmt(x)
    else:
        text = f"{float(x):.{decimals}f}"
        if text.startswith("0."):
            text = text[1:]
        elif text.startswith("-0."):
            text = "-" + text[2:]
    if text.lstrip("-").strip(".0") == "":
        text = text.lstrip("-")  # PROCESS 는 -.0000 을 .0000 으로 출력
    return text


def token_units(text: str) -> int:
    """토큰을 마지막 자리 단위 정수로 (``-.0015`` → -15, ``1.8186`` → 18186)."""
    return int(text.replace(".", ""))


# ---------------------------------------------------------------------------
# 실행 준비
# ---------------------------------------------------------------------------


def runs(set_name: str) -> list[dict]:
    return _process(set_name)["runs"]


def parse_command(command: str) -> dict:
    """``process y=yv /x=xa /m=med wv /model=4 /total=1 …`` → process_model 키워드 인자."""
    text = command.strip()
    assert text.lower().startswith("process ") and text.endswith("."), command
    kwargs: dict = {}
    for part in text[len("process "):-1].split("/"):
        part = part.strip()
        if not part:
            continue
        key, value = (s.strip() for s in part.split("=", 1))
        key = key.lower()
        if key in IGNORED_ARGS:
            continue
        if key in _LIST_ARGS:
            kwargs[key] = value.split()
        elif key in _STR_ARGS:
            kwargs[key] = value
        elif key in _FLOAT_ARGS:
            kwargs[key] = float(value)
        else:
            kwargs[key] = int(value)
    return kwargs


def parse_boot(command: str) -> tuple[int, int | None]:
    """명령의 ``/boot=…`` (없으면 PROCESS 기본 5000) 과 ``/seed=…`` (없으면 None)."""
    text = command.strip()[len("process "):-1]
    boot, seed = 5000, None
    for part in text.split("/"):
        if "=" not in part:
            continue
        key, value = (q.strip() for q in part.split("=", 1))
        if key.lower() == "boot":
            boot = int(value)
        elif key.lower() == "seed":
            seed = int(value)
    return boot, seed


def run_data(set_name: str, index: int) -> tuple[dict[str, np.ndarray], dict | None]:
    """실행에 쓰는 자료 {변수: 배열} (원자료 + .sps 의 척도 점수) 와 집단 선택 정보."""
    data = raw(set_name)
    data.update(scores(set_name))
    group = None
    if (set_name, index) in SUBGROUP_RUNS:
        var, value = SUBGROUP_RUNS[(set_name, index)]
        keep = data[var] == value
        data = {k: v[keep] for k, v in data.items()}
        group = {"var": var, "value": value}
    return data, group


def run_result(set_name: str, run: dict) -> dict:
    kwargs = parse_command(run["command"])
    data, group = run_data(set_name, run["index"])
    n = next(iter(data.values())).shape[0]
    return process_model(make_context(n, group=group), data, **kwargs)


def centered_from_notes(run: dict) -> list[str]:
    for line in run["notes"]:
        if line.startswith(CENTER_NOTE):
            return line[len(CENTER_NOTE):].split()
    return []


# ---------------------------------------------------------------------------
# 블록 → 우리 셀 주소
# ---------------------------------------------------------------------------


class Unmapped(Exception):
    """대응 규칙이 없는 블록 (EXCLUDED 에 이유와 함께 있어야 함)."""


def _rows(result: dict, table_id: str, head: list[str]) -> list[list[str]]:
    """표의 행을 추가된 순서대로 (head 로 시작하는 행만)."""
    out: list[list[str]] = []
    for table in result["tables"]:
        if table["id"] != table_id:
            continue
        for cell in table["cells"]:
            row = cell["row"]
            if row[: len(head)] == head and row not in out:
                out.append(row)
    return out


def _role_of(opts: dict, name: str) -> str:
    if name == opts["y"]:
        return "y"
    if name in opts["m"]:
        return f"m{opts['m'].index(name) + 1}"
    raise Unmapped(f"결과변수가 아님: {name}")


def _path_key(opts: dict, names: list[str]) -> str:
    for key, path in opts["indirect_paths"].items():
        if path == names:
            return key
    raise Unmapped(f"경로 없음: {names}")


def _mod_col(opts: dict, name: str) -> str:
    if name == opts["w"]:
        return "w_value"
    if name == opts["z"]:
        return "z_value"
    raise Unmapped(f"조절변수 열이 아님: {name}")


_SUMMARY = {"R": "r", "R-sq": "r2", "MSE": "mse", "F": "f", "df1": "df1", "df2": "df2", "p": "p"}
_COEF = {"coeff": "coeff", "se": "se", "t": "t", "p": "p", "LLCI": "llci", "ULCI": "ulci"}
_EFFECT = {"Effect": "effect", "se": "se", "t": "t", "p": "p", "LLCI": "llci", "ULCI": "ulci",
           "c_cs": "cs", "c'_cs": "cs"}
_INTER = {"R2-chng": "r2_change", "F": "f", "df1": "df1", "df2": "df2", "p": "p"}
_JN = {"Value": "value", "% below": "pct_below", "% above": "pct_above"}
_NORMAL = {"Effect": "effect", "se": "se", "Z": "z", "p": "p"}


_CONTRAST_RE = re.compile(r"\(C\d+\)")
INTPROBE = 0.10  # PROCESS 기본 /intprobe: 상호작용 검정 p 가 이 값보다 작을 때만 조건부 효과를 출력

# 식 안의 상호작용 라벨 → 그 상호작용의 초점 예측변수 조건부 효과 표 (식 역할별)
_FOCAL_BY_LABEL = {
    "y": {"X*W": ("conditional_direct", []), "M*W": ("conditional_m_on_y", ["m1"]),
          "M1*W": ("conditional_m_on_y", ["m1"]), "M2*W": ("conditional_m_on_y", ["m2"])},
    "m2": {"X*W": ("conditional_x_on_m", ["m2"]), "M1*W": ("conditional_m1_on_m2", [])},
}


def printed_focal_tables(result: dict, role: str) -> list[tuple[str, list[str]]]:
    """식 ``role`` 에서 PROCESS 가 출력하는 초점 예측변수 조건부 효과 표 (출력 순서).

    상호작용이 둘 이상인 식(모형 15·59 의 Y 식, 모형 92 의 M2·Y 식)에서는 PROCESS 가 상호작용
    검정 표의 순서대로, p < INTPROBE 인 상호작용만 조건부 효과 표를 출력한다 (S4 D021·D025·D031 등에서
    확인: 출력된 표의 값이 그 상호작용의 우리 표와 같고, p ≥ .10 인 상호작용의 표는 없음).
    """
    table = f"eq_{role}_interactions"
    out = []
    for row in _rows(result, table, []):
        p = _cell(result, table, row, "p")
        target = _FOCAL_BY_LABEL.get(role, {}).get(row[0])
        if target is not None and p is not None and p < INTPROBE:
            out.append(target)
    return out


def _focal_table(result: dict, model: int, role: str, occurrence: int = 1) -> tuple[str, list[str]]:
    """'Conditional effects of the focal predictor' 블록이 가리키는 우리 표."""
    if role == "y" and model in (1, 2, 3):
        return "conditional_x_on_y", []
    candidates = []
    if role.startswith("m"):
        if _rows(result, "conditional_x_on_m", [role]):
            candidates.append(("conditional_x_on_m", [role]))
        if role == "m2" and _rows(result, "conditional_m1_on_m2", []):
            candidates.append(("conditional_m1_on_m2", []))
    else:
        if _rows(result, "conditional_direct", []):
            candidates.append(("conditional_direct", []))
        for mm in ("m1", "m2"):
            if _rows(result, "conditional_m_on_y", [mm]):
                candidates.append(("conditional_m_on_y", [mm]))
    if len(candidates) > 1:
        # 상호작용이 여럿인 식: 출력 규칙(p < INTPROBE, 검정 표 순서)으로 몇 번째 블록인지 정한다
        printed = [c for c in printed_focal_tables(result, role) if c in candidates]
        if occurrence <= len(printed):
            return printed[occurrence - 1]
    if len(candidates) != 1:
        raise Unmapped(f"초점 예측변수를 정할 수 없음: {role} {candidates}")
    return candidates[0]


def _by_order(result, table, head, block, colmap, first_cols=None):
    """라벨 없는 행들을 순서대로 우리 행에 대응. first_cols: 앞쪽 조절변수 열 → 우리 열."""
    ours = _rows(result, table, head)
    if len(ours) != len(block["rows"]):
        raise AssertionError(f"행 수 다름: {table}{head} 우리 {len(ours)} / PROCESS {len(block['rows'])}")
    return [(i, table, ours[i], {**(first_cols or {}), **colmap}) for i in range(len(ours))]


def block_targets(result: dict, block: dict) -> list[tuple[int, str, list[str], dict[str, str]]]:
    """블록의 행마다 (행 번호, 우리 표, 우리 행, {PROCESS 열: 우리 열}). 규칙이 없으면 Unmapped."""
    opts = result["options"]
    model = opts["model"]
    sec, head = block["section"], block["heading"]
    labels = [r["label"] for r in block["rows"]]

    if sec == "HEADER" and head == "Coding of categorical W variable for analysis:":
        cols = {block["header"][0]: "code", **{h: h for h in block["header"][1:]}}
        return _by_order(result, "w_coding", [], block, cols)

    if sec.startswith("OUTCOME VARIABLE: ") or sec == "TOTAL EFFECT MODEL":
        if sec == "TOTAL EFFECT MODEL":
            prefix, tag = "total_effect", "total_model"
        else:
            role = _role_of(opts, sec[len("OUTCOME VARIABLE: "):])
            prefix, tag = f"eq_{role}", role
        if head == "Model Summary":
            return [(0, f"{prefix}_summary", ["model"], _SUMMARY)]
        if head == "Model":
            return [(i, f"{prefix}_coefficients", [lab], _COEF) for i, lab in enumerate(labels)]
        if head == "Standardized coefficients":
            return [(i, "standardized", [tag, lab], {"coeff": "coeff"}) for i, lab in enumerate(labels)]
        if head == "Test(s) of highest order unconditional interaction(s):":
            return [(i, f"{prefix}_interactions", [lab], _INTER) for i, lab in enumerate(labels)]
        if head == "Conditional effects of the focal predictor at values of the moderator(s):":
            table, h = _focal_table(result, model, tag, block["occurrence"])
            mods = block["header"][: block["header"].index("Effect")]
            return _by_order(result, table, h, block, _EFFECT, {c: _mod_col(opts, c) for c in mods})
        if head == "Moderator value(s) defining Johnson-Neyman significance region(s):":
            return _by_order(result, "jn_points", [], block, _JN)
        if head == "Conditional effect of focal predictor at values of the moderator:":
            return _by_order(result, "jn_table", [], block, _EFFECT, {block["header"][0]: "w_value"})
        raise Unmapped(head)

    if sec in ("TOTAL, DIRECT, AND INDIRECT EFFECTS OF X ON Y", "DIRECT AND INDIRECT EFFECTS OF X ON Y"):
        if head == "Total effect of X on Y":
            return [(0, "effects", ["total"], _EFFECT)]
        if head == "Direct effect of X on Y":
            return [(0, "effects", ["direct"], _EFFECT)]
        if head == "Conditional direct effects of X on Y":
            return _by_order(result, "conditional_direct", [], block, _EFFECT, {block["header"][0]: "w_value"})

        def label_path(lab: str) -> str:
            if lab == "TOTAL":
                return "total"
            if lab.startswith("Ind") and lab[3:].isdigit():
                return f"ind{lab[3:]}"
            return _path_key(opts, [opts["x"], lab, opts["y"]])

        if head == "Indirect effect(s) of X on Y:":
            # contrast=1 이면 같은 블록에 대비 행 (C1), (C2) … 가 이어진다 (우리 표 contrasts [c1 …])
            return [(i, "contrasts", [f"c{lab[2:-1]}"], {"Effect": "effect"}) if _CONTRAST_RE.fullmatch(lab)
                    else (i, "indirect", [label_path(lab)], {"Effect": "effect"}) for i, lab in enumerate(labels)]
        if head == "Normal theory test for indirect effect(s):":
            return [(i, "normal_theory", [label_path(lab)], _NORMAL) for i, lab in enumerate(labels)]
        if head == "Completely standardized indirect effect(s) of X on Y:":
            return [(i, "standardized", ["indirect", label_path(lab)], {"Effect": "effect"})
                    for i, lab in enumerate(labels)]
        if head.startswith("INDIRECT EFFECT: "):
            key = _path_key(opts, head[len("INDIRECT EFFECT: "):].split(" -> "))
            if block["header"][0] == "Effect":
                return [(0, "indirect", [key], {"Effect": "effect"})]
            ours = [r for r in _rows(result, "indirect", [key]) if len(r) > 1]
            if len(ours) != len(block["rows"]):
                raise AssertionError(f"행 수 다름: indirect {key}")
            cols = {block["header"][0]: "w_value", "Effect": "effect"}
            return [(i, "indirect", ours[i], cols) for i in range(len(ours))]
        if head.startswith("Index of moderated mediation"):
            key = _path_key(opts, block["context"][len("INDIRECT EFFECT: "):].split(" -> "))
            ours = _rows(result, "index_modmed", [key])
            if len(ours) != len(block["rows"]):
                raise AssertionError(f"행 수 다름: index_modmed {key}")
            return [(i, "index_modmed", ours[i], {"Index": "index"}) for i in range(len(ours))]
        raise Unmapped(head)
    raise Unmapped(sec)


BOOT_COLMAP = {"BootSE": "boot_se", "BootLLCI": "boot_llci", "BootULCI": "boot_ulci"}
_BOOT_TABLE = {"indirect": "indirect_boot", "index_modmed": "index_modmed_boot",
               "contrasts": "contrasts_boot", "standardized": "standardized_boot"}


def boot_targets(result: dict, block: dict) -> list[tuple[int, str, list[str], dict[str, str]]]:
    """부트스트랩 블록의 행마다 (행 번호, 우리 *_boot 표, 우리 행, {BootSE…: boot_se…}).

    행 대응은 점추정 열과 같은 ``block_targets`` 규칙을 쓰고 표 id 만 *_boot 로 바꾼다.
    """
    out = []
    for i, table, row, _cols in block_targets(result, block):
        if table not in _BOOT_TABLE:
            raise Unmapped(f"부트스트랩 표 없음: {table}")
        out.append((i, _BOOT_TABLE[table], row, {c: BOOT_COLMAP[c] for c in block["header"] if c in BOOT_COLMAP}))
    return out


# ---------------------------------------------------------------------------
# 비교
# ---------------------------------------------------------------------------


@dataclass
class RunStats:
    compared: int = 0
    exact: int = 0
    ci_pm1: list = field(default_factory=list)  # (주소, 우리 토큰, PROCESS 토큰)
    mismatches: list = field(default_factory=list)  # (주소, 우리 값, 우리 토큰, PROCESS 토큰)
    unmapped: list = field(default_factory=list)  # (구역, 제목, 순번, 이유)
    boot_skipped: int = 0  # 비교하지 않은 부트스트랩 열 토큰 수
    max_units: float = 0.0  # |우리 값 − 토큰| 의 최댓값 (마지막 자리 단위, 정확 일치면 0.5 이하)


def _cell(result: dict, table_id: str, row: list[str], col: str):
    for table in result["tables"]:
        if table["id"] == table_id:
            for cell in table["cells"]:
                if cell["row"] == row and cell["col"] == col:
                    return cell["value"]
    return None


def compare_run(result: dict, run: dict) -> RunStats:
    stats = RunStats()
    for block in run["blocks"]:
        addr0 = (run["index"], block["section"], block["heading"], block["occurrence"])
        try:
            targets = block_targets(result, block)
        except Unmapped as err:
            stats.unmapped.append(addr0 + (str(err),))
            continue
        decimals = 3 if block["heading"] == "Coding of categorical W variable for analysis:" else 4
        for i, table, row, colmap in targets:
            texts = block["rows"][i]["text"]
            for j, col in enumerate(block["header"]):
                addr = addr0 + (i, col)
                if col in BOOT_COLS:
                    stats.boot_skipped += 1
                    continue
                if col not in colmap:
                    stats.mismatches.append((addr, None, None, texts[j]))
                    continue
                value = _cell(result, table, row, colmap[col])
                stats.compared += 1
                if value is None:
                    stats.mismatches.append((addr + (table, tuple(row)), None, None, texts[j]))
                    continue
                ours = process_token(value, decimals)
                stats.max_units = max(stats.max_units, abs(value * 10**decimals - token_units(texts[j])))
                if ours == texts[j]:
                    stats.exact += 1
                elif col in CI_COLS and abs(token_units(ours) - token_units(texts[j])) == 1:
                    stats.ci_pm1.append((addr, ours, texts[j]))
                else:
                    stats.mismatches.append((addr, value, ours, texts[j]))
    return stats
