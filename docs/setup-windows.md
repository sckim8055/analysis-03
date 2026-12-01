# Windows PC 에서 실행하기

이 문서는 개발 PC(Windows)에서 analysis-03 을 처음 실행하는 순서입니다. 아직 테스트 단계이며,
`tools\run-local.ps1` 은 Windows 에서 실제로 돌려 본 적이 없습니다(리눅스에서 만든 스크립트). 막히는 곳이
있으면 화면에 나온 문구를 그대로 알려 주세요.

## 0. 준비물

- Python 3.14, [uv](https://docs.astral.sh/uv/), Node.js 22 이상, PostgreSQL 16 (이미 설치된 것 사용)
- 저장소: `git clone https://github.com/sckim8055/analysis-03.git` (받아 둔 폴더가 있으면 `git pull`)

## 1. 데이터베이스 만들기 (한 번만)

PostgreSQL 에 이 프로그램 전용 데이터베이스와 사용자를 만듭니다. `psql` 로 접속해서:

```sql
CREATE ROLE analysis03 LOGIN PASSWORD '직접 정한 암호';
CREATE DATABASE analysis03 OWNER analysis03;
```

암호는 본인만 알고 있어야 합니다. 문서·채팅·저장소 어디에도 적지 마세요.

## 2. `.env` 파일 만들기 (한 번만)

저장소 루트의 `.env.example` 을 같은 폴더에 `.env` 로 복사하고 값을 채웁니다. `.env` 는 git 이 무시하므로 올라가지 않습니다.
형식은 다른 프로젝트와 같습니다(한 줄에 `이름=값`, `#` 줄은 설명, 값에 공백이 있으면 큰따옴표).

```
PORT=8765
DATABASE_URL=postgres://analysis03:직접 정한 암호@localhost:5432/analysis03
PG_BIN=F:\works\tools\pgsql16\bin
KEYSTORE=windows
```

- `DATABASE_URL` 의 포트는 PC 의 PostgreSQL 포트로 맞춥니다(기본 5432). 암호에 `@ : / #` 가 있으면 `%40 %3A %2F %23` 으로 적습니다.
- `KEYSTORE=windows` 는 프로젝트별 암호화 키를 Windows 자격 증명 관리자에 둔다는 뜻입니다.
  키를 잃으면 그 프로젝트 자료는 복구할 수 없습니다. 백업 방법은 `docs/backup.md` 에 있습니다.
- 서버·워커·백업 도구가 이 파일을 직접 읽습니다. 셸에 같은 이름의 환경 변수(`ANALYSIS03_DSN` 등)가 있으면 그쪽이 우선입니다.
- 비밀값은 대화창·메일·git 어디에도 붙여 넣지 마세요.

## 3. 설치와 화면 빌드

저장소 루트의 PowerShell 에서:

```powershell
uv sync --locked
cd web
npm ci
npm run build
cd ..
```

저장소를 새로 받을 때마다(`git pull` 뒤) 이 단계를 다시 실행합니다.

## 4. 실행

서비스 관리 화면에 등록해 쓰려면 아래 "서비스 관리 화면에서 실행" 을 보세요. 직접 실행할 때는:

```powershell
.\tools\run-local.ps1
```

- 창 하나(제목 **analysis-03**)에서 서버와 분석 워커가 함께 돕니다 (`python -m server --with-worker`; 워커는 서버의
  하위 프로세스라 따로 창이 뜨지 않습니다). 워커가 멈추면 서버가 다시 띄웁니다.
- `http://127.0.0.1:8765/#launch=...` 주소가 한 번 출력되고, 이어서 "서버가 시작되었습니다. 이 창은 닫지 마세요
  (끝내려면 Ctrl+C)." 와 "분석 워커가 시작되었습니다 (서버가 함께 관리)." 가 나옵니다. 주소 전체를 브라우저에 붙여
  넣습니다. 이 주소는 **한 번만, 5분 안에만** 열 수 있습니다(일회용 실행 코드). 다시 열려면 서버를 다시 시작합니다.
  포트를 이미 다른 프로그램이 쓰고 있으면 주소 대신 "포트를 쓸 수 없음" 이 출력되고 서버는 끝납니다.
- 분석이 돌 때마다 `작업 시작: 분석 3f2a9c1b` / `작업 끝남: 분석 3f2a9c1b (2.4초)` 처럼 한 줄씩 나옵니다
  (자료 값은 나오지 않습니다).
- `INFO uvicorn.access ...` 같은 줄은 요청 기록일 뿐 오류가 아닙니다. 진짜 문제는 `WARNING` 또는 `ERROR` 로 시작하는
  줄로 나옵니다.
- 스크립트 실행이 막히면(실행 정책) 한 번만 `Set-ExecutionPolicy -Scope Process RemoteSigned` 를 실행합니다.
- 끝낼 때: 이 창에서 Ctrl+C → "분석 워커를 끝냈습니다." 와 "서버를 끝냈습니다." 가 나옵니다. 계산 중인 분석이
  있으면 워커가 최대 몇 초 기다린 뒤 끝나며, 끝나지 못한 분석은 다음 실행 때 다시 계산됩니다.

## 서비스 관리 화면에서 실행

여러 로컬 프로젝트를 띄우는 서비스 관리 프로그램(127.0.0.1:9000)에 등록하는 방법, 붙여 넣을 등록 항목(서버·워커를
따로 두는 기본 배치와 한 항목 배치), 로컬 접속 방식(`ACCESS=local`)의 절충은 [`docs/service-manager.md`](service-manager.md)
에 있습니다. 등록해 두면 `uv` 없이 가상 환경의 파이썬(`.venv\Scripts\python.exe`)으로 바로 시작합니다.

## 5. 처음 확인할 것

1. 프로젝트를 하나 만들고 `golden\synthetic\s1\syn_a.sav`(합성 자료)를 올려 1단계부터 9단계까지 진행해 봅니다.
2. Windows "자격 증명 관리자 → Windows 자격 증명 → 일반 자격 증명" 에 `analysis-03` 항목이 생겼는지 봅니다.
3. 프로젝트를 지우면 그 항목도 사라지는지 봅니다.

## 문제가 생기면

| 화면 문구 | 원인 |
|---|---|
| `.env 파일이 없습니다` / `DSN 없음` | 2번의 `.env` 가 없거나 `DATABASE_URL` 줄이 비어 있음 |
| `데이터베이스에 연결할 수 없음` | PostgreSQL 이 꺼져 있거나 포트·암호가 다름 |
| `키 저장소를 쓸 수 없음` | `ANALYSIS03_KEYSTORE` 값 확인 (Windows 에서는 `windows`) |
| 브라우저에 "서버가 출력한 주소로 여세요" | 주소의 `#launch=...` 부분이 빠졌거나, 이미 한 번 썼거나 5분이 지남 → 서버를 다시 시작 |
| 분석이 "대기" 에서 넘어가지 않음 / 화면에 "분석 워커가 꺼져 있습니다" | 워커가 돌지 않음 → 4번을 다시 실행하거나, 서비스 관리 화면에서 워커(`a03w`)를 켬 |
