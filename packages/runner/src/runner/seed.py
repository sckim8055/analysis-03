"""PROCESS 요청의 부트스트랩 시드 파생 (T-16b 서버가 쓰는 덧붙인 도우미).

``statcore.process.derive_seed(project_seed, 분석 id, 집단…)`` 는 63비트 값을 주지만, 요청 형식
(repro.normalize_request, 곧 PROCESS 의 SEED= 인자)은 1 ~ 2**31 − 1 만 받는다. 그래서 파생값을
그 범위로 옮긴다: ``1 + derive_seed(…) % (2**31 − 1)``. 같은 입력은 언제나 같은 시드다.

집단 키: group 이 있으면 (변수 이름, 코드) 를 키에 더한다. 코드는 정수 값이면 int, 아니면
``repr(float)`` 문자열 (derive_seed 의 키는 str 또는 int 만 받는다).
"""

from __future__ import annotations

from collections.abc import Mapping

from statcore.process import derive_seed

PROCESS_SEED_MAX = 2**31 - 1


def needs_seed(request: Mapping) -> bool:
    """정규화 전 요청이 시드 파생을 필요로 하는가 (PROCESS, 매개 모형, boot > 0, seed 없음)."""
    if not isinstance(request, Mapping) or request.get("type") != "process":
        return False
    if request.get("seed") is not None:
        return False
    boot = request.get("boot")
    if isinstance(boot, bool) or not isinstance(boot, int) or boot <= 0:
        return False
    model = request.get("model")
    return isinstance(model, int) and not isinstance(model, bool) and model >= 4


def request_seed(project_seed: int, analysis_id: str, group: Mapping | None = None) -> int:
    """프로젝트 시드, 분석 id, 집단에서 PROCESS 요청용 시드 (1 ~ 2**31 − 1)."""
    if not isinstance(analysis_id, str) or analysis_id == "":
        raise ValueError("analysis_id 는 비어 있지 않은 문자열")
    keys: list[str | int] = [analysis_id]
    if group is not None:
        value = group["value"]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("group.value 는 숫자")
        code = int(value) if float(value).is_integer() else repr(float(value))
        keys += [str(group["variable"]), code]
    return 1 + derive_seed(project_seed, *keys) % PROCESS_SEED_MAX
