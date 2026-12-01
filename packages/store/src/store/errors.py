"""store 패키지의 오류 형식.

오류 메시지에는 연결 문자열(DSN)이나 자료 열의 값을 넣지 않는다.
DB 드라이버 오류는 SQLSTATE 와 오류 형식 이름만 남긴 StoreDatabaseError 로 바꾼다.
"""

from __future__ import annotations


class StoreError(Exception):
    """store 의 모든 오류의 기반 형식."""


class StoreConfigError(StoreError):
    """설정 오류 (환경 변수 없음, 잘못된 한도 등)."""


class StoreConnectionError(StoreError):
    """데이터베이스에 연결할 수 없음."""


class StoreDatabaseError(StoreError):
    """DB 드라이버 오류. ``sqlstate`` 만 보존한다 (메시지의 DETAIL 에 값이 들어갈 수 있어서)."""

    def __init__(self, message: str, sqlstate: str | None = None) -> None:
        super().__init__(message)
        self.sqlstate = sqlstate


class InvalidArgument(StoreError, ValueError):
    """인자 형식이 잘못됨."""


class MigrationError(StoreError):
    """마이그레이션 오류 (적용된 파일의 체크섬 불일치, 알 수 없는 버전 등)."""


class NotFound(StoreError):
    """요청한 행이 없음."""


class PayloadTooLarge(StoreError):
    """바이트 또는 JSON 크기가 설정한 한도를 넘음."""


class IntegrityError(StoreError):
    """저장된 바이트의 해시가 기록된 해시와 다름 (손상)."""


class ImmutableError(StoreError):
    """끝난 분석 실행 등 불변 행을 바꾸려 함."""


class IllegalTransition(StoreError):
    """허용되지 않은 작업 상태 전이 (기대한 현재 상태·소유자와 다름 → 0 행 변경)."""


class KeyUnavailable(StoreError):
    """프로젝트의 데이터 키가 키 저장소에 없거나 맞지 않음 (T-32).

    메시지와 속성에는 프로젝트 id 만 넣는다 (키 바이트·키 저장소 경로·자료 값 없음).
    키를 잃으면 그 프로젝트의 암호화된 자료는 복구할 수 없다.
    """

    def __init__(self, project_id: object) -> None:
        self.project_id = str(project_id)
        super().__init__(f"프로젝트 {self.project_id} 의 데이터 키를 찾을 수 없거나 맞지 않음")


class KeyStoreUnavailable(StoreConfigError):
    """설정한 키 저장소를 쓸 수 없음 (백엔드 없음, 폴더 권한·위치 문제 등). 다른 저장소로 넘어가지 않는다."""


class JobCancelled(Exception):
    """작업이 취소되었거나 워커가 소유권을 잃음. progress_cb 가 핸들러 안에서 던진다.

    핸들러가 잡지 않고 그대로 올려 보내야 한다.
    """


class QuotaExceeded(StoreError):
    """사용자·사이트 한도를 넘음 (T-50). ``code`` 는 API 오류 코드 (예: project_quota, job_quota), ``detail`` 은
    한도와 사용량 같은 수만 (자료 값·개인 정보 없음)."""

    def __init__(self, code: str, detail: dict | None = None) -> None:
        self.code = code
        self.detail = dict(detail or {})
        super().__init__(f"한도를 넘음: {code}")


class ServerKeyUnavailable(StoreConfigError):
    """계정 모드의 서버 키(키 저장소의 ``__server__``)가 없거나 기록된 키 id 와 맞지 않음 (T-50). 계정이 이미 있는데
    키를 잃었으면 이메일을 복호화할 수도, 이메일로 계정을 찾을 수도 없다 (새 키를 만들지 않는다)."""
