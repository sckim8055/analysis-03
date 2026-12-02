# analysis-03 웹 화면 (web/)

사회과학 계량통계 플랫폼의 브라우저 화면입니다. React 19 + TypeScript(strict) + Vite,
라우팅 `react-router-dom`, 서버 상태 `@tanstack/react-query`, UI 키트 없이 자체 컴포넌트와 CSS 변수
(`src/styles/tokens.css`)로 만듭니다. 화면 문자열은 모두 `src/i18n/ko.ts` 에 있습니다.

이 디렉터리는 uv 작업 공간(파이썬 패키지)에 속하지 않습니다.

## 원칙

- 화면은 통계를 계산·반올림·재형식화하지 않습니다. 결과 표의 수는 서버가 만든 문자열을 그대로 보여 줍니다.
  ESLint 가 `src/` 에서 `toFixed`, `toPrecision`, `toLocaleString`, `Math.round`, `Intl.NumberFormat`,
  `parseFloat` 를 막고, 행 수·파일 크기·진행률만 다루는 `src/lib/counts.ts` 만 예외입니다.
- 시작 흐름 (T-43): 서버는 `http://127.0.0.1:<포트>/#launch=<일회용 실행 코드>` 를 한 번 출력합니다. 화면은 시작하자마자
  주소 조각에서 코드를 읽어 `history.replaceState` 로 지우고, `POST /api/v1/session` (토큰 없이, 본문 `{"code"}`)으로
  이번 서버 시작의 세션 토큰과 바꿉니다 (`src/api/session.ts`). 코드는 한 번만, 5분 안에만 쓸 수 있으며, 거절되면
  (401 `invalid_launch_code`) 서버를 다시 시작하고 새 주소를 열라는 화면이 나옵니다. 개발 모드(`ANALYSIS03_DEV=1`)
  서버의 예전 `#token=` 도 받지만 둘 다 있으면 `launch` 를 씁니다.
- 로컬 접속 방식 (F9): 주소 조각에 실행 코드도, 저장된 토큰도 없으면 `POST /api/v1/session` `{"mode": "local"}` 을 한 번
  보냅니다. 서버가 `ANALYSIS03_ACCESS=local` 이면 같은 출처의 화면에 토큰을 주고, `launch` 방식이면 403 `local_access_off`
  → "서버가 출력한 주소로 여세요" 화면입니다. local 서버에서는 오른쪽 아래에 "로컬 접속 모드" 배지가 늘 보입니다
  (`docs/service-manager.md`). 작업이 큐에서 10초 넘게 기다리고 워커가 15초 넘게 보이지 않으면 (`GET /health` 의
  `worker`·`worker_seen_s`) "분석 워커가 꺼져 있습니다" 안내가 나옵니다.
- 토큰은 메모리와 `sessionStorage`(`analysis03.token`)에만 둡니다 (같은 탭을 새로 고치면 다시 씀; 새 탭은 새 실행 주소가
  필요). 요청에는 `Authorization: Bearer` 머리글로만 보냅니다 (쿼리 문자열·로그·오류 보고에 넣지 않음). 코드도 토큰도
  콘솔에 쓰지 않습니다.
- 브라우저 저장소에는 그 토큰 하나만 둡니다. 서버 응답에서 온 값은 저장하지 않으며, 예전 판이 `localStorage` 에 남긴
  `analysis03.ws.*` 항목은 앱 시작 때 지웁니다 (`src/lib/workspace.ts`; 저장소 시험이 쓰는 곳을 확인).
- `dangerouslySetInnerHTML`·`eval`·인라인 스크립트를 쓰지 않습니다. 서버 문자열과 파일 이름은 글자로만 그립니다.
  빌드한 `index.html` 에는 `script-src 'self'` CSP 가 들어갑니다. 외부 링크는 없습니다.
- 모든 API 호출은 `src/api/client.ts` 하나를 지나며, 서버 오류 형식 `{"error": {code, message, detail}}` 을
  한국어 문구로 바꿉니다 (모르는 코드는 코드를 그대로 보여 줌).

## 설치

Node 22 이상이 필요합니다.

```sh
cd web
npm ci
```

## 개발 (로컬 API 에 프록시)

1. 저장소 루트에서 API 서버를 띄웁니다 (데이터베이스 접속 문자열은 셸 환경 변수로만 줍니다).

   ```sh
   uv sync --locked
   export ANALYSIS03_DSN="…"        # 셸에서만 설정, 파일에 쓰지 않음
   uv run python -m server          # 127.0.0.1:8765, 접속 주소 http://127.0.0.1:8765/#launch=… 를 한 번 출력
   ```

2. 다른 셸에서 Vite 개발 서버를 띄웁니다. `/api` 요청은 `http://127.0.0.1:8765` 로 넘깁니다
   (Host 머리글을 서버 허용 목록에 맞게 바꿈).

   ```sh
   cd web
   npm run dev                      # http://127.0.0.1:5173
   ```

3. 서버가 출력한 주소의 포트만 5173 으로 바꿔 5분 안에 엽니다: `http://127.0.0.1:5173/#launch=…`.
   실행 코드는 곧바로 주소에서 지워지고 세션 토큰으로 바뀝니다. 코드 없이 열면 안내 화면이 나옵니다.

## 빌드

```sh
npm run build
```

`web/dist` 에 해시가 붙은 자산이 만들어집니다. 소스맵은 만들지 않으며, `scripts/check-dist.mjs` 가 소스맵·
해시 없는 자산·이 기계의 절대 경로가 없는지 검사합니다. `npm run preview` 로 빌드 결과를 프록시와 함께 볼 수 있습니다.

## 검사

```sh
npm run typecheck      # tsc
npm run lint           # ESLint (typescript-eslint)
npm run format:check   # Prettier
npm test               # vitest + @testing-library/react + msw
npm run check:api      # src/api/schema.d.ts 가 packages/server/openapi.json 과 같은지
```

API 계약이 바뀌면 `npm run gen:api` 로 `src/api/schema.d.ts` 를 다시 만들어 함께 커밋합니다.

## 고정 응답과 연기 시험

- `src/test/fixtures/*.json` 은 실제 로컬 서버(와 워커)에 합성 자료 `golden/synthetic/s1/syn_a.sav` 를 올려 기록한 응답입니다.
  기록 세트는 넷(+ F6 의 업로드 세트 `upload_*`: 따로 만든 프로젝트)이고 프로젝트가 각각 다릅니다: F1(1~3단계, 이름 앞붙이 없음)과 같은 프로젝트에 이어 기록한 6·7단계
  (`step67_*`), F2(작업 상태·4·5단계, `f2_*`), F4(8·9단계, `f4_*`), F8(3단계 범주 병합 다시 정의·영향 목록, `f8_*`;
  `scripts/record-fixtures-f8.mjs` 로 따로도 기록 가능). 서버(개발 모드 아님)와 워커를 띄운 셸에서
  `ANALYSIS03_LAUNCH_URL='<서버가 출력한 주소 전체>' npm run fixtures:record` **한 번**으로 모든 세트를 다시 기록합니다
  (실행 코드를 브라우저처럼 `POST /session` 으로 바꿈 — 서버 시작 뒤 5분 안에, 한 번만; 개발 모드 서버라면
  `ANALYSIS03_TOKEN` 도 됨)
  (`scripts/record-fixtures.mjs` 가 6·7단계, F4, F2 기록 스크립트를 차례로 부름). 합성 자료만 쓰며, 기록 스크립트는
  토큰·실행 코드가 응답에 들어가지 않았는지 확인하고 만든 프로젝트를 지웁니다.
- 시험의 msw 처리기는 한 벌입니다 (`src/test/server.ts`, `src/test/routes.ts`): (방법, 경로)마다 처리기가 하나이고,
  요청은 경로의 프로젝트 id 로 그 프로젝트를 기록한 세트에 갑니다. 세트에 기록이 없는 요청은 501 `not_recorded` 로
  드러나며, 겹치는 경로는 처리기를 만들 때 오류입니다. 시험마다 서버 상태는 `useF2({...})`(F2), `setF4({...})`(F4)
  또는 `server.use(...)` 로 고릅니다.
- `npm run e2e:local` 은 실제 로컬 서버와 워커에 붙어 1 → 9단계를 한 흐름으로 화면에서 진행하는 연기 시험입니다
  (업로드·역할 → 클린징 완료 → 분석 표본 확정 → 변수 매핑 → 요인분석·신뢰도 확정 → 템플릿 모형 4 → 가설 저장 →
  계획 → 모두 실행 → 결과표 → 가설 요약 → report.docx 내려받기)과, 5 MB 를 넘는 합성 CSV 를 올려 서버가 기다리지 않고
  202 로 답하는 비동기 업로드(파일을 읽는 중 → 상태 확인 → 자료 구조)입니다. 셸에 서버가 출력한 주소
  `ANALYSIS03_LAUNCH_URL` 이 있어야 하며 (시험 준비가 앱의 시작 흐름 `startSession` 으로 코드를 바꿈; 개발 모드 서버라면
  `ANALYSIS03_TOKEN`), 실행 코드는 한 번만 쓸 수 있으므로 돌릴 때마다 서버를 다시 시작합니다. CI 에서는 돌리지 않습니다. 시험이 만든 프로젝트는 끝나면 지웁니다.
- 서버는 저장을 암호화하므로 로컬에서 띄울 때 `ANALYSIS03_KEYSTORE=file:<저장소 밖의 임시 폴더>` (권한 0700)를
  서버와 워커에 같은 값으로 줍니다 (`docs/backup.md`).

## 계정 모드 (F10)

- 시작할 때 `GET /api/v1/auth/config` 로 서버의 접속 방식을 정한다 (`src/api/boot.ts`). 200 이면 계정 모드: 주소 조각의
  `#launch=`·`#token=` 을 쓰지 않고(지우기만), 로컬 세션 끝점을 부르지 않으며, 저장된 세션 토큰도 지운다. 모든 요청은
  `credentials: 'same-origin'` + `X-Requested-With: a03` (세션은 HttpOnly 쿠키라 화면이 다루지 않음). 401 `login_required`
  가 오면 로그인 화면으로 가고, 가려던 주소는 메모리에만 기억한다. 403 `accounts_off`·launch·local 서버의 401 이면 지금까지의
  흐름 그대로, 서버에 닿지 못하거나 429 이면 "다시 시도" 화면.
- 메일 링크 `#/verify?token=…`·`#/reset?token=…` 는 시작하자마자 `history.replaceState` 로 `/verify`·`/reset` 으로 바뀌고
  토큰은 메모리에서 한 번만 꺼내 쓴다.
- 화면: `src/pages/accounts/` (로그인·가입·확인·재설정·내 계정·관리자·위 막대). Turnstile 은 설정에 사이트 키가 있을 때만
  `https://challenges.cloudflare.com` 스크립트를 불러온다 (서버 CSP 도 그때만 그 출처를 허용).
- 고정 응답 `src/test/fixtures/f10_*.json`: 계정 모드 로컬 서버(MAIL_BACKEND=log)에서 `scripts/record-fixtures-accounts.mjs`
  로 기록 (그 파일 머리의 준비; 메일 대신 서버 로그에서 링크·코드를 읽음). 이메일은 `*@example.org` 만, 토큰·코드·쿠키는
  없다 (`src/test/repo-rules.test.ts`). T-52: 기록 서버는 `ANALYSIS03_AUTH_INFLIGHT=2` 로 띄우고 (429 `busy` 기록),
  가입 정원 응답은 `SITE_MAX_USERS=1` 서버에 `ANALYSIS03_F10_FULL=1`, 프록시 머리글 거절은 launch 서버에
  `ANALYSIS03_F10_LEGACY=launch` 로 기록한다.
- T-52: 가입 화면에는 비밀번호 칸이 없다. 확인 링크로 로그인한 직후 서버가 `first_password_allowed` 라고 하면 한 번
  "비밀번호를 만들까요? (나중에 내 계정에서도 가능)" 을 묻는다 (메일 코드 없이 `new_password` 만; 15분 안). 내 계정의
  비밀번호 만들기도 그동안은 코드 없이. 새 오류 코드 문구: `busy`(재시도 초), `signup_full`, `heavy_timeout`,
  `proxied_request`, `proof_required`, 업로드 읽기 대기 한도(`job_quota` + `detail.kind = ingest`).
- T-53: 가입 화면은 이메일만 받는다 (표시 이름·약관 동의 칸 없음 — 약관 안내만). 메일 링크 화면(`#/verify`, `#/reset`)은
  열자마자 보내지 않는다: 먼저 `POST /auth/verify/peek`·`/auth/password/reset/peek` (토큰을 쓰지 않음)으로
  "`ab***@도메인` 계정의 가입을 확인합니다" 를 보여 주고, 확인 화면에서 약관 동의(체크)·표시 이름(선택)을 받아 [가입 확인]
  을 눌러야 `POST /auth/verify` 를 보낸다. 다른 계정으로 로그인되어 있으면 (`signed_in_as_other`) 경고와 "로그아웃하고 계속"
  을 보여 주고 확인·재설정 단추를 막는다. 로그인 429 `too_many_attempts` 의 `detail.alternatives` 로 "이메일 코드로 로그인 /
  비밀번호로 로그인 / 비밀번호 재설정" 을 보여 준다. 새 오류 문구: `signed_in_as_other`, `heavy_crashed`,
  `bad_client_header`, `too_many_operations`, `change_too_large`. 고정 응답 기록 서버는 클라이언트별 하루 한도를 넓혀
  띄운다 (`scripts/record-fixtures-accounts.mjs` 머리말).
- 연기 시험: 계정 모드 서버와 워커를 띄운 셸에서
  `ANALYSIS03_E2E_MODE=accounts ANALYSIS03_API=http://127.0.0.1:<포트> ANALYSIS03_SERVER_LOG=<서버 로그 파일> npm run e2e:local`
  — 가입(비밀번호 없이) → 확인(로그의 링크) → 첫 비밀번호 만들기 → 비밀번호 로그인 → 로그아웃 → 코드 로그인 → 1 → 9단계 → 두 번째 사용자 격리 → 계정 삭제
  (`e2e/accounts.e2e.test.tsx`; jsdom 에는 쿠키 저장이 없어 `e2e/cookies.ts` 가 같은 출처 요청에 쿠키를 붙임). 인증 경로는
  주소마다 분당 30번이라 연달아 여러 번 돌리면 429 가 날 수 있다 (1분 기다림). T-53: 새 확인 대기 계정은 클라이언트마다
  하루 3개라 (한 번에 2개 가입) 같은 날 두 번째 실행부터는 서버를 `SIGNUP_PENDING_PER_CLIENT_DAY=50` 로 띄운다.
- T-56: 연기 시험의 기대값(행 수·문항 수·척도·역코딩 후보·작은 집단)은 자료에서 계산한 `<자료>.e2e.json` 을 쓴다
  (없으면 `e2e/syn_a.e2e.json`; `tools/e2e_synthetic.py spec` 이 만들고 `tests/test_t56_e2e_spec.py` 가 syn_a.sav 와 맞는지
  확인). 넓은 합성 자료 (320 × 80): `uv run python tools/e2e_synthetic.py wide <저장소 밖 폴더>` →
  `ANALYSIS03_E2E_SAV=<폴더>/syn_wide.sav` 로 같은 시험. 단계마다 화면에 오류(role=alert)가 없는지도 본다.

## 구조

| 경로              | 내용                                                                                                     |
| ----------------- | -------------------------------------------------------------------------------------------------------- |
| `src/api/`        | 클라이언트(모든 엔드포인트 함수 `api`)·토큰·응답 타입·공용 react-query 훅(`qk`), 생성 타입 `schema.d.ts` |
| `src/components/` | `Button`, `Dialog`, `Field`, `Badge`, `Toast`, `Stepper`, `FileDrop`, `DataTable`, `ProgressBar`         |
| `src/pages/`      | 프로젝트 목록, 작업 공간 틀, 단계 화면 (`steps/`; 4~9단계는 `steps/lazySteps.tsx` 로 따로 불러옴)        |
| `src/routes.tsx`  | 9단계 경로 표 (뒤 작업은 자리표시 한 줄을 자기 화면으로 바꿈)                                            |
| `src/lib/`        | 개수·셀 표시·단계 상태·되돌리기 계획·서버 작업 상태 요약                                                 |
| `src/state/`      | 작업 공간 상태 (서버 GET/PUT P/workspace: 지금 스냅숏, 확정 표본, 단계 상태; 브라우저 저장 없음)         |
