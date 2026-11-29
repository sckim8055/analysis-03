"""repro: 재현 패키지 (분석용 .sav + SPSS/PROCESS 신택스 + 설정).

사용자가 SPSS 22 + PROCESS 4.3.1 에서 실행해 우리 엔진과 같은 숫자를 얻도록 하는 zip 을 만든다.
- ``build_package(sample, analyses=…, scores=…, engine_version=…, generated_at=…)`` → zip 바이트
- ``validate_syntax(text)``: 생성 신택스의 허용 목록 검사 (실패하면 SyntaxCheckError)
- 신택스 생성기: ``repro.syntax`` (순수 함수)

보안: 사용자 문자열은 신택스에 코드로 들어가지 않는다. 변수는 생성 별칭(v0001, r0001, s0001)으로만
가리키고, 라벨은 작은따옴표 리터럴(제어 문자 제거, 120 바이트 제한)로만 들어간다.
pandas 는 ``repro.savfile`` 에서만 import 한다 (그래서 여기서는 savfile 을 늦게 불러온다).
"""

from repro.aliases import AliasMap
from repro.check import ALLOWED_COMMANDS, split_commands, validate_syntax
from repro.errors import ReproError, SyntaxCheckError
from repro.literals import clean_text, quote, spss_number, truncate_utf8
from repro.syntax import ANALYSIS_TYPES, analysis_commands, normalize_request

__version__ = "0.1.0"


def build_files(sample, **kwargs):
    from repro.package import build_files as _build_files

    return _build_files(sample, **kwargs)


def build_package(sample, **kwargs):
    from repro.package import build_package as _build_package

    return _build_package(sample, **kwargs)


__all__ = [
    "ALLOWED_COMMANDS",
    "ANALYSIS_TYPES",
    "AliasMap",
    "ReproError",
    "SyntaxCheckError",
    "analysis_commands",
    "build_files",
    "build_package",
    "clean_text",
    "normalize_request",
    "quote",
    "spss_number",
    "split_commands",
    "truncate_utf8",
    "validate_syntax",
]
