# analysis-03 웹 화면 (web/)

사회과학 계량통계 플랫폼의 브라우저 화면입니다. React 19 + TypeScript(strict) + Vite,
라우팅 `react-router-dom`, 서버 상태 `@tanstack/react-query`, UI 키트 없이 자체 컴포넌트와 CSS 변수
(`src/styles/tokens.css`)로 만듭니다. 화면 문자열은 모두 `src/i18n/ko.ts` 에 있습니다.

이 디렉터리는 uv 작업 공간(파이썬 패키지)에 속하지 않습니다.

## 원칙

- 화면은 통계를 계산·반올림·재형식화하지 않습니다. 결과 표의 수는 서버가 만든 문자열을 그대로 보여 줍니다.
  ESLint 가 `src/` 에서 `toFixed`, `toPrecision`, `toLocaleString`, `Math.round`, `Intl.NumberFormat`,
  `parseFloat` 를 막고, 행 수·파일 크기·진행률만 다루는 `src/lib/counts.ts` 만 예외입니다.
- 접속 토큰은 주소 조각(`#token=…`)에서 한 번 읽어 메모리와 `sessionStorage` 에 두고, 곧바로 주소에서 지웁니다.
  요청에는 `Authorization: Bearer` 머리글로만 보냅니다 (쿼리 문자열·로그·오류 보고에 넣지 않음).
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
   uv run python -m server          # 127.0.0.1:8765, 접속 주소 http://127.0.0.1:8765/#token=… 를 한 번 출력
   ```

2. 다른 셸에서 Vite 개발 서버를 띄웁니다. `/api` 요청은 `http://127.0.0.1:8765` 로 넘깁니다
   (Host 머리글을 서버 허용 목록에 맞게 바꿈).

   ```sh
   cd web
   npm run dev                      # http://127.0.0.1:5173
   ```

3. 서버가 출력한 주소의 포트만 5173 으로 바꿔 엽니다: `http://127.0.0.1:5173/#token=…`.
   토큰은 곧바로 주소에서 지워집니다. 토큰 없이 열면 안내 화면이 나옵니다.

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
  기록 세트는 넷이고 프로젝트가 각각 다릅니다: F1(1~3단계, 이름 앞붙이 없음)과 같은 프로젝트에 이어 기록한 6·7단계
  (`step67_*`), F2(작업 상태·4·5단계, `f2_*`), F4(8·9단계, `f4_*`). 서버와 워커를 띄운 셸에서
  `ANALYSIS03_TOKEN=<서버 토큰> npm run fixtures:record` **한 번**으로 네 세트를 모두 다시 기록합니다
  (`scripts/record-fixtures.mjs` 가 6·7단계, F4, F2 기록 스크립트를 차례로 부름). 합성 자료만 쓰며, 기록 스크립트는
  토큰이 응답에 들어가지 않았는지 확인하고 만든 프로젝트를 지웁니다.
- 시험의 msw 처리기는 한 벌입니다 (`src/test/server.ts`, `src/test/routes.ts`): (방법, 경로)마다 처리기가 하나이고,
  요청은 경로의 프로젝트 id 로 그 프로젝트를 기록한 세트에 갑니다. 세트에 기록이 없는 요청은 501 `not_recorded` 로
  드러나며, 겹치는 경로는 처리기를 만들 때 오류입니다. 시험마다 서버 상태는 `useF2({...})`(F2), `setF4({...})`(F4)
  또는 `server.use(...)` 로 고릅니다.
- `npm run e2e:local` 은 실제 로컬 서버와 워커에 붙어 1 → 9단계를 한 흐름으로 화면에서 진행하는 연기 시험입니다
  (업로드·역할 → 클린징 완료 → 분석 표본 확정 → 변수 매핑 → 요인분석·신뢰도 확정 → 템플릿 모형 4 → 가설 저장 →
  계획 → 모두 실행 → 결과표 → 가설 요약 → report.docx 내려받기). 서버와 같은 `ANALYSIS03_TOKEN` 이 셸에 있어야 하며,
  CI 에서는 돌리지 않습니다. 시험이 만든 프로젝트는 끝나면 지웁니다.
- 서버는 저장을 암호화하므로 로컬에서 띄울 때 `ANALYSIS03_KEYSTORE=file:<저장소 밖의 임시 폴더>` (권한 0700)를
  서버와 워커에 같은 값으로 줍니다 (`docs/backup.md`).

## 구조

| 경로              | 내용                                                                                                     |
| ----------------- | -------------------------------------------------------------------------------------------------------- |
| `src/api/`        | 클라이언트(모든 엔드포인트 함수 `api`)·토큰·응답 타입·공용 react-query 훅(`qk`), 생성 타입 `schema.d.ts` |
| `src/components/` | `Button`, `Dialog`, `Field`, `Badge`, `Toast`, `Stepper`, `FileDrop`, `DataTable`, `ProgressBar`         |
| `src/pages/`      | 프로젝트 목록, 작업 공간 틀, 단계 화면 (`steps/`; 4~9단계는 `steps/lazySteps.tsx` 로 따로 불러옴)        |
| `src/routes.tsx`  | 9단계 경로 표 (뒤 작업은 자리표시 한 줄을 자기 화면으로 바꿈)                                            |
| `src/lib/`        | 개수·셀 표시·단계 상태·되돌리기 계획·서버 작업 상태 요약                                                 |
| `src/state/`      | 작업 공간 상태 (서버 GET/PUT P/workspace: 지금 스냅숏, 확정 표본, 단계 상태; 브라우저 저장 없음)         |
