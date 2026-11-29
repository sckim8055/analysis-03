"""statcore 패키지 import 스모크 테스트."""

import os


def test_import_statcore_version():
    import statcore

    assert statcore.__version__ == "0.1.0"


def test_blas_threads_fixed_to_one():
    # conftest.py 에서 설정한 값이 유지되는지 확인
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        assert os.environ.get(name) == "1"
