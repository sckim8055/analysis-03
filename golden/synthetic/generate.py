"""합성 골든 세트 데이터 생성기 (syn_a.sav, syn_b.sav).

원본 생성 스크립트(gen.py)를 정리한 것이다. 난수 시드와 난수 호출 순서는 원본과
완전히 같으므로, 생성되는 값은 커밋된 s1/syn_a.sav, s2/syn_b.sav 와 정확히 같다.
생성 논리는 절대 고치지 말 것 (순서를 바꾸거나 "개선"하면 값이 달라지고,
커밋된 SPSS 결과(.spv)와 맞지 않게 된다).

원본과 달라진 점:
- 함수로 감쌌다 (generate_s1, generate_s2). 결과는 열 이름 -> numpy 배열 dict.
- 원본 끝의 점검 출력(상관, 고유값, 정규성 검정 등) 부분은 뺐다.
- 현재 폴더에 바로 쓰지 않고 --out 폴더를 받는다. 기존 파일은 덮어쓰지 않는다.

사용법 (저장소 루트에서):
    uv run python golden/synthetic/generate.py            # --check 와 같음
    uv run python golden/synthetic/generate.py --check    # 커밋된 .sav 와 값 비교
    python golden/synthetic/generate.py --out 폴더         # .sav 로 쓰기 (pandas 필요)

.sav 쓰기에는 pandas 가 필요하다. pyreadstat.write_sav 가 데이터프레임만 받기
때문이다. pandas 는 이 프로젝트의 의존성이 아니므로 프로젝트 가상환경에서는
--out 이 동작하지 않는다 (의존성을 추가하지 말 것). --check 는 pandas 없이 동작한다.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent

# 원본 시드와 커밋된 파일 위치
SEED_S1 = 20261129
SEED_S2 = 20261130
COMMITTED = {
    "syn_a": HERE / "s1" / "syn_a.sav",
    "syn_b": HERE / "s2" / "syn_b.sav",
}


def likert(z: np.ndarray, pts: int, spread: float) -> np.ndarray:
    """연속값을 1..pts 정수 척도로 바꾼다 (반올림 후 양끝 자르기)."""
    mid = (pts + 1) / 2
    return np.clip(np.rint(mid + spread * z), 1, pts)


def generate_s1() -> dict[str, np.ndarray]:
    """S1: N=320, 7점 척도, 역문항 xa3·m4 (원자료에 뒤집힌 채 저장)."""
    rng = np.random.default_rng(SEED_S1)
    n = 320
    C = np.array([[1, 0.45, 0.35], [0.45, 1, 0.40], [0.35, 0.40, 1]])
    F = rng.multivariate_normal(np.zeros(3), C, n)
    gender = np.r_[np.ones(150), np.full(170, 2)]
    rng.shuffle(gender)
    agegrp = np.r_[np.ones(96), np.full(128, 2), np.full(96, 3)]
    rng.shuffle(agegrp)
    region = np.r_[np.ones(148), np.full(140, 2), np.full(20, 3), np.full(12, 4)]
    rng.shuffle(region)
    W = 0.3 * F[:, 0] + rng.normal(0, 0.95, n)
    M = (
        0.50 * F[:, 0]
        + 0.25 * F[:, 1]
        + 0.15 * W
        + 0.20 * F[:, 0] * (gender - 1.5)
        + rng.normal(0, 0.75, n)
    )
    Y = (
        0.35 * M
        + 0.20 * F[:, 0]
        + 0.10 * F[:, 2]
        + 0.15 * W
        + 0.18 * M * W
        + 0.15 * (region >= 3)
        + rng.normal(0, 0.75, n)
    )

    d: dict[str, np.ndarray] = {}

    def items(pref: str, lat: np.ndarray, k: int, lam: float = 0.8) -> None:
        # 문항마다 rng.normal 을 한 번씩 호출한다 (호출 순서 유지).
        for i in range(1, k + 1):
            d[f"{pref}{i}"] = likert(
                lam * lat + np.sqrt(1 - lam**2) * rng.normal(size=n), 7, 1.25
            )

    items("xa", F[:, 0], 4)
    items("xb", F[:, 1], 4)
    items("xc", F[:, 2], 3)
    items("m", (M - M.mean()) / M.std(), 5)
    items("w", (W - W.mean()) / W.std(), 4)
    items("y", (Y - Y.mean()) / Y.std(), 5)
    for r in ["xa3", "m4"]:
        d[r] = 8 - d[r]  # 역문항: 원자료에 뒤집힌 채 저장
    d.update(gender=gender, agegrp=agegrp, region=region)
    z = rng.normal(size=n)
    d["nrm1"] = np.round(50 + 10 * z, 2)
    d["nrm2"] = np.round(50 + 10 * (z + 0.035 * z**2 * 3), 2)
    d["nrm3"] = np.round(np.exp(0.22 * rng.normal(size=n)) * 50, 2)

    # 원본처럼 id 를 맨 앞 열로 둔다.
    return {"id": np.arange(1, n + 1), **d}


def generate_s2() -> dict[str, np.ndarray]:
    """S2: N=60, 5점 척도, 높은 공선성 (P 와 Q 상관 약 .9)."""
    rng = np.random.default_rng(SEED_S2)
    n = 60
    P = rng.normal(size=n)
    Q = 0.90 * P + np.sqrt(1 - 0.81) * rng.normal(size=n)
    Yb = 0.4 * P + 0.3 * Q + rng.normal(0, 0.8, n)
    grp = np.r_[np.ones(35), np.full(25, 2)]
    rng.shuffle(grp)
    g3 = np.r_[np.ones(30), np.full(20, 2), np.full(10, 3)]
    rng.shuffle(g3)

    e: dict[str, np.ndarray] = {}

    def it2(pref: str, lat: np.ndarray, k: int) -> None:
        for i in range(1, k + 1):
            e[f"{pref}{i}"] = likert(0.8 * lat + 0.6 * rng.normal(size=n), 5, 0.95)

    it2("p", P, 4)
    it2("q", Q, 4)
    it2("yb", (Yb - Yb.mean()) / Yb.std() + 0.3 * (g3 == 3), 3)
    e.update(grp=grp, g3=g3)
    return {"id": np.arange(1, n + 1), **e}


def generate_all() -> dict[str, dict[str, np.ndarray]]:
    """두 세트를 모두 생성한다. 키는 파일 이름(확장자 제외)."""
    return {"syn_a": generate_s1(), "syn_b": generate_s2()}


def read_sav_columns(path: Path) -> dict[str, np.ndarray]:
    """커밋된 .sav 를 pandas 없이 읽어 열 이름 -> float64 배열 dict 로 반환."""
    import pyreadstat

    data, _meta = pyreadstat.read_sav(str(path), output_format="dict")
    return {name: np.asarray(values, dtype=np.float64) for name, values in data.items()}


def compare(
    generated: dict[str, np.ndarray], committed: dict[str, np.ndarray]
) -> list[str]:
    """두 데이터의 차이를 문장 목록으로 반환한다 (빈 목록이면 완전히 같음)."""
    problems: list[str] = []
    if list(generated) != list(committed):
        problems.append(f"열 이름/순서 다름: {list(generated)} != {list(committed)}")
        return problems
    for name, gen_values in generated.items():
        gen_values = np.asarray(gen_values, dtype=np.float64)
        com_values = committed[name]
        if gen_values.shape != com_values.shape:
            problems.append(f"{name}: 행 수 다름 {gen_values.shape} != {com_values.shape}")
            continue
        # 결측 없음 전제이므로 NaN 도 불일치로 본다.
        diff = ~(gen_values == com_values)
        if diff.any():
            rows = np.flatnonzero(diff)[:5].tolist()
            problems.append(f"{name}: {int(diff.sum())}개 값 다름 (처음 행 번호 {rows})")
    return problems


def check() -> int:
    """생성값과 커밋된 .sav 값을 비교한다. 같으면 0, 다르면 1."""
    status = 0
    for key, data in generate_all().items():
        problems = compare(data, read_sav_columns(COMMITTED[key]))
        if problems:
            status = 1
            print(f"{key}: 불일치", file=sys.stderr)
            for p in problems:
                print(f"  {p}", file=sys.stderr)
        else:
            rows = len(next(iter(data.values())))
            print(f"{key}: 일치 ({rows}행 x {len(data)}열)")
    return status


def write_sav(out_dir: Path, overwrite: bool = False) -> int:
    """out_dir 에 syn_a.sav, syn_b.sav 를 쓴다. pandas 가 없으면 2 를 반환."""
    try:
        import pandas as pd
    except ImportError:
        print(
            "오류: .sav 쓰기에는 pandas 가 필요합니다 (프로젝트 의존성 아님). "
            "값 확인은 --check 를 쓰세요.",
            file=sys.stderr,
        )
        return 2
    import pyreadstat

    out_dir = out_dir.resolve()
    targets = {key: out_dir / f"{key}.sav" for key in COMMITTED}
    committed = {p.resolve() for p in COMMITTED.values()}
    for path in targets.values():
        if path in committed:
            print(f"오류: 커밋된 파일에는 쓰지 않습니다: {path}", file=sys.stderr)
            return 2
        if path.exists() and not overwrite:
            print(f"오류: 이미 있습니다 (--overwrite 로 덮어쓰기): {path}", file=sys.stderr)
            return 2
    out_dir.mkdir(parents=True, exist_ok=True)
    for key, data in generate_all().items():
        pyreadstat.write_sav(pd.DataFrame(data), str(targets[key]))
        print(f"썼습니다: {targets[key]}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="합성 골든 세트 데이터 생성기")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="커밋된 .sav 와 값 비교 (기본)")
    mode.add_argument("--out", type=Path, metavar="DIR", help=".sav 를 쓸 폴더 (pandas 필요)")
    parser.add_argument("--overwrite", action="store_true", help="--out 폴더의 기존 파일 덮어쓰기")
    args = parser.parse_args(argv)
    if args.out is not None:
        return write_sav(args.out, overwrite=args.overwrite)
    return check()


if __name__ == "__main__":
    sys.exit(main())
