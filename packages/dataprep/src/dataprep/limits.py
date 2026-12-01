"""업로드 한도 (모든 리더가 호출할 때마다 이 모듈의 값을 읽는다 — 테스트에서 monkeypatch 가능).

T-43: 셀 예산 (행 × 열 ≤ ``MAX_CELLS``, 열 ≤ ``MAX_COLUMNS``) 을 형식이 허락하는 가장 이른 때에 검사한다
(CSV·XLSX 는 행을 읽어 가며, SAV 는 메타데이터만 먼저 읽어). 압축 형식(xlsx 의 zip 항목, zsav 의 zlib)은 실제로
푼 바이트를 센다 (적힌 크기를 믿지 않음). 예산 안의 파일을 읽을 때 최대 메모리는 tests/test_t43_ingest.py 가
주소 공간 제한 아래에서 확인한다 (readers 모듈 문서의 상한 참고).
"""

from __future__ import annotations

MAX_FILE_BYTES = 50 * 1024 * 1024  # 파일 크기 50 MB
MAX_ROWS = 200_000  # 자료 행 수 (머리글 행 제외)
MAX_COLUMNS = 1_000  # 열 수 (T-43: 2,000 → 1,000)
MAX_CELLS = 5_000_000  # 셀 예산: 자료 행 × 열 (T-43)
MAX_XLSX_UNCOMPRESSED_BYTES = 300 * 1024 * 1024  # xlsx 압축 해제 크기 합계 300 MB (실제로 푼 바이트)
MAX_XLSX_MEMBER_BYTES = 256 * 1024 * 1024  # xlsx zip 항목 하나의 압축 해제 크기 (실제로 푼 바이트; T-43)
MAX_XLSX_DENSE_CELLS = 4 * MAX_CELLS  # xlsx 행마다 마지막 칸까지의 칸 수 합 (빈 칸 포함; 희소 시트 방어; T-43)
MAX_SAV_DATA_BYTES = 200 * 1024 * 1024  # sav 자료 부분의 (압축을 푼) 크기 = 행 × 변수 저장 폭 합 (T-43)

# 구글 시트 내려받기
GSHEET_MAX_BYTES = 20 * 1024 * 1024  # 20 MB
GSHEET_TIMEOUT_SECONDS = 15.0
GSHEET_MAX_REDIRECTS = 5


# T-50: 계정 모드의 사용자별 업로드 예산 (셀 수·행 수). 전역 한도보다 작게만 바꿀 수 있다 (min).
import threading as _threading  # noqa: E402
from contextlib import contextmanager as _contextmanager  # noqa: E402

_BUDGET_LOCK = _threading.Lock()


@_contextmanager
def budget(max_cells: int | None = None, max_rows: int | None = None):
    """이 블록 안에서만 MAX_CELLS·MAX_ROWS 를 (전역 한도와의 작은 쪽으로) 줄인다. 리더는 부를 때마다 이 모듈의 값을
    읽으므로 그대로 적용된다. 같은 프로세스의 다른 읽기와 섞이지 않도록 블록 전체를 잠금 아래에서 돈다 (워커는 작업을
    하나씩 — 계정 모드에서는 작업마다 하위 프로세스 하나 — 처리하므로 기다림이 생기지 않는다)."""
    with _BUDGET_LOCK:
        g = globals()
        old = (g["MAX_CELLS"], g["MAX_ROWS"])
        try:
            if max_cells is not None:
                g["MAX_CELLS"] = min(old[0], int(max_cells))
            if max_rows is not None:
                g["MAX_ROWS"] = min(old[1], int(max_rows))
            yield
        finally:
            g["MAX_CELLS"], g["MAX_ROWS"] = old
