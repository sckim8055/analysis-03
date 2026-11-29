"""dataprep 공통 오류.

dataprep 함수는 잘못된 입력을 조용히 고치거나 건너뛰지 않고 ``DataprepError`` 를 던진다.
``code`` 는 기계가 읽는 오류 코드, ``details`` 는 JSON 으로 직렬화할 수 있는 dict 다
(문제 셀·이름 목록 등).
"""

from __future__ import annotations


class DataprepError(Exception):
    """코드와 상세 정보를 가진 오류."""

    def __init__(self, code: str, message: str, details: dict | None = None) -> None:
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message
        self.details = dict(details or {})
