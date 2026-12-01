"""약관·개인정보 처리방침 (T-50): ``docs/legal/terms.ko.md`` 와 ``privacy.ko.md`` 를 읽어 버전 id 와 함께 낸다.

버전 id = 두 파일 내용(줄바꿈 LF 로 통일)의 SHA-256 앞 16자. 문서를 고치면 버전이 바뀌고, 가입은 지금 버전에
동의해야 한다 (``terms_version``).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

DEFAULT_DIR = Path(__file__).resolve().parents[5] / "docs" / "legal"
FILES = ("terms.ko.md", "privacy.ko.md")


class LegalMissing(RuntimeError):
    """약관 파일이 없음 (계정 모드는 시작하지 않는다)."""


@dataclass(frozen=True)
class LegalTexts:
    version: str
    terms: str
    privacy: str


def load(directory: Path | None = None) -> LegalTexts:
    folder = Path(directory) if directory is not None else DEFAULT_DIR
    texts = []
    for name in FILES:
        try:
            texts.append((folder / name).read_text(encoding="utf-8").replace("\r\n", "\n"))
        except OSError:
            raise LegalMissing(f"약관 파일이 없음: docs/legal/{name}") from None
    digest = hashlib.sha256(("\x00".join(texts)).encode("utf-8")).hexdigest()[:16]
    return LegalTexts(digest, texts[0], texts[1])
