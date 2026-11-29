"""업로드 한도 (모든 리더가 호출할 때마다 이 모듈의 값을 읽는다 — 테스트에서 monkeypatch 가능)."""

from __future__ import annotations

MAX_FILE_BYTES = 50 * 1024 * 1024  # 파일 크기 50 MB
MAX_ROWS = 200_000  # 자료 행 수 (머리글 행 제외)
MAX_COLUMNS = 2_000  # 열 수
MAX_XLSX_UNCOMPRESSED_BYTES = 300 * 1024 * 1024  # xlsx 압축 해제 크기 합계 300 MB

# 구글 시트 내려받기
GSHEET_MAX_BYTES = 20 * 1024 * 1024  # 20 MB
GSHEET_TIMEOUT_SECONDS = 15.0
GSHEET_MAX_REDIRECTS = 5
