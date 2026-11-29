"""pytest 공통 설정.

수치 결과 재현성을 위해 numpy 가 import 되기 전에 BLAS 스레드 수를 1 로 고정한다.
이 파일은 테스트 모듈보다 먼저 로드되므로 여기서 설정한다.
"""

import os

for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_name] = "1"


import pytest  # noqa: E402  (위 환경변수 설정 뒤에 import 한다)


@pytest.fixture(scope="session", autouse=True)
def _validate_every_built_result():
    """T-36: 테스트 중 만들어지는 모든 결과(ResultBuilder.build)를 한 번 더 검사한다.

    build 는 이미 statcore.validate 를 통과한 결과만 반환한다. 여기서는 그 결과가 정규 직렬화
    왕복(to_bytes → from_bytes, from_bytes 는 다시 검증)에서 바뀌지 않는지와 verification 의
    status 가 level 과 같은지를 모든 결과에 대해 확인한다. 위반은 그 결과를 만든 테스트의 실패가 된다.
    """
    from statcore.result import ResultBuilder
    from statcore.serialize import from_bytes, to_bytes

    original = ResultBuilder.build
    count = {"results": 0}

    def build(self):
        result = original(self)
        data = to_bytes(result)
        assert to_bytes(from_bytes(data)) == data, "정규 직렬화 왕복에서 결과가 바뀜"
        assert result["verification"]["status"] == result["verification"]["level"]
        count["results"] += 1
        return result

    ResultBuilder.build = build
    try:
        yield count
    finally:
        ResultBuilder.build = original
