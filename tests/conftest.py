"""pytest 공통 설정.

수치 결과 재현성을 위해 numpy 가 import 되기 전에 BLAS 스레드 수를 1 로 고정한다.
이 파일은 테스트 모듈보다 먼저 로드되므로 여기서 설정한다.
"""

import os

for _name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_name] = "1"
