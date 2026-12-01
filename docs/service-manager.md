# 서비스 관리 화면에서 실행하기

여러 로컬 프로젝트를 한곳에서 켜고 끄는 서비스 관리 프로그램(127.0.0.1:9000 의 Node 프로그램)에 analysis-03 을
등록하는 방법입니다. 관리 프로그램은 서비스마다 작업 폴더, 시작 명령 하나(`{port}` 를 바꿔 넣음), 환경 변수,
`preStart` 명령, 빌드 명령, 시작 제한 시간을 두고, 명령을 창 없이 띄워 stdout·stderr 를 자기 로그로 모읍니다.
포트가 열리면 "실행 중" 으로 보고(포트 없는 서비스는 PID 로 봄), 끌 때는 PID 트리를 끝내며, `http://127.0.0.1:{port}`
링크를 보여 줍니다.

analysis-03 은 이렇게 맞춥니다.

- 시작 명령은 `uv` 없이 가상 환경의 파이썬을 바로 씁니다: `".venv\Scripts\python.exe" -m server --port {port}`
  (작업 폴더 = 저장소 루트, `.env` 는 지금처럼 읽음; 셸·관리 프로그램이 준 환경 변수가 `.env` 보다 우선).
- 분석 워커는 **따로 등록하거나**(배치 A, 기본) 서버가 하위 프로세스로 함께 띄웁니다(배치 B, `--with-worker`).
- 관리 프로그램의 링크(실행 코드 없는 평범한 주소)로 열려면 `ANALYSIS03_ACCESS=local` 을 줍니다 (아래 "로컬 접속 방식").
- 로그 수준은 `--log-level {debug,info,warning,error}` (서버·워커 모두; 기본 info). 관리 프로그램의 `warn`·`trace` 는
  `levelMap` 으로 `warning`·`debug` 로 바꿉니다. 출력은 모두 stdout·stderr 이고 traceback·자료 값은 쓰지 않습니다.
- `".venv\Scripts\python.exe" -m server.migrate` (= `-m server --migrate-only`) 는 DB 마이그레이션만 하고 한국어 한
  줄(성공 `analysis-03 마이그레이션 완료: …`, 종료 코드 0 / 실패 `analysis-03 마이그레이션 실패: …`, 종료 코드 2)을
  출력합니다. `preStart` 에 쓰며, 없어도 서버·워커가 시작할 때 지금처럼 마이그레이션합니다.

## 준비 (한 번)

1. `docs/setup-windows.md` 의 1~2번 (데이터베이스, `.env`).
2. 관리 프로그램의 Python 3.14 에 uv 를 설치합니다: `"{PY314}" -m pip install uv` (빌드 명령이 `"{PY314}" -m uv` 로
   가상 환경 `.venv` 를 만듭니다).
3. 관리 화면에서 빌드(`build`)를 한 번 실행합니다 (가상 환경 + 화면 빌드 `web\dist`). 저장소를 새로 받을 때마다 다시.

## 배치 A (기본): 서버 `a03` + 워커 `a03w` 두 항목

쇼핑몰 프로젝트의 프런트엔드·백엔드처럼 서버와 워커를 따로 등록합니다. 아래 두 항목을 그대로 붙여 넣습니다.

```json
[
  {
    "id": "a03",
    "name": "analysis-03",
    "desc": "사회과학 계량통계 분석 (화면 + API 서버)",
    "type": "process",
    "port": 8765,
    "protocol": "tcp",
    "http": true,
    "cwd": "{WORKS}\\analysis-03",
    "preStart": [
      "\".venv\\Scripts\\python.exe\" -m server.migrate"
    ],
    "start": "\".venv\\Scripts\\python.exe\" -m server --port {port}",
    "env": {
      "PATH+": "{NODE}",
      "ANALYSIS03_ACCESS": "local",
      "npm_config_cache": "{WORKS}\\_npm-cache"
    },
    "dependsOn": [
      "stck-db"
    ],
    "enabled": true,
    "startTimeout": 120,
    "levelArgs": "--log-level {level}",
    "levelMap": {
      "warn": "warning",
      "trace": "debug"
    },
    "build": "\"{PY314}\" -m uv sync --locked && cd web && call \"{NODE}\\npm.cmd\" ci --no-audit --no-fund && call \"{NODE}\\npm.cmd\" run build",
    "buildTimeout": 900,
    "note": "분석 워커는 a03w 로 따로 실행. 빌드 전 한 번: \"{PY314}\" -m pip install uv. ANALYSIS03_ACCESS=local 을 지우면 실행 코드 주소 방식(주소는 로그 보기에서)."
  },
  {
    "id": "a03w",
    "name": "analysis-03 워커",
    "desc": "analysis-03 의 분석·업로드 읽기 작업 실행 (화면 없음)",
    "type": "process",
    "port": null,
    "cwd": "{WORKS}\\analysis-03",
    "start": "\".venv\\Scripts\\python.exe\" -m server.worker",
    "dependsOn": [
      "stck-db"
    ],
    "enabled": true,
    "startTimeout": 120,
    "levelArgs": "--log-level {level}",
    "levelMap": {
      "warn": "warning",
      "trace": "debug"
    },
    "note": "데이터베이스만 있으면 됨 (a03 서버를 다시 시작해도 계속 돎). 빌드는 a03 의 build 가 함께 함."
  }
]
```

- `a03` (서버): 화면과 API. `http: true` 라 관리 화면에 `http://127.0.0.1:8765` 링크가 나옵니다. 워커가 꺼져 있어도
  서버는 동작합니다 — 다만 분석과 업로드 읽기는 워커가 해야 하므로, 작업이 10초 넘게 기다리는데 워커가 15초 넘게
  보이지 않으면 화면(업로드 읽는 중, 측정 모형·분석 실행 화면)에 "분석 워커가 꺼져 있습니다 — 서비스 관리 화면에서
  워커를 켜세요" 가 나옵니다. `GET /api/v1/health` 는 `"worker": "external"` 와 `worker_seen_s` (어느 워커든 마지막
  생존 기록 뒤 지난 초, 기록이 없으면 `null`) 를 돌려줍니다.
- `a03w` (워커): 포트가 없으므로 `port: null`, `http` 없음 (관리 프로그램이 PID 로 추적). 데이터베이스만 있으면 되므로
  `a03` 를 다시 시작해도 계속 돕니다. 시작하면 `분석 워커가 시작되었습니다. …` 한 줄, 작업마다 `작업 시작: 분석 3f2a9c1b`
  / `작업 끝남: 분석 3f2a9c1b (2.4초)` 한 줄씩(자료 값 없음; `--log-level warning` 이상이면 작업 줄은 나오지 않음)을
  stdout 에 씁니다. 5초마다 생존 시각을 DB 에 기록합니다(표 `worker_heartbeat`, 행 하나, 시각만).
  관리 프로그램이 PID 트리를 끝내면 그대로 끝나며, 계산 중이던 작업은 기록되지 않고 다음 워커가 2분 뒤
  (`requeue_stale`) 다시 맡습니다. 빌드는 `a03` 의 `build` 가 함께 하므로 워커에는 없습니다.
- 워커를 두 개 이상 켜도 작업은 한 번씩만 실행됩니다 (작업 큐가 `FOR UPDATE SKIP LOCKED`).

## 배치 B (한 항목): 서버가 워커를 함께 실행

```json
{
  "id": "a03",
  "name": "analysis-03",
  "desc": "사회과학 계량통계 분석 (서버 + 분석 워커 한 프로세스 트리)",
  "type": "process",
  "port": 8765,
  "protocol": "tcp",
  "http": true,
  "cwd": "{WORKS}\\analysis-03",
  "preStart": [
    "\".venv\\Scripts\\python.exe\" -m server.migrate"
  ],
  "start": "\".venv\\Scripts\\python.exe\" -m server --with-worker --port {port}",
  "env": {
      "PATH+": "{NODE}",
      "ANALYSIS03_ACCESS": "local",
      "npm_config_cache": "{WORKS}\\_npm-cache"
    },
  "dependsOn": [
    "stck-db"
  ],
  "enabled": true,
  "startTimeout": 120,
  "levelArgs": "--log-level {level}",
  "levelMap": {
    "warn": "warning",
    "trace": "debug"
  },
  "build": "\"{PY314}\" -m uv sync --locked && cd web && call \"{NODE}\\npm.cmd\" ci --no-audit --no-fund && call \"{NODE}\\npm.cmd\" run build",
  "buildTimeout": 900,
  "note": "분석 워커는 서버의 하위 프로세스 (--with-worker). 빌드 전 한 번: \"{PY314}\" -m pip install uv. ANALYSIS03_ACCESS=local 을 지우면 실행 코드 주소 방식(주소는 로그 보기에서)."
}
```

- `--with-worker`: 서버가 워커를 자기 하위 프로세스로 띄웁니다 (같은 환경 변수, 같은 작업 폴더, 같은 로그). 워커가
  죽으면 1·2·4·8·16… 초(최대 60초) 뒤 다시 띄우고, 10분 안에 다시 시작이 5번을 넘으면 그만두고 오류 한 줄을 남기며
  `GET /api/v1/health` 의 `worker` 가 `"down"` 이 됩니다 (평소 `"up"`). 서버가 끝나면 — Ctrl+C, 정상 종료, 강제 종료,
  PID 트리 종료(`taskkill /T`) 모두 — 워커도 끝납니다 (워커는 서버가 쥔 파이프가 닫히면 끝남).
- 두 항목 배치와 달리 서버를 다시 시작하면 워커도 다시 시작합니다.

## 선택 줄

- `preStart` (마이그레이션): 없어도 됩니다 (시작할 때도 마이그레이션). 실패하면 관리 로그에 한 줄 이유가 남습니다.
- `env` 의 `PATH+={NODE}`, `npm_config_cache=…`: 빌드(npm)에만 필요합니다. 실행에는 필요 없습니다.
- `env` 의 `ANALYSIS03_ACCESS=local`: 지우면 예전의 실행 코드 방식입니다. 그때는 관리 화면의 링크로는 열 수 없고,
  관리 화면의 로그 보기에서 서버가 출력한 `http://127.0.0.1:8765/#launch=…` 주소를 찾아 5분 안에 한 번 엽니다.
- `levelArgs`·`levelMap`: 로그 수준을 바꾸지 않으면 없어도 됩니다 (기본 info).
- `dependsOn`: 관리 프로그램에 등록한 PostgreSQL 서비스의 id (여기서는 `stck-db`). PostgreSQL 을 따로 켜 둔다면 지웁니다.
- 포트 8765 는 제안입니다. 바꾸면 `port` 만 고칩니다 (`--port {port}` 가 `.env` 의 `PORT` 보다 우선).

## 로컬 접속 방식 (`ANALYSIS03_ACCESS=local`) — 혼자 쓰는 PC 에서만

관리 프로그램은 창 없이 띄운 서버가 콘솔에 출력하는 일회용 실행 코드를 보여 줄 수 없고, 링크에 실을 수도 없습니다.
그래서 `local` 에서는 링크로 연 화면이 실행 코드 없이 `POST /api/v1/session` `{"mode": "local"}` 로 이번 시작의 세션
토큰을 받습니다. 서버는 다음을 모두 만족할 때만 줍니다: 설정이 `local`; Host 머리글이 `127.0.0.1:<포트>` 또는
`localhost:<포트>`; `Origin` 이 서버 자신의 출처와 같음(또는 `Origin` 이 없고 `Sec-Fetch-Site` 가 `same-origin`·`none`);
`Origin` 과 함께 온 `Sec-Fetch-Site` 는 `same-origin`; 본문 JSON. 그 밖에는 403 입니다. 토큰은 지금처럼 시작할 때마다
새로 만들고, 화면은 메모리와 그 탭의 sessionStorage 에만 둡니다. 서버를 다시 시작한 뒤 열려 있던 탭에서는
"접속이 끝났습니다" 화면의 **다시 접속** 을 누르면 새 세션을 받습니다.

**절충**: `local` 에서는 이 PC 에서 127.0.0.1:<포트> 에 접속할 수 있는 **모든 프로그램과 다른 Windows 사용자 계정**도
(머리글을 꾸며) 세션을 얻을 수 있습니다. 웹사이트는 못 합니다 — 브라우저가 다른 사이트의 요청에 진짜 `Origin`·
`Sec-Fetch-Site` 를 붙이고(동일 출처 정책), 이름을 바꿔치기한 주소(DNS 재바인딩)는 Host 검사에서 막힙니다. 그러니
혼자 쓰는 PC 에서만 씁니다. 서버는 `local` 로 시작할 때 경고 한 줄을 출력하고, `GET /api/v1/meta` 는 `"access": "local"`
을, 화면 오른쪽 아래에는 "로컬 접속 모드" 배지(설명은 마우스를 올리거나 키보드 초점)를 보여 줍니다. 기본값은 `launch`
(일회용 실행 코드)입니다.

## 계정 모드로 공개하기 (`ACCESS=accounts`; Cloudflare Tunnel)

인터넷에 내놓는 다중 사용자 모드도 **같은 두 서비스**(서버 `a03`, 워커 `a03w`)로 등록합니다. 다른 점은 설정이 모두
저장소 폴더의 **`.env`** 에 있고 관리 프로그램의 JSON 에는 넣지 않는다는 것입니다 — `ACCESS=accounts`,
`PUBLIC_ORIGIN`, `SESSION_PEPPER`, `RESEND_API_KEY`, `MAIL_FROM`, `ADMIN_EMAILS`, `TRUSTED_IP_HEADER`, (선택)
`TURNSTILE_SITE_KEY`·`TURNSTILE_SECRET` 은 비밀이거나 운영 설정이라 관리 프로그램의 설정 파일(백업·공유될 수 있음)에
두지 않습니다 (`docs/accounts.md` 의 "공개하기 전에 운영자가 할 일"). 서버와 워커는 같은 작업 폴더에서 시작하므로 같은
`.env` 를 읽습니다. **`env` 에 `ANALYSIS03_ACCESS` 를 넣지 않습니다** (넣으면 `.env` 의 `ACCESS` 보다 우선해 계정 모드가
꺼질 수 있음).

```json
[
  {
    "id": "a03",
    "name": "analysis-03",
    "desc": "사회과학 계량통계 분석 (계정 모드 화면 + API 서버)",
    "type": "process",
    "port": 8765,
    "protocol": "tcp",
    "http": true,
    "subdomain": "a03",
    "cwd": "{WORKS}\\analysis-03",
    "preStart": [
      "\".venv\\Scripts\\python.exe\" -m server.migrate"
    ],
    "start": "\".venv\\Scripts\\python.exe\" -m server --port {port}",
    "env": {
      "PATH+": "{NODE}",
      "npm_config_cache": "{WORKS}\\_npm-cache"
    },
    "dependsOn": [
      "stck-db"
    ],
    "enabled": true,
    "startTimeout": 120,
    "levelArgs": "--log-level {level}",
    "levelMap": {
      "warn": "warning",
      "trace": "debug"
    },
    "build": "\"{PY314}\" -m uv sync --locked && cd web && call \"{NODE}\\npm.cmd\" ci --no-audit --no-fund && call \"{NODE}\\npm.cmd\" run build",
    "buildTimeout": 900,
    "note": "계정 모드: 설정은 .env (ACCESS=accounts, PUBLIC_ORIGIN 등). 분석 워커는 a03w. 공개 주소는 Cloudflare Tunnel → http://127.0.0.1:8765."
  },
  {
    "id": "a03w",
    "name": "analysis-03 워커",
    "desc": "analysis-03 의 분석·업로드 읽기 작업 실행 (화면 없음; 계정 모드에서는 작업마다 하위 프로세스)",
    "type": "process",
    "port": null,
    "cwd": "{WORKS}\\analysis-03",
    "start": "\".venv\\Scripts\\python.exe\" -m server.worker",
    "dependsOn": [
      "stck-db"
    ],
    "enabled": true,
    "startTimeout": 120,
    "levelArgs": "--log-level {level}",
    "levelMap": {
      "warn": "warning",
      "trace": "debug"
    },
    "note": "계정 모드 설정은 a03 과 같은 .env 에서 읽음."
  }
]
```

- `subdomain`: 관리 프로그램이 공개 링크를 만들 때 쓰는 하위 도메인 이름입니다 (`a03` → `https://a03.<내 도메인>`).
  `.env` 의 `PUBLIC_ORIGIN` 과 **같은 호스트**여야 합니다 (다르면 서버의 Host·Origin 검사가 요청을 거부). Cloudflare
  Tunnel 의 공개 호스트 이름도 같은 이름 → `http://127.0.0.1:8765` 로 둡니다. 관리 프로그램이 이 필드를 어떻게 쓰는지는
  관리 프로그램 쪽 설정을 따릅니다 (이 저장소에서는 확인하지 못함).
- 관리 화면의 `http://127.0.0.1:8765` 링크도 열리지만, 계정 모드의 쿠키·Origin 검사는 `PUBLIC_ORIGIN` 기준이므로
  로그인은 공개 주소로 합니다.
- 시작 줄: 서버는 `analysis-03 (계정 모드): https://…` 한 줄을 출력합니다 (실행 코드 주소는 없음). 필요한 값이 없거나
  약하면 시작하지 않고 한국어 이유 한 줄을 남기므로 관리 화면의 로그 보기에서 확인합니다.
- 배치 B (`--with-worker`) 도 같은 방식으로 쓸 수 있습니다 (`env` 에 `ANALYSIS03_ACCESS` 를 넣지 않음).
- 공개하기 전에 `docs/accounts.md` 의 **"공개 전 확인"** 을 차례대로 합니다.

## 확인하지 못한 것 (Windows)

이 저장소의 시험은 리눅스에서 돕니다. Windows 의 PID 트리 종료(`taskkill /T`), 창 없는 시작(워커가 창을 만들지 않는지),
`.venv\Scripts\python.exe` 경로(가상 환경의 `python.exe` 는 실제 파이썬을 하위 프로세스로 띄우는 실행기)는 실제
Windows 에서 확인하지 않았습니다. 막히면 관리 화면의 로그 줄을 그대로 알려 주세요.
