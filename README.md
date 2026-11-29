# analysis-03

설문 기반 사회과학 계량통계 플랫폼 저장소입니다.

## 요구 사항

- Python 3.14
- [uv](https://docs.astral.sh/uv/)

## 설치

저장소 루트에서 실행합니다. 가상환경은 저장소 안의 `.venv` 에 만들어집니다.

```sh
uv python install 3.14
uv sync --locked
```

`uv sync` 후에는 `statcore` 패키지(`packages/statcore`)를 바로 import 할 수 있습니다.

## 테스트

```sh
uv run pytest -q
```

## 응답 데이터 파일 커밋 차단

`.sav .zsav .por .xlsx .xls .csv .tsv .spv` 파일(대소문자 무시)은
`golden/synthetic/` 밖에서는 커밋할 수 없습니다.

- 실제 응답 데이터 기반 골든셋은 `golden/real/` 에 두며, 이 폴더는 git 이 무시합니다(로컬 전용).
- 합성 골든셋만 `golden/synthetic/` 에 커밋합니다.

pre-commit 훅 설치 (clone 후 한 번):

```sh
uv run python tools/install_hooks.py
```

직접 검사:

```sh
uv run python tools/check_no_data.py            # 추적 중인 파일 전체
uv run python tools/check_no_data.py --staged   # 스테이징된 파일
uv run python tools/check_no_data.py a.sav b.py # 지정한 파일
```

훅은 `--no-verify` 로 건너뛸 수 있으므로 CI 에서도 같은 검사를 실행합니다.

## 줄바꿈

- 텍스트 파일은 LF 로 저장됩니다.
- SPSS 신택스(`.sps`)는 CRLF 를 유지합니다.
