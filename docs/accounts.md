# 계정 모드 (ACCESS=accounts) — 인터넷 공개 운영 안내 (T-50, T-52)

이 모드는 혼자 쓰던 로컬 도구를 **인터넷에 내놓는 다중 사용자 서비스**로 바꾼다. 서버는 여전히 `127.0.0.1` 에만 묶이고,
Cloudflare Tunnel(cloudflared)이 로컬로 접속해 공개 주소(`PUBLIC_ORIGIN`)를 이 서버로 넘긴다. 누구나 가입할 수 있다
(이메일 확인만; 가입할 때 비밀번호를 받지 않는다 — 확인 링크를 열면 로그인되고, 비밀번호는 그 뒤에 만든다). 로그인은
비밀번호 또는 이메일로 받은 일회용 코드. 메일은 Resend(HTTPS API)로 보낸다.

`launch`·`local` 모드의 동작은 바뀌지 않는다 (계정 경로는 403 `accounts_off`).

## 공개하기 전에 운영자가 할 일 (T-52: 이 차례대로만)

터널은 **맨 마지막**에 연결한다. 그 전까지 서버는 루프백에서만 열려 있어 아무도 가입·로그인할 수 없다.

1. **Resend**: 보내는 주소의 도메인을 Resend 에서 확인(SPF·DKIM DNS 레코드)하고 API 키를 만든다 (보내기 권한만).
2. **Cloudflare Turnstile**: 대시보드 → Turnstile 에서 공개 호스트 이름으로 위젯을 만들고 사이트 키·비밀 키를 받는다.
   **공개 주소에서는 반드시 필요**하다 (없으면 서버가 시작하지 않는다; 끄는 설정 없음).
3. **비밀값 만들기**: `python -c "import secrets; print(secrets.token_hex(32))"` → `SESSION_PEPPER`.
4. **`.env`** (저장소 루트 — 루트 `pyproject.toml` 이 있는 폴더 — 에만 둔다; 서버는 그 위 폴더의 `.env` 를 읽지 않는다;
   git 에 올라가지 않음 — `.env.example` 참고): `ACCESS=accounts`, `PUBLIC_ORIGIN=https://<공개 호스트>`,
   `TRUSTED_IP_HEADER=cf-connecting-ip` (**공개 주소면 필수**), `SESSION_PEPPER=…`, `RESEND_API_KEY=…`,
   `MAIL_FROM="analysis-03 <noreply@<확인한 도메인>>"`, `TURNSTILE_SITE_KEY`·`TURNSTILE_SECRET` (**필수**),
   (선택) `ADMIN_EMAILS=<내 주소>` (비워도 됨 — 관리자는 아래 CLI 로도 정함).
5. **설정 검사**: `python -m server --check-config` — 서버를 띄우지 않고 `.env`·계정 설정·키 저장소를 검사해 `OK: …` 또는
   `문제: …` 한 줄을 출력한다 (비밀 값은 출력하지 않음; 종료 코드 0/2). `OK` 가 나올 때까지 고친다. (터널을 연결하기
   직전에 한 번 더 한다 — 13번.)
6. **약관 확정**: `docs/legal/terms.ko.md`, `privacy.ko.md` 는 "초안 — 운영자가 확정해야 함" 이다. 연락처·백업 보관 기간을
   채우고 내용을 확인한다 (파일을 고치면 버전 id 가 바뀌고, 새 가입은 새 버전에 동의해야 한다).
7. **로컬에서 계정 모드로 시작** (터널 연결 **전**): 서비스 관리 프로그램 또는 셸에서 서버·워커를 시작한다. 시작 줄에
   `analysis-03 (계정 모드): https://…` 가 나온다. 이때 서버는 127.0.0.1 에만 묶여 있고 터널이 없으므로 밖에서 닿지 않는다.
8. **관리자 정하기 (CLI; 터널 연결 전)**: 서버가 루프백에서만 열려 있는 지금, 이 PC 에서
   `python -m server.admin promote <내 주소> --create` — 그 주소의 계정이 없으면 **비밀번호 없는 활성 관리자 계정**을 만들고
   (주소를 그대로 다시 출력하니 확인한다 — 잘못 적으면 그 메일함의 주인이 관리자가 됨), 있으면 관리자로 바꾼다.
   터널을 연 뒤 공개 주소에서 **이메일 인증코드로 로그인**하고 내 계정에서 비밀번호를 만든다.
   - `python -m server.admin list-users` — 계정 목록 (이메일·역할·상태; 비밀 값 없음)
   - `python -m server.admin promote <email>` — 관리자로 (권한 출처 cli: `ADMIN_EMAILS` 와 관계없이 유지)
   - `python -m server.admin demote <email>`, `disable <email>`, `signup open|close`
   - `ADMIN_EMAILS` (선택) 의 주소는 메일의 확인 링크를 연 뒤에만 관리자가 된다 (메일함 주인만). `ADMIN_EMAILS` 에서
     주소를 빼면 **다음 시작 때** 그 관리자 권한(출처 env)을 해제하고 로그를 남긴다 (CLI 로 준 권한은 그대로).
   - 모든 CLI 동작은 보안 감사 기록(`admin.cli.*`)에 남는다. 이 명령은 `.env` 를 읽고 데이터베이스에 직접 접속하는
     로컬 도구이며 인터넷 쪽 API 가 없다 (서버를 한 번 시작해 마이그레이션을 마친 뒤에 쓴다).
9. **소유자 없는 기존 프로젝트 넘기기 (CLI)**: launch·local 모드 시절의 프로젝트는 **자동으로 넘기지 않는다**
   (예전처럼 첫 관리자 확인 때 넘기면, 관리자 주소로 먼저 가입·확인한 사람이 운영자의 자료를 받을 수 있었음). 서버는
   시작할 때 남은 수만 경고한다. `python -m server.admin assign-orphans <관리자 email>` (활성 관리자에게만; 감사 기록).
10. **백업**: `tools/backup.py --keys-out` 의 키 묶음에는 프로젝트 키와 함께 **서버 키(`__server__`)** 도 들어간다 (F10;
    계정의 이메일·표시 이름·메일 대기열을 암호화하는 키). 데이터베이스에 서버 키 기록이 있는데 키 저장소에 그 키가
    없거나 다르면 키 묶음을 만들지 않는다. `tools/restore.py --keys` 는 서버 키를 기록과 대조해 넣는다. `docs/backup.md`.
11. **서비스 관리 프로그램 등록**: `docs/service-manager.md` 의 "계정 모드로 공개하기" (서버·워커 두 항목, 설정은 `.env`).
12. **Cloudflare WAF 요청 한도 규칙 (권장)**: Security → WAF → Rate limiting rules 에서
    - 규칙 1: `URI Path` starts with `/api/v1/auth/` 그리고 `Method` = `POST` → 같은 IP 에서 1분에 20번 넘으면 10분 차단
      (또는 Managed Challenge).
    - 규칙 2: `URI Path` starts with `/api/v1/` → 같은 IP 에서 1분에 600번 넘으면 1분 차단.
    서버도 주소별 한도를 따로 지키지만 (TRUSTED_IP_HEADER 기준), Cloudflare 앞단 규칙은 서버까지 오기 전에 막는다.
13. **터널 연결 (마지막)**: `python -m server --check-config` 가 `OK` 인지 다시 보고, Cloudflare Tunnel 의 공개 호스트 이름 → `http://127.0.0.1:<PORT>`. 터널 말고 다른 경로로
    포트를 열지 않는다 (공유기 포트 포워딩 금지). Cloudflare 의 "Always Use HTTPS" 를 켠다. **주의**:
    - 터널 설정에서 **Host 머리글을 바꾸지 않는다** (`httpHostHeader` 를 `127.0.0.1:<PORT>`·`localhost:<PORT>` 로 두지
      않음). launch·local 모드 서버는 프록시·터널 머리글(cf-connecting-ip, x-forwarded-for 등)이 있는 요청을 모두 403
      `proxied_request` 로 거부하지만, 계정 모드가 아닌 서버를 터널에 물리지 않는 것이 먼저다.
    - **서비스 관리 프로그램의 포트**(관리 화면)를 터널·공개 호스트에 물리지 않는다.
    - 터널이 연결된 동안 `.env` 의 `ACCESS` 를 바꾸지 않는다 (바꾸려면 터널을 먼저 끊고, 바꾼 뒤 이 차례를 다시).
14. 아래 **"공개 전 확인"** 을 처음부터 끝까지 한 번 한다.

## 공개 전 확인 (차례대로; 하나라도 어긋나면 공개하지 않는다)

1. `git status` 에 `.env` 가 없다 (`.gitignore`). 저장소·문서·스크린숏 어디에도 pepper·API 키·Turnstile 비밀·실제
   주소가 없다.
2. `python -m server --check-config` 가 `OK` 를 출력한다. 서버를 시작하면 첫 줄에 `analysis-03 (계정 모드):
   https://<공개 호스트>` 가 나오고 경고 줄이 없다. `MAIL_BACKEND` 는 `resend` 다 (`log` 는 공개 주소에서 시작을 거부).
3. 공개 주소를 브라우저로 연다: 로그인 화면이 나온다. 개발자 도구 → 응용 프로그램(Application) → 쿠키에
   `__Host-a03_session` 이 로그인 뒤에만 생기고 `HttpOnly`·`Secure`·`SameSite=Strict` 이다. Local/Session Storage 에
   토큰이 없다.
4. 응답 머리글: `Strict-Transport-Security`, `Content-Security-Policy` (`script-src`·`frame-src` 에
   `https://challenges.cloudflare.com` 하나만 더해짐, `base-uri 'none'`, `form-action 'self'`), `X-Content-Type-Options: nosniff`.
5. 관리자 주소로 이메일 인증코드 로그인 → 사용자 메뉴에 "관리자" 가 있다 → 내 계정에서 비밀번호를 만든다. 다른 주소로
   가입 (비밀번호 칸이 없다) → 메일의 링크 → 로그인됨 → "비밀번호를 만들까요?" 가 한 번 나온다. 없는 주소로 "비밀번호
   재설정" 을 요청해도 화면이 똑같다 (계정 존재를 알리지 않음).
6. 이메일 코드 로그인: 코드 메일이 오고, 틀린 코드를 여러 번 넣으면 "n분 뒤 다시 시도" 가 나온다.
7. 다른 브라우저(또는 시크릿 창)에서 두 번째 계정으로 가입해 프로젝트를 만든다. 첫 계정에서는 그 프로젝트가 보이지
   않고, 주소를 직접 넣어도 "찾을 수 없음" 이다.
8. 관리자 화면: 다시 인증을 요구한다 → 사용자 표, 사이트 사용량, 가입 열기·닫기, 보안 기록이 보인다.
9. 계획 실행(8단계 "모두 실행")이 들어가고 워커가 하나씩 처리한다 (사용자마다 실행 중 1, 대기 120; 새 계정은 40).
10. 백업을 한 번 만들고 (`--keys-out`), 다른 빈 데이터베이스·빈 키 저장소에 복원해 "무결성 검사 통과" 와 `app_user`
    개수를 확인한 뒤 그 연습용 데이터베이스를 지운다.
11. 휴대폰(가로 390px 정도)으로 로그인·가입·내 계정 화면이 넘치지 않는지 본다.
12. 약관·개인정보 처리방침의 "초안" 표시를 지우고 연락처를 채웠다.

## 로컬에서 계정 모드 시험하기 (개발용)

`PUBLIC_ORIGIN=http://127.0.0.1:<포트>` (루프백 이름만 http 허용), `MAIL_BACKEND=log` (링크·코드를 서버 로그에 씀 —
루프백 출처에서만 허용), `RESEND_API_KEY` 없음. 루프백 PUBLIC_ORIGIN 에서만 `TRUSTED_IP_HEADER`·Turnstile 을 비울 수 있다
(T-52). 쿠키는 `Secure` 이지만 브라우저는 `http://127.0.0.1` 을 안전한 출처로
보아 받는다. 서버가 낸 화면(`web/dist`)을 같은 주소로 연다 (Vite 개발 서버는 다른 출처라 계정 모드에서 쓸 수 없음:
`ANALYSIS03_DEV_ORIGINS` 는 계정 모드에서 거부). `npm run e2e:local` 의 계정 모드 실행은 `web/README.md`.

## 끝점 (화면 티켓용 계약)

모든 요청: JSON (`Content-Type: application/json`), 상태를 바꾸는 요청에는 `X-Requested-With: a03` 머리글 (CSRF; `Origin`
이 있으면 PUBLIC_ORIGIN 과 같아야 함). 세션은 쿠키 `__Host-a03_session` (HttpOnly, Secure, SameSite=Strict, Path=/) —
화면은 토큰을 다루지 않는다. `Authorization: Bearer` 는 거부(401 `bearer_not_accepted`). 오류는 언제나
`{"error": {"code", "message", "detail"}}`. 429 에는 `Retry-After`.

| 메서드·경로 (`/api/v1`) | 로그인 | 본문 | 성공 | 주요 오류 코드 |
|---|---|---|---|---|
| GET `/auth/config` | 아니오 | — | 200 `{signup_open, terms_version, turnstile_site_key, public_origin, password_min_length, password_max_length}` | |
| GET `/legal` | 아니오 | — | 200 `{version, terms, privacy}` (마크다운) | |
| POST `/auth/signup` | 아니오 | `{email, display_name?, accept_terms: true, terms_version, turnstile?}` (T-52: **비밀번호 없음** — `password` 는 422) | 202 `{status:"accepted", message}` (있는·없는 주소 같음; 확인 메일은 주소마다 10분에 한 번, 앞서 보낸 링크는 그대로 유효) | 403 `signup_closed`·`signup_full` ("가입 정원이 찼습니다"), 409 `terms_outdated`, 422 `terms_not_accepted`·`invalid_email`·`invalid_request`, 400 `turnstile_failed` |
| POST `/auth/verify` | 아니오 | `{token}` (메일 링크 `PUBLIC_ORIGIN/#/verify?token=…`) | 200 = GET me 본문 (`first_password_allowed: true` 면 15분 안에 메일 코드 없이 첫 비밀번호를 만들 수 있음) + 쿠키 | 400 `invalid_token`, 403 `account_disabled`·`signup_full` |
| POST `/auth/resend-verification` | 아니오 | `{email, turnstile?}` | 202 (같은 본문) | 400 `turnstile_failed` |
| POST `/auth/login` | 아니오 | `{email, password, turnstile?}` | 200 = me + 쿠키 | 401 `invalid_credentials` (확인 전·사용 중지 계정도 같음), 429 `too_many_attempts` (`detail.retry_after`, `detail.turnstile_required`)·`busy`, 400 `turnstile_required` |
| POST `/auth/code/request` | 아니오 | `{email, turnstile?}` | 202 (같은 본문; 6자리 코드 메일, 10분). (주소, 클라이언트 /64) 마다 15분 3번·하루 10번을 넘으면 보내지 않고 같은 202 | 400 `turnstile_failed` |
| POST `/auth/code/login` | 아니오 | `{email, code}` | 200 = me + 쿠키 (대기 계정이면 확인도 됨) | 401 `invalid_code`, 403 `account_disabled` (코드가 맞은 뒤에만), 429 `too_many_attempts` |
| POST `/auth/password/reset-request` | 아니오 | `{email, turnstile?}` | 202 (같은 본문; 링크 `#/reset?token=…`, 30분) | |
| POST `/auth/password/reset` | 아니오 | `{token, new_password}` | 200 = me + 쿠키 (모든 세션 끊김) | 400 `invalid_token`, 422 `password_*` |
| GET `/auth/me` | 예 | — | 200 `{id, email, display_name, role, status, has_password, access_mode, first_password_allowed, new_account, terms_version, quotas{…}, usage{projects, stored_bytes, jobs_active, jobs_queued, jobs_running, jobs_today, exports_this_hour}, created_at, last_login_at}` | 401 `login_required` |
| PATCH `/auth/me` | 예 | `{display_name}` (null 가능) | 200 = me | |
| DELETE `/auth/me` | 예 | `{password}` 또는 `{code}` (code/request 로 받은 코드) | 200 `{status:"deleted", projects, keys_shredded}` + 쿠키 지움 | 403 `invalid_credentials` |
| POST `/auth/password/change` | 예 | `{current_password?, code?, new_password}` (비밀번호가 있으면 current_password, 없으면 code/request 로 받은 code 필수 — T-52: 확인 링크로 만든 세션은 15분 안에 둘 다 없이 첫 비밀번호) | 200 = me + 새 쿠키 (다른 세션 끊김) | 403 `proof_required`·`invalid_credentials`, 422 `password_*` |
| POST `/auth/reauth` | 예 | `{password}` 또는 `{code}` | 200 = me + 새 쿠키 (관리자 기능 15분) | 403 `invalid_credentials` |
| POST `/auth/logout`, `/auth/logout-all` | 예 | `{}` | 200 + 쿠키 지움 | |
| GET `/admin/users` | 관리자+15분 | — | 200 `{users:[{id, email, display_name, status, role, has_password, quota_overrides, created_at, verified_at, last_login_at, usage}]}` | 403 `forbidden`·`reauth_required` |
| POST `/admin/users/{id}/disable`·`/enable` | 관리자+15분 | `{}` | 200 `{changed, user}` (중지하면 세션 끊김) | 409 `cannot_disable_self` |
| PUT `/admin/users/{id}/quotas` | 관리자+15분 | `{overrides: {projects?, upload_bytes?, …}}` | 200 `{user, quotas}` | 422 |
| GET `/admin/usage` | 관리자+15분 | — | 200 `{site{users_active, users_pending, users_disabled, projects, storage_bytes, jobs_last_24h, jobs_queued, jobs_running, mail_today, mail_signup_today, mail_auth_today, mail_outbox}, limits{max_users, max_pending, site_storage_bytes, max_queue, mail_signup_day, mail_auth_day}, default_quotas, new_account_quotas}` | |
| GET·PUT `/admin/settings` | 관리자+15분 | `{signup_open}` | 200 `{signup_open}` | |
| GET `/admin/audit?limit=` | 관리자+15분 | — | 200 `{entries:[{id, at, action, detail, user_id}]}` (보안 기록; 이메일 없음) | |
| 그 밖의 모든 `/projects/...` | 예 (소유자만) | 지금과 같음 | 지금과 같음 | 다른 사람·없는 프로젝트 모두 404 `not_found` (같은 본문), 한도: 403 `project_quota`, 413 `payload_too_large`·`storage_quota`, 507 `site_storage_full`, 429 `job_quota` (`detail{limit, queued, requested[, kind]}`)·`job_day_quota`·`export_quota`·`busy` (무거운 요청 동시 한도), 503 `heavy_timeout`, 422 `bootstrap_quota`·`too_many_rows`·`too_many_cells` |
| POST `/session` | — | — | 403 `launch_disabled` (계정 모드) | |
| 모든 요청 | — | — | | 429 `too_many_requests` (주소(/64)마다 분당 600, 인증 경로 분당 30), 429 `busy` (인증 경로 처리 중 32 초과), 403 `csrf_failed`, 408 `request_timeout` |
| launch·local 모드의 모든 요청 | — | — | | 403 `proxied_request` (프록시·터널 머리글이 있으면; T-52) |

작업 한도 (F10, T-52): 사용자마다 **실행 중 1** (`QUOTA_JOBS_RUNNING`; 워커가 사용자 사이를 돌아가며 꺼냄)과 분석 **대기
120** (`QUOTA_JOBS_ACTIVE` — 대기(queued) 작업 수; `usage.jobs_queued` 와 비교), 하루 500 (`QUOTA_JOBS_PER_DAY`). 업로드
읽기(ingest)는 **따로** 사용자마다 대기 3 (`QUOTA_INGEST_QUEUED`)·하루 500 — 분석 대기열이 가득 차도 업로드는 된다. 워커는
ingest 작업을 먼저 꺼낸다 (다른 사용자들의 분석 수백 개 뒤에서 굶지 않게). **다른 사용자들이 대기열을 채웠다고 내 작업이
거부되는 일은 없다**: 사이트 대기열 길이 `SITE_MAX_QUEUE` (3000) 는 받아들이는 규칙이 아니라 관리자 알림(감사 기록
`alert.queue_length`, 한 시간에 한 번) 기준이다. 새 계정 (확인한 지 `NEW_ACCOUNT_HOURS`=24 시간 안) 은 낮은 한도:
프로젝트 2 (`QUOTA_NEW_PROJECTS`), 대기 40 (`QUOTA_NEW_JOBS_ACTIVE`), 하루 150 (`QUOTA_NEW_JOBS_PER_DAY`) — 관리자 재정의가
우선. 계획 실행(`POST P/plan/run`)은 새로 넣을 작업 전체를 한 트랜잭션에서 넣거나 하나도 넣지 않는다 — 넘으면 429
`job_quota` (`detail.limit`, `detail.queued`, `detail.requested`).

메일 (T-52): 요청은 메일을 **데이터베이스 대기열**(`mail_outbox`; 받는 주소·본문은 서버 키로 암호화)에 넣기만 하고, 서버의
배경 작업이 2초마다 꺼내 보낸다 (실패하면 30초·60초·… 뒤 다시, 5번까지; 그 뒤 감사 기록 `alert.mail_failed`). 한도는
넣을 때 센다: 용도별 사이트 하루 예산 — 가입·확인 메일 `MAIL_SIGNUP_DAY` (100), 로그인 코드·재설정 메일 `MAIL_AUTH_DAY`
(300; 가입 홍수가 로그인 메일을 굶기지 못함) — 요청한 클라이언트(/64)마다 하루 가입 메일 `MAIL_SIGNUP_PER_CLIENT_DAY` (5),
인증 메일 20, 받는 주소마다 하루 가입 메일 10. 넘으면 보내지 않고 같은 202. 예전 `MAIL_SITE_DAY` 는 읽지 않는다.

가입 한도 (T-52): `SITE_MAX_USERS` (500) 는 **확인한 계정만** 센다. 차면 가입은 403 `signup_full` 이고, 저장된 "가입 받기"
설정은 바꾸지 않는다 (계정이 줄면 저절로 다시 받음). 확인하지 않은 가입은 24시간 뒤 지우고, 그 수가 `SITE_MAX_PENDING`
(200) 이면 가입은 202 로 답하되 아무것도 만들지·보내지 않는다 (관리자 알림 `alert.pending_cap`, 한 시간에 한 번).

동시 처리 한도 (T-52): Argon2 해시(64 MiB)는 프로세스 전체에서 동시 2개 (`HASH_CONCURRENCY`), 기다리는 것 4개까지 5초 —
그 밖은 429 `busy` (최악 메모리 = 2 × 64 MiB = 128 MiB). `/api/v1/auth/*` 처리 중 요청 32개 (`AUTH_INFLIGHT`). 공개 인증
끝점(가입·확인·다시 보내기·로그인·코드·재설정)은 요청 시작에서 0.25초가 지난 뒤 답한다 (비동기 대기 — 있는·없는 계정의
시간 차이를 가림). 무거운 동기 끝점 (스냅숏 프로필·범주·행·변경·영향·내보내기, 표 그리기, 요인분석·매핑 제안, 모형,
보고서, 계획): 사용자마다 동시 2 (`HEAVY_PER_USER`; 셋째는 바로 429 `busy`), 전체 동시 3 (`HEAVY_GLOBAL`; 3초 기다린 뒤
429 `busy`), 응답 시간 한도 20초 (`HEAVY_TIMEOUT_S`; 넘으면 503 `heavy_timeout`). 가벼운 요청(인증·health·목록)은 이
자리를 쓰지 않아 늘 답한다.

Turnstile (F10; T-52 부터 공개 주소에서 필수): 화면이 가입·코드 요청·재설정·(실패가 쌓인 뒤의) 로그인에서만
`https://challenges.cloudflare.com/turnstile/v0/api.js` 를 불러 위젯을 그린다. 정적 화면의 CSP 는 그때만 그 출처
하나를 `script-src`·`frame-src` 에 더한다 (server.static).

작업 실패 코드 (GET jobs·uploads 의 `error.code`): `job_timeout` (시간 한도), `job_crashed` (작업 프로세스 비정상 종료).

## 위협 모델 (요약)

막는 것: 다른 사용자의 프로젝트 접근(모든 프로젝트 경로를 한 곳에서 소유자 검사, 없는 것과 같은 404), 계정 존재 알아내기
(같은 202 본문, 공개 인증 끝점의 0.25초 최소 응답 시간, 메일은 요청 밖의 대기열), 비밀번호 추측(계정·주소별 실패를
검증 **전에** 데이터베이스에서 원자적으로 예약 — 동시에 40번을 넣어도 검증은 5번, 30초부터 두 배씩 최대 15분 물러서기 +
Turnstile), CSRF(SameSite=Strict + 사용자 머리글 + Origin·Sec-Fetch-Site), 세션 탈취 피해 줄이기(HttpOnly·Secure 쿠키,
유휴 12시간·최대 14일, 로그인·재인증·비밀번호 변경 때 회전, 재설정 때 모두 폐기), DB 만 유출(토큰·코드·세션은
HMAC(pepper) 만, 비밀번호는 Argon2id, 이메일·이름·자료·메일 대기열은 암호화), **가입 전 계정 탈취 (T-52)**: 가입은
비밀번호를 받지 않으므로 남이 먼저 같은 주소로 가입해도 정해 둘 수 있는 것이 없다. 비밀번호는 메일의 링크로 로그인한
사람(메일함 주인)이 정하고, 다시 가입·다시 보내기는 주인이 받은 링크를 없애지 않는다. `ADMIN_EMAILS` 주소도 메일함
주인만 확인할 수 있고, 기존 프로젝트는 CLI 로만 넘긴다. 가입 홍수(확인한 계정만 세는 정원, 대기 가입 수 한도, 용도별·
클라이언트별 메일 예산), 대기열 독차지(사이트 대기열은 알림만, 사용자별 한도, ingest 따로·먼저), Argon2 메모리 홍수
(동시 2), 무거운 요청 독차지(사용자별·전체 동시 수), 코드 요청으로 주인 막기((주소, 클라이언트)별 한도, 넘어도 앞 코드는
유효), 모드 혼동(launch·local 의 프록시 머리글 거부), DNS 재바인딩(Host 허용 목록).

막지 못하는 것 (남은 위험): **운영자 PC 가 뚫리면 전부** (DB, 키 저장소, `.env` 의 pepper·API 키가 같은 PC 에 있음).
**Cloudflare 는 TLS 를 풀어 모든 통신(자료·쿠키)을 본다.** Resend 는 받는 주소와 메일(링크·코드)을 본다.
**이메일 계정을 빼앗기면 이 서비스의 계정도 빼앗긴다** (코드 로그인·재설정·확인 링크가 메일에 기댐). 확인 링크로 로그인한
세션을 15분 안에 훔친 사람은 첫 비밀번호를 정할 수 있다. 공격자가 한 계정의 로그인을 계속 실패시키면 주인도 최대 15분씩
기다린다 (영구 잠금 없음; 주소 키만 막힌 경우는 Turnstile 로 통과). Turnstile 을 풀 수 있는 공격자가 여러 주소에서 인증
메일을 요청하면 `MAIL_AUTH_DAY` 예산을 다 쓸 수 있다 (클라이언트마다 하루 20통으로 늦춤 — Cloudflare WAF 규칙 권장).
한 사용자가 여러 계정을 만들어 한도를 늘리는 것 (정원·새 계정 한도만). 무거운 끝점의 20초 한도는 **응답**에만 걸린다:
파이썬 스레드는 강제로 끝낼 수 없어, 시간을 넘긴 계산은 끝날 때까지 그 사용자·전체 자리를 차지한다 (그래서 쌓이지는
않음; 계산 크기는 업로드 셀·행 한도가 묶음). 이 끝점들을 작업 프로세스로 옮기면 진짜로 끊을 수 있지만 API·화면을 크게
바꿔야 해 하지 않았다. 메모리: 업로드·분석 예산이 묶지만 운영체제 수준 상한(Windows Job Object, RLIMIT_AS)은 없다. 느린
연결: 계정 모드 서버는 요청 머리글을 10초 안에 다 받지 못하면 연결을 닫고 (server.httpproto), 본문은 조각마다 30초,
동시 연결 100 (uvicorn `limit_concurrency`), 연결 유지 5초. 클라이언트 쪽 연결은 Cloudflare 가 끝내므로 이 서버에는
cloudflared 의 연결만 온다. 주소별 분당 요청 한도는 프로세스 메모리에 있어 서버를 다시 시작하면 0 이 된다 (인증 실패·
코드·메일 한도는 DB 에 있어 유지).

사용 중지된 계정 (T-52 결정): 비밀번호 로그인은 틀린 비밀번호와 **같은 401** 이다 (비밀번호가 맞았는지 알리지 않음).
상태는 메일 코드 로그인에서 코드가 맞은 뒤에만 "사용이 중지된 계정" (403) 으로 알린다 — 메일함 주인만 알 수 있다.

보존 (T-52): 계정·보안 감사 기록은 180일 뒤 지운다 (한 시간마다의 정리). 계정을 지우면 그 계정의 감사 기록에서 사용자
id·이메일 HMAC 을 지운다. 확인하지 않은 가입은 24시간 뒤 지운다.

## Windows 에서 확인하지 못한 것

이 티켓은 Linux 에서만 시험했다. Windows 에서: spawn 하위 프로세스의 시작 시간(작업마다 numpy·scipy 를 다시 불러옴, 수 초),
`proc.kill()` (TerminateProcess) 뒤 PostgreSQL 연결 정리, Windows 자격 증명 관리자의 `__server__` 항목, 서비스 관리
프로그램이 워커를 끝낼 때 하위 작업 프로세스도 함께 끝나는지(daemon 하위 프로세스; PID 트리 종료면 함께 끝남), argon2 시간.
