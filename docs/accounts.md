# 계정 모드 (ACCESS=accounts) — 인터넷 공개 운영 안내 (T-50)

이 모드는 혼자 쓰던 로컬 도구를 **인터넷에 내놓는 다중 사용자 서비스**로 바꾼다. 서버는 여전히 `127.0.0.1` 에만 묶이고,
Cloudflare Tunnel(cloudflared)이 로컬로 접속해 공개 주소(`PUBLIC_ORIGIN`)를 이 서버로 넘긴다. 누구나 가입할 수 있다
(이메일 확인만). 로그인은 비밀번호 또는 이메일로 받은 일회용 코드. 메일은 Resend(HTTPS API)로 보낸다.

`launch`·`local` 모드의 동작은 바뀌지 않는다 (계정 경로는 403 `accounts_off`).

## 공개하기 전에 운영자가 할 일

1. **Resend**: 보내는 주소의 도메인을 Resend 에서 확인(SPF·DKIM DNS 레코드)하고 API 키를 만든다 (보내기 권한만).
2. **비밀값 만들기**: `python -c "import secrets; print(secrets.token_hex(32))"` → `SESSION_PEPPER`.
3. **`.env`** (저장소 폴더; git 에 올라가지 않음 — `.env.example` 참고):
   `ACCESS=accounts`, `PUBLIC_ORIGIN=https://<공개 호스트>`, `TRUSTED_IP_HEADER=cf-connecting-ip`, `SESSION_PEPPER=…`,
   `RESEND_API_KEY=…`, `MAIL_FROM="analysis-03 <noreply@<확인한 도메인>>"`, `ADMIN_EMAILS=<내 주소>`,
   (선택) `TURNSTILE_SITE_KEY`·`TURNSTILE_SECRET`. 하나라도 빠지거나 약하면 서버가 시작하지 않고 이유를 한국어로 출력한다.
4. **약관 확정**: `docs/legal/terms.ko.md`, `privacy.ko.md` 는 "초안 — 운영자가 확정해야 함" 이다. 연락처·백업 보관 기간을
   채우고 내용을 확인한다 (파일을 고치면 버전 id 가 바뀌고, 새 가입은 새 버전에 동의해야 한다).
5. **Cloudflare Tunnel**: 공개 호스트 이름 → `http://127.0.0.1:<PORT>` (예: 8765). 터널 말고 다른 경로로 포트를 열지 않는다
   (공유기 포트 포워딩 금지). Cloudflare 의 "Always Use HTTPS" 를 켠다.
6. **서버·워커 시작** (서비스 관리 프로그램에서 지금처럼): 시작 줄에 `analysis-03 (계정 모드): https://…` 가 나온다.
   `TRUSTED_IP_HEADER` 가 없으면 경고 한 줄이 나온다. 워커는 계정 모드에서 작업마다 하위 프로세스를 띄운다.
7. **관리자 첫 로그인**: 공개 주소에서 `ADMIN_EMAILS` 의 주소로 가입 → 메일의 확인 링크 → 관리자. 이때 계정 모드 전의
   프로젝트(소유자 없음)가 이 관리자에게 넘어간다 (감사 기록 `accounts.assign_orphans`; 다시 시작해도 한 번만).
8. **백업**: 지금의 백업 도구(tools/backup.py)는 프로젝트 키만 키 묶음에 넣고 **서버 키(`__server__`)는 넣지 않는다**
   (이 티켓에서 tools/ 를 고치지 않았음). 다른 PC 로 복원하면 계정의 이메일을 읽을 수도 찾을 수도 없어 서버가 시작하지
   않는다 (`ServerKeyUnavailable`). 서버 키를 따로 보관하는 방법은 후속 작업이다.

## 끝점 (화면 티켓용 계약)

모든 요청: JSON (`Content-Type: application/json`), 상태를 바꾸는 요청에는 `X-Requested-With: a03` 머리글 (CSRF; `Origin`
이 있으면 PUBLIC_ORIGIN 과 같아야 함). 세션은 쿠키 `__Host-a03_session` (HttpOnly, Secure, SameSite=Strict, Path=/) —
화면은 토큰을 다루지 않는다. `Authorization: Bearer` 는 거부(401 `bearer_not_accepted`). 오류는 언제나
`{"error": {"code", "message", "detail"}}`. 429 에는 `Retry-After`.

| 메서드·경로 (`/api/v1`) | 로그인 | 본문 | 성공 | 주요 오류 코드 |
|---|---|---|---|---|
| GET `/auth/config` | 아니오 | — | 200 `{signup_open, terms_version, turnstile_site_key, public_origin, password_min_length, password_max_length}` | |
| GET `/legal` | 아니오 | — | 200 `{version, terms, privacy}` (마크다운) | |
| POST `/auth/signup` | 아니오 | `{email, password?, display_name?, accept_terms: true, terms_version, turnstile?}` | 202 `{status:"accepted", message}` (있는·없는 주소 같음) | 403 `signup_closed`, 409 `terms_outdated`, 422 `terms_not_accepted`·`invalid_email`·`password_too_short`·`password_too_long`·`password_like_email`·`password_too_common`, 400 `turnstile_failed` |
| POST `/auth/verify` | 아니오 | `{token}` (메일 링크 `PUBLIC_ORIGIN/#/verify?token=…`) | 200 = GET me 본문 + 쿠키 | 400 `invalid_token`, 403 `account_disabled` |
| POST `/auth/resend-verification` | 아니오 | `{email, turnstile?}` | 202 (같은 본문) | 400 `turnstile_failed` |
| POST `/auth/login` | 아니오 | `{email, password, turnstile?}` | 200 = me + 쿠키 | 401 `invalid_credentials` (확인 전 계정도 같음), 403 `account_disabled`, 429 `too_many_attempts` (`detail.retry_after`, `detail.turnstile_required`), 400 `turnstile_required` |
| POST `/auth/code/request` | 아니오 | `{email, turnstile?}` | 202 (같은 본문; 6자리 코드 메일, 10분) | 429 `too_many_requests` (주소마다 15분 3번, 하루 10번) |
| POST `/auth/code/login` | 아니오 | `{email, code}` | 200 = me + 쿠키 (대기 계정이면 확인도 됨) | 401 `invalid_code`, 429 `too_many_attempts` |
| POST `/auth/password/reset-request` | 아니오 | `{email, turnstile?}` | 202 (같은 본문; 링크 `#/reset?token=…`, 30분) | |
| POST `/auth/password/reset` | 아니오 | `{token, new_password}` | 200 = me + 쿠키 (모든 세션 끊김) | 400 `invalid_token`, 422 `password_*` |
| GET `/auth/me` | 예 | — | 200 `{id, email, display_name, role, status, has_password, access_mode, terms_version, quotas{…}, usage{projects, stored_bytes, jobs_active, jobs_running, jobs_today, exports_this_hour}, created_at, last_login_at}` | 401 `login_required` |
| PATCH `/auth/me` | 예 | `{display_name}` (null 가능) | 200 = me | |
| DELETE `/auth/me` | 예 | `{password}` 또는 `{code}` (code/request 로 받은 코드) | 200 `{status:"deleted", projects, keys_shredded}` + 쿠키 지움 | 403 `invalid_credentials` |
| POST `/auth/password/change` | 예 | `{current_password?, code?, new_password}` (비밀번호가 있으면 current_password, 없으면 code/request 로 받은 code 필수) | 200 = me + 새 쿠키 (다른 세션 끊김) | 403 `invalid_credentials`, 422 `password_*` |
| POST `/auth/reauth` | 예 | `{password}` 또는 `{code}` | 200 = me + 새 쿠키 (관리자 기능 15분) | 403 `invalid_credentials` |
| POST `/auth/logout`, `/auth/logout-all` | 예 | `{}` | 200 + 쿠키 지움 | |
| GET `/admin/users` | 관리자+15분 | — | 200 `{users:[{id, email, display_name, status, role, has_password, quota_overrides, created_at, verified_at, last_login_at, usage}]}` | 403 `forbidden`·`reauth_required` |
| POST `/admin/users/{id}/disable`·`/enable` | 관리자+15분 | `{}` | 200 `{changed, user}` (중지하면 세션 끊김) | 409 `cannot_disable_self` |
| PUT `/admin/users/{id}/quotas` | 관리자+15분 | `{overrides: {projects?, upload_bytes?, …}}` | 200 `{user, quotas}` | 422 |
| GET `/admin/usage` | 관리자+15분 | — | 200 `{site{users_active, users_pending, users_disabled, projects, storage_bytes, jobs_last_24h, jobs_queued, jobs_running, mail_today}, limits, default_quotas}` | |
| GET·PUT `/admin/settings` | 관리자+15분 | `{signup_open}` | 200 `{signup_open}` | |
| GET `/admin/audit?limit=` | 관리자+15분 | — | 200 `{entries:[{id, at, action, detail, user_id}]}` (보안 기록; 이메일 없음) | |
| 그 밖의 모든 `/projects/...` | 예 (소유자만) | 지금과 같음 | 지금과 같음 | 다른 사람·없는 프로젝트 모두 404 `not_found` (같은 본문), 한도: 403 `project_quota`, 413 `payload_too_large`·`storage_quota`, 507 `site_storage_full`, 429 `job_quota`·`job_day_quota`·`export_quota`, 503 `queue_full`, 422 `bootstrap_quota`·`too_many_rows`·`too_many_cells` |
| POST `/session` | — | — | 403 `launch_disabled` (계정 모드) | |
| 모든 요청 | — | — | | 429 `too_many_requests` (주소마다 분당 600, 인증 경로 분당 30), 403 `csrf_failed`, 408 `request_timeout` |

작업 실패 코드 (GET jobs·uploads 의 `error.code`): `job_timeout` (시간 한도), `job_crashed` (작업 프로세스 비정상 종료).

## 위협 모델 (요약)

막는 것: 다른 사용자의 프로젝트 접근(모든 프로젝트 경로를 한 곳에서 소유자 검사, 없는 것과 같은 404), 계정 존재 알아내기
(같은 202 본문·비슷한 시간), 비밀번호 추측(계정·주소별 실패 세기, 30초부터 두 배씩 최대 15분 물러서기 + Turnstile),
CSRF(SameSite=Strict + 사용자 머리글 + Origin·Sec-Fetch-Site), 세션 탈취 피해 줄이기(HttpOnly·Secure 쿠키, 유휴 12시간·
최대 14일, 로그인·재인증·비밀번호 변경 때 회전, 재설정 때 모두 폐기), DB 만 유출(토큰·코드·세션은 HMAC(pepper) 만,
비밀번호는 Argon2id, 이메일·이름·자료는 암호화), 가입 전 계정 탈취(가입 비밀번호는 그 가입의 확인 토큰에 묶임), 자원
남용(사용자·사이트 한도, 작업마다 하위 프로세스와 시간 한도, 공정한 작업 순서, 주소별 요청 한도), DNS 재바인딩(Host 허용 목록).

막지 못하는 것: **운영자 PC 가 뚫리면 전부** (DB, 키 저장소, `.env` 의 pepper·API 키가 같은 PC 에 있음).
**Cloudflare 는 TLS 를 풀어 모든 통신(자료·쿠키)을 본다.** Resend 는 받는 주소와 메일(링크·코드)을 본다.
**이메일 계정을 빼앗기면 이 서비스의 계정도 빼앗긴다** (코드 로그인·재설정이 메일에 기댐). 공격자가 한 계정의 로그인을
계속 실패시키면 주인도 최대 15분씩 기다린다 (영구 잠금은 없음; 코드 로그인도 같은 물러서기). 한 사용자가 여러 계정을
만들어 한도를 늘리는 것 (가입자 수 상한만). 메모리: 업로드·분석 예산이 묶지만 운영체제 수준 상한(Windows Job Object,
RLIMIT_AS)은 없다 — 예산 안의 분석이 PC 메모리를 많이 쓸 수 있다. 느린 요청: uvicorn 에는 요청 머리글 시간 한도가 없다
(본문은 조각마다 30초; Cloudflare 가 앞에서 막아 준다고 가정). 주소별 요청 한도는 프로세스 메모리에 있어 서버를 다시
시작하면 0 이 된다 (인증 실패·코드·메일 한도는 DB 에 있어 유지).

## Windows 에서 확인하지 못한 것

이 티켓은 Linux 에서만 시험했다. Windows 에서: spawn 하위 프로세스의 시작 시간(작업마다 numpy·scipy 를 다시 불러옴, 수 초),
`proc.kill()` (TerminateProcess) 뒤 PostgreSQL 연결 정리, Windows 자격 증명 관리자의 `__server__` 항목, 서비스 관리
프로그램이 워커를 끝낼 때 하위 작업 프로세스도 함께 끝나는지(daemon 하위 프로세스; PID 트리 종료면 함께 끝남), argon2 시간.
