"""OpenAPI 스키마 만들기: ``python -m server.openapi`` 가 ``packages/server/openapi.json`` 을 다시 쓴다.

스키마는 앱 구조에서만 나온다 (저장소 연결·토큰 없이 만든다). 테스트가 커밋된 파일과 비교한다.
"""

from __future__ import annotations

import json
from pathlib import Path

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "openapi.json"
_SCHEMA_TOKEN = "openapi-schema-only-" + "x" * 32  # 스키마 생성용 자리표시 (요청을 받지 않음)


def schema() -> dict:
    from fastapi.openapi.utils import get_openapi

    from server import __version__
    from server.app import create_app
    from server.settings import Settings

    app = create_app(Settings(token=_SCHEMA_TOKEN), store=None)
    return get_openapi(title=app.title, version=__version__, routes=app.routes)


def schema_text() -> str:
    return json.dumps(schema(), ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def main() -> None:  # pragma: no cover
    SCHEMA_PATH.write_text(schema_text(), encoding="utf-8", newline="\n")
    print(SCHEMA_PATH.name)


if __name__ == "__main__":  # pragma: no cover
    main()
