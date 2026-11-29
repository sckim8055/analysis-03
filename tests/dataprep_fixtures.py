"""dataprep 테스트용 작은 파일 만들기 (모두 tmp_path 에 쓰고 저장소에 커밋하지 않음).

- write_sav: 값 라벨·변수 라벨이 있는 최소 SPSS .sav (비압축) 를 직접 만든다.
  pandas 없이 pyreadstat.write_sav 를 쓸 수 없어서, 형식 문서(레코드 1·2·3·4·7·999)대로
  숫자 변수와 8바이트 이하 문자열 변수만 지원한다. 인코딩은 레코드 7 의 하위 유형 3
  (코드 페이지)과 20 (인코딩 이름)에 적는다.
- FakeOpener: 구글 시트 내려받기 테스트용 가짜 opener (네트워크 없음).
"""

from __future__ import annotations

import io
import struct
import sys

SYSMIS = -sys.float_info.max
_CODEPAGES = {"UTF-8": 65001, "CP949": 949, "EUC-KR": 949}


def _pad(data: bytes, size: int, fill: bytes = b" ") -> bytes:
    assert len(data) <= size, (data, size)
    return data + fill * (size - len(data))


def _round_up(n: int, k: int) -> int:
    return (n + k - 1) // k * k


def write_sav(path, variables: list[dict], rows: list[list], *, encoding: str = "UTF-8") -> None:
    """variables: [{"name", "type": "numeric"|"string", "label"?, "value_labels"?}], rows: 케이스 목록.

    숫자 결측은 None. 이름은 ASCII 8자 이하, 문자열 값은 인코딩 후 8바이트 이하.
    """
    enc = {"UTF-8": "utf-8", "CP949": "cp949", "EUC-KR": "euc_kr"}[encoding]
    out = io.BytesIO()
    w = out.write
    i32 = lambda v: struct.pack("<i", v)  # noqa: E731
    f64 = lambda v: struct.pack("<d", v)  # noqa: E731

    # 1) 머리글 레코드
    w(b"$FL2")
    w(_pad(b"@(#) SPSS DATA FILE dataprep test", 60))
    w(i32(2))  # layout code
    w(i32(len(variables)))  # nominal case size (변수마다 8바이트 한 칸)
    w(i32(0))  # 비압축
    w(i32(0))  # 가중치 없음
    w(i32(len(rows)))
    w(f64(100.0))
    w(b"01 Jan 26")
    w(b"00:00:00")
    w(_pad(b"", 64))
    w(b"\0\0\0")

    # 2) 변수 레코드
    for var in variables:
        name = var["name"].encode("ascii")
        is_str = var.get("type") == "string"
        fmt = (1 << 16) | (8 << 8) if is_str else (5 << 16) | (8 << 8) | 2
        label = var.get("label")
        w(i32(2))
        w(i32(8 if is_str else 0))
        w(i32(1 if label else 0))
        w(i32(0))
        w(i32(fmt))
        w(i32(fmt))
        w(_pad(name.upper(), 8))
        if label:
            lb = label.encode(enc)
            w(i32(len(lb)))
            w(_pad(lb, _round_up(len(lb), 4)))

    # 3·4) 값 라벨 레코드 (숫자 변수만)
    for index, var in enumerate(variables, start=1):
        labels = var.get("value_labels")
        if not labels:
            continue
        w(i32(3))
        w(i32(len(labels)))
        for value, text in labels.items():
            lb = text.encode(enc)
            w(f64(float(value)))
            w(bytes([len(lb)]))
            w(_pad(lb, _round_up(len(lb) + 1, 8) - 1))
        w(i32(4))
        w(i32(1))
        w(i32(index))

    # 7) 확장 레코드: 정수 정보(코드 페이지), 실수 정보, 긴 변수 이름, 인코딩 이름
    w(i32(7) + i32(3) + i32(4) + i32(8))
    for v in (22, 0, 0, -1, 1, 1, 2, _CODEPAGES[encoding]):
        w(i32(v))
    w(i32(7) + i32(4) + i32(8) + i32(3))
    w(f64(SYSMIS) + f64(sys.float_info.max) + f64(-sys.float_info.max))
    long_names = "\t".join(f"{v['name'].upper()}={v['name']}" for v in variables).encode("ascii")
    w(i32(7) + i32(13) + i32(1) + i32(len(long_names)))
    w(long_names)
    enc_name = encoding.encode("ascii")
    w(i32(7) + i32(20) + i32(1) + i32(len(enc_name)))
    w(enc_name)

    # 999) 사전 끝
    w(i32(999) + i32(0))

    # 자료
    for row in rows:
        for var, value in zip(variables, row):
            if var.get("type") == "string":
                w(_pad((value or "").encode(enc), 8))
            else:
                w(f64(SYSMIS if value is None else float(value)))
    with open(path, "wb") as fh:
        fh.write(out.getvalue())


class FakeResponse:
    def __init__(self, status=200, headers=None, body=b"", chunk=None):
        self.status = status
        self.headers = dict(headers or {})
        self._body = io.BytesIO(body)
        self._chunk = chunk
        self.closed = False

    def read(self, n=-1):
        if self._chunk is not None and (n < 0 or n > self._chunk):
            n = self._chunk
        return self._body.read(n)

    def close(self):
        self.closed = True


class FakeOpener:
    """URL → FakeResponse 사전. 호출 기록(url, timeout)을 남긴다. 없는 URL 이면 AssertionError."""

    def __init__(self, responses: dict):
        self.responses = responses
        self.calls: list[tuple[str, float]] = []

    def __call__(self, url, timeout):
        self.calls.append((url, timeout))
        if url not in self.responses:
            raise AssertionError(f"예상하지 않은 URL 을 열려 함: {url}")
        return self.responses[url]
