"""내보내기 공통 도우미: 고정 시각, 결정적 zip 다시 묶기, 출력 쓰기.

openpyxl 과 python-docx 는 zip 항목 시각에 현재 시각을 쓴다. 같은 입력을 두 번 쓰면 같은
바이트가 나오도록, 저장한 zip 을 항목 순서 그대로 고정 시각(created)으로 다시 묶는다.
"""

from __future__ import annotations

import io
import os
import zipfile
from datetime import UTC, datetime

# 기본 작성 시각 (현재 시각을 쓰지 않는다). zip 형식이 표현할 수 있는 가장 이른 시각.
FIXED_CREATED = datetime(1980, 1, 1, tzinfo=UTC)

# 문서 속성의 작성자 (사용자 이름·컴퓨터 이름을 쓰지 않는다)
CREATOR = "analysis-03"


def utc(created: datetime) -> datetime:
    """created 를 UTC 시각으로 (시간대가 없으면 UTC 로 본다). zip 이 표현할 수 있어야 한다."""
    if not isinstance(created, datetime):
        raise TypeError(f"created: datetime 이어야 함 ({type(created).__name__})")
    if created.tzinfo is None:
        created = created.replace(tzinfo=UTC)
    created = created.astimezone(UTC)
    if not 1980 <= created.year <= 2107:
        raise ValueError(f"created: 1980~2107 년이어야 함 (zip 시각 범위) ({created!r})")
    return created.replace(microsecond=0)


def repack_zip(data: bytes, created: datetime) -> bytes:
    """zip 의 모든 항목을 같은 순서·내용으로, 고정 시각과 고정 속성으로 다시 묶는다."""
    stamp = utc(created)
    date_time = (stamp.year, stamp.month, stamp.day, stamp.hour, stamp.minute, stamp.second)
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w") as dst:
        for info in src.infolist():
            item = zipfile.ZipInfo(info.filename, date_time=date_time)
            item.compress_type = zipfile.ZIP_DEFLATED
            item.create_system = 0
            item.external_attr = 0
            dst.writestr(item, src.read(info.filename), compresslevel=6)
    return out.getvalue()


def write_output(data: bytes, path_or_buffer) -> None:
    """경로(str, PathLike)이면 파일로, 아니면 write() 가 있는 버퍼에 쓴다."""
    if isinstance(path_or_buffer, (str, os.PathLike)):
        with open(path_or_buffer, "wb") as fh:
            fh.write(data)
        return
    if not hasattr(path_or_buffer, "write"):
        raise TypeError("path_or_buffer: 경로 또는 write() 가 있는 바이너리 버퍼여야 함")
    path_or_buffer.write(data)
