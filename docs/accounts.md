# 계정 모드 (ACCESS=accounts) — 인터넷 공개 운영 안내 (T-50, T-52, T-53)

이 모드는 혼자 쓰던 로컬 도구를 **인터넷에 내놓는 다중 사용자 서비스**로 바꾼다. 서버는 여전히 `127.0.0.1` 에만 묶이고,
Cloudflare Tunnel(cloudflared)이 로컬로 접속해 공개 주소(`PUBLIC_ORIGIN`)를 이 서버로 넘긴다. 누구나 가입할 수 있다
(이메일 확인만; 가입할 때 비밀번호·표시 이름·약관 동의를 받지 않는다 — 메일의 확인 링크를 연 화면에서 가린 주소를 보고
약관에 동의해 [가입 확인] 을 누르면 로그인되고, 비밀번호는 그 뒤에 만든다). 로그인은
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
   `TRUSTED_IP_HEADER=cf-connecting-ip` (**공개 주소면 필수, 이 이름만** — T-53: 다른 이름은 시작 거부; Cloudflare 가 늘
   덮어쓰는 머리글이라 클라이언트가 보낸 값이 섞이지 않는다. Cloudflare 의 **"Pseudo IPv4"** 는 끈 채로 둔다 — 켜면
   `cf-connecting-ip` 에 가짜 IPv4 가 들어가 IPv6 클라이언트를 /64 로 묶어 세지 못한다), `SESSION_PEPPER=…`, `RESEND_API_KEY=…`,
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
   `python -m server.admin promote <내 주소> --create` — 그 주소의 계정이 없으면 만들 주소를 보여 주고 **그 주소를 다시
   입력해야** (T-53; 잘못 적으면 그 메일함의 주인이 관리자가 되므로) **비밀번호 없는 활성 관리자 계정**을 만든다. 있으면
   `y` 확인 뒤 관리자로 바꾼다. 모든 CLI 명령은 먼저 대상 데이터베이스(`host/dbname`; 사용자 이름·비밀번호는 출력하지
   않음), 접속 방식, 계정 수를 한 줄 출력한다 — 다른 데이터베이스면 멈춘다. `.env` 의 `ACCESS` 가 `accounts` 가 아니면
   거부한다 (`--force` 로만). 바꾸는 명령(promote, demote, assign-orphans, disable, signup)은 `y` 를 입력해 확인한다
   (스크립트에서는 `--yes`).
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
   가입 (이메일 칸만 있다) → 메일의 링크 → "ab***@… 계정의 가입을 확인합니다" + 약관 동의 → [가입 확인] → 로그인됨 →
   "비밀번호를 만들까요?" 가 한 번 나온다. 로그인된 브라우저에서 다른 주소의 확인 링크를 열면 경고가 나오고 확인 단추가
   막혀 있다 (T-53). 없는 주소로 "비밀번호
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
| POST `/auth/signup` | 아니오 | `{email, turnstile?}` (T-52: **비밀번호 없음**; T-53: 표시 이름·약관 필드도 없음 — 모르는 필드는 422) | 202 `{status:"accepted", message}` (있는·없는 주소 같음; 확인 메일은 주소마다 10분에 한 번·하루 3통, 앞서 보낸 링크는 그대로 유효; 새 대기 계정은 확인 메일을 넣을 수 있을 때만 만듦) | 403 `signup_closed`·`signup_full` ("가입 정원이 찼습니다"), 422 `invalid_email`·`invalid_request`, 400 `turnstile_failed` |
| POST `/auth/verify/peek` (T-53) | 아니오 | `{token}` | 200 `{email_masked: "ab***@도메인", terms_version, signed_in_as_other}` — 토큰을 쓰지 않음 | 400 `invalid_token` |
| POST `/auth/verify` | 아니오 | `{token, accept_terms: true, terms_version, display_name?}` (메일 링크 `PUBLIC_ORIGIN/#/verify?token=…` 를 연 확인 화면에서; 약관 동의는 이때 기록, 표시 이름은 이때 적은 것만 — 없으면 비움) | 200 = GET me 본문 (`first_password_allowed: true` 면 15분 안에 메일 코드 없이 첫 비밀번호를 만들 수 있음) + 쿠키 | 400 `invalid_token`, 409 `signed_in_as_other` (다른 계정으로 로그인된 요청 — 토큰을 쓰지 않음)·`terms_outdated`, 422 `terms_not_accepted`, 403 `account_disabled`·`signup_full` |
| POST `/auth/resend-verification` | 아니오 | `{email, turnstile?}` | 202 (같은 본문) | 400 `turnstile_failed` |
| POST `/auth/login` | 아니오 | `{email, password, turnstile?}` | 200 = me + 쿠키 | 401 `invalid_credentials` (확인 전·사용 중지 계정도 같음), 429 `too_many_attempts` (`detail.retry_after`, `detail.turnstile_required`, T-53 `detail.method`·`detail.alternatives` = `["code_login","password_reset"]`)·`busy`, 400 `turnstile_required` (실패가 쌓였거나, T-53: Argon2 자리가 차 있는데 Turnstile 이 없음 — `detail.reason: "busy"`) |
| POST `/auth/code/request` | 아니오 | `{email, turnstile?}` | 202 (같은 본문; **활성 계정에만** 6자리 코드 메일, 10분; 가장 최근 코드 3개가 모두 유효). (주소, 클라이언트 /64) 마다 15분 3번·하루 10번, 받는 주소마다 하루 5통 (재설정과 합쳐)을 넘으면 보내지 않고 같은 202 | 400 `turnstile_failed` |
| POST `/auth/code/login` | 아니오 | `{email, code}` | 200 = me + 쿠키 (T-53: 확인 전 계정은 코드로 확인되지 않음) | 401 `invalid_code`, 403 `account_disabled` (코드가 맞은 뒤에만), 429 `too_many_attempts` (`detail.alternatives` = `["password_login","password_reset"]`) |
| POST `/auth/password/reset-request` | 아니오 | `{email, turnstile?}` | 202 (같은 본문; **활성 계정에만** 링크 `#/reset?token=…`, 30분) | |
| POST `/auth/password/reset/peek` (T-53) | 아니오 | `{token}` | 200 `{email_masked, terms_version, signed_in_as_other}` — 토큰을 쓰지 않음 | 400 `invalid_token` |
| POST `/auth/password/reset` | 아니오 | `{token, new_password}` | 200 = me + 쿠키 (모든 세션 끊김) | 400 `invalid_token`, 409 `signed_in_as_other`, 422 `password_*` |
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
| 그 밖의 모든 `/projects/...` | 예 (소유자만) | 지금과 같음 | 지금과 같음 | 다른 사람·없는 프로젝트 모두 404 `not_found` (같은 본문), 한도: 403 `project_quota`, 413 `payload_too_large`·`storage_quota`, 507 `site_storage_full`, 429 `job_quota` (`detail{limit, queued, requested[, kind]}`)·`job_day_quota`·`export_quota`·`busy` (무거운 요청 동시 한도·계산을 죽인 뒤 쉬는 시간), 503 `heavy_timeout`·`heavy_crashed`, 422 `bootstrap_quota`·`too_many_rows`·`too_many_cells`, T-53: 변경·영향 422 `too_many_operations` (작업 200개 넘음)·`change_too_large` (새 열 × 행 > 업로드 셀 한도) |
| POST `/session` | — | — | 403 `launch_disabled` (계정 모드) | |
| 모든 요청 | — | — | | 429 `too_many_requests` (아래 한도 표), 429 `busy` (처리 중 한도 — 5초 기다린 뒤), 403 `csrf_failed`, 408 `request_timeout` (본문 전체 시간 한도), 413 `payload_too_large` (인증 경로 본문 16 KiB), 400 `bad_client_header` (`cf-connecting-ip` 가 여러 번·목록·주소 아님) |
| launch·local 모드의 모든 요청 | — | — | | 403 `proxied_request` (프록시·터널 머리글이 있으면; T-52) |

### 한도 표 (T-53: 모든 기본값과 `.env` 이름)

원칙: **사이트 전체 한도 앞에는 언제나 클라이언트별·계정별 한도가 먼저 있다** — 한 사람이 전체 자리를 다 써서 남을 막지
못하게. "클라이언트" = 요청한 주소 (`cf-connecting-ip`; IPv6 은 /64, IPv4 에 사상된 IPv6 은 IPv4). "/48" = 더 넓은 묶음
(IPv6 /48, IPv4 /24). "하루" = **움직이는 24시간** (자정에 한꺼번에 풀리지 않음; 1시간 조각). 이름은 `.env` 에 쓰는 것
(셸·서비스 관리 프로그램에서는 앞에 `ANALYSIS03_`).

| 무엇 | 기본값 | `.env` 이름 | 넘으면 |
|---|---|---|---|
| 요청 수, 클라이언트(/64)마다 분당 | 600 | (설정 없음; 코드 기본) | 429 `too_many_requests` |
| 요청 수, /48 마다 분당 | 1200 | (코드 기본) | 429 `too_many_requests` |
| 인증 정보를 받는 경로, /64 마다 분당 | 30 | (코드 기본) | 429 `too_many_requests` |
| 인증 정보를 받는 경로, /48 마다 분당 | 60 | (코드 기본) | 429 `too_many_requests` |
| 처리 중 요청, 클라이언트(/64)마다 (본문을 읽는 동안 포함) | 16 | `CLIENT_INFLIGHT` | 5초 기다린 뒤 429 `busy` |
| 처리 중 요청, 로그인한 사용자마다 | 8 | `USER_INFLIGHT` | 5초 기다린 뒤 429 `busy` |
| 처리 중 인증 요청, 클라이언트마다 (`GET /auth/config`·`/auth/me` 제외) | 4 | `AUTH_CLIENT_INFLIGHT` | 5초 기다린 뒤 429 `busy` |
| 처리 중 인증 요청, 전체 (**본문을 다 읽은 뒤에만** 셈) | 32 | `AUTH_INFLIGHT` | 429 `busy` |
| 인증 경로 본문 크기 / 전체 시간 | 16 KiB / 5초 | (코드 기본) | 413 / 408 |
| 그 밖의 본문 전체 시간 | 선언한 길이(없으면 크기 한도)의 MiB 마다 60초, 적어도 10초 | (코드 기본) | 408 |
| 요청 머리글 읽기 | 10초 | (코드 기본) | 연결 닫음 |
| uvicorn `limit_concurrency` (연결 + 작업; 마지막 안전망) | 400 | (코드 기본) | 503 (uvicorn) |
| Argon2 동시 해시 (프로세스 전체; 64 MiB 씩) | 2 | `HASH_CONCURRENCY` | 줄에 섬 |
| Argon2 줄 길이 / 기다림 | 4 / 5초 | (코드 기본) | 429 `busy` |
| Argon2 줄에 설 수 있는 요청 | Turnstile 을 통과한 요청만 | — | 400 `turnstile_required` (`reason: busy`) |
| 같은 계정·같은 클라이언트의 비밀번호 로그인 동시 | 1 (다음은 3초 기다림) | (코드 기본) | 429 `busy` |
| 로그인 실패 (계정·클라이언트마다; 비밀번호와 코드 **따로**) | 15분에 5번 뒤 30초부터 두 배, 최대 15분 + Turnstile | (코드 기본) | 429 `too_many_attempts` + `alternatives` |
| 활성 세션, 사용자마다 | 20 (가장 오래된 것부터 끊음) | `SESSION_MAX_PER_USER` | — |
| 세션 유휴 / 최대 | 12시간 / 14일 | (코드 기본) | 다시 로그인 |
| 공개 인증 끝점의 최소 응답 시간 | 0.25초 | (코드 기본) | — |
| 확인한 계정 수 (정원) | 500 | `SITE_MAX_USERS` | 403 `signup_full` |
| 확인 대기 계정 수 | 200 (차면 **가장 오래된 대기 계정을 지우고** 받음) | `SITE_MAX_PENDING` | 알림 `alert.pending_cap` |
| 새 대기 계정, 클라이언트(/64·IPv4 주소)마다 하루 | 3 | `SIGNUP_PENDING_PER_CLIENT_DAY` | 같은 202, 만들지 않음 |
| 새 대기 계정, /48 (IPv4 /24) 마다 하루 | 10 | `SIGNUP_PENDING_PER_48_DAY` | 같은 202, 만들지 않음 |
| 확인하지 않은 가입을 지우는 때 | 24시간 | (코드 기본) | — |
| 가입·확인 메일, 사이트 하루 | 100 | `MAIL_SIGNUP_DAY` | 같은 202, 보내지 않음 (새 계정도 만들지 않음) |
| 가입·확인 메일, 요청한 클라이언트(/64)마다 하루 | 5 | `MAIL_SIGNUP_PER_CLIENT_DAY` | 같은 202 |
| 가입·확인 메일, 요청한 /48 마다 하루 | 15 | `MAIL_SIGNUP_PER_48_DAY` | 같은 202 |
| 가입·확인 메일, 받는 주소마다 하루 (요청한 곳과 관계없이) | 3 (+ 같은 주소 10분에 한 번) | `MAIL_SIGNUP_PER_ADDRESS_DAY` | 같은 202 |
| 로그인 코드·재설정 메일, 사이트 하루 | 300 (그 가운데 30 은 관리자 몫) | `MAIL_AUTH_DAY`, `MAIL_AUTH_ADMIN_RESERVE` | 관리자가 아니면 같은 202 (관리자 계정은 사이트 예산으로 거절하지 않음) |
| 인증 메일, 요청한 클라이언트(/64)마다 하루 | 20 | `MAIL_AUTH_PER_CLIENT_DAY` | 같은 202 |
| 인증 메일, 요청한 /48 마다 하루 | 60 | `MAIL_AUTH_PER_48_DAY` | 같은 202 |
| 인증 메일, 받는 주소마다 하루 (코드 + 재설정, 요청한 곳과 관계없이) | 5 | `MAIL_AUTH_PER_ADDRESS_DAY` | 같은 202 |
| 코드 요청, (주소, 클라이언트) 마다 | 15분 3번, 하루 10번 | (코드 기본) | 같은 202 (앞 코드는 그대로) |
| 받아 주는 로그인 코드 | 가장 최근 3개 (각 10분, 시도 5번) | (코드 기본) | 401 `invalid_code` |
| 프로젝트 수 (새 계정) | 5 (2) | `QUOTA_PROJECTS` (`QUOTA_NEW_PROJECTS`) | 403 `project_quota` |
| 업로드 크기 / 셀 / 행 | 20 MiB / 1,000,000 / 50,000 | `QUOTA_UPLOAD_BYTES`, `QUOTA_UPLOAD_CELLS`, `QUOTA_UPLOAD_ROWS` | 413 / 422 |
| 저장 용량, 사용자 / 사이트 | 300 MiB / 20 GiB | `QUOTA_STORED_BYTES`, `SITE_STORAGE_BYTES` | 413 `storage_quota` / 507 |
| 분석 대기 작업 (새 계정) | 120 (40) | `QUOTA_JOBS_ACTIVE` (`QUOTA_NEW_JOBS_ACTIVE`) | 429 `job_quota` |
| 동시 실행 작업 | 1 | `QUOTA_JOBS_RUNNING` | 기다림 (워커가 사용자 사이를 돌아감) |
| 하루 작업 수 (새 계정) — 분석·업로드 읽기 따로 | 500 (150) | `QUOTA_JOBS_PER_DAY` (`QUOTA_NEW_JOBS_PER_DAY`) | 429 `job_day_quota` |
| 업로드 읽기 대기 | 3 | `QUOTA_INGEST_QUEUED` | 429 `job_quota` (`kind: ingest`) |
| 부트스트랩 표본 / 시간당 내보내기 | 10,000 / 60 | `QUOTA_BOOTSTRAP`, `QUOTA_EXPORTS_PER_HOUR` | 422 / 429 |
| 새 계정 기간 | 24시간 | `NEW_ACCOUNT_HOURS` | — |
| 사이트 대기열 길이 (받아들이는 규칙이 아님) | 3000 | `SITE_MAX_QUEUE` | 알림 `alert.queue_length` 만 |
| 작업 시간 한도, 분석 / 업로드 읽기 | 120초 / 120초 | `JOB_TIMEOUT_ANALYSIS_S`, `JOB_TIMEOUT_INGEST_S` | 작업 실패 `job_timeout` |
| 무거운 계산 하위 프로세스 수 (= 전체 동시) | 3 | `HEAVY_GLOBAL` | 3초 기다린 뒤 429 `busy` |
| 무거운 계산, 사용자마다 동시 | 1 (다음은 3초 기다림) | `HEAVY_PER_USER` | 429 `busy` |
| 무거운 계산 시간 한도 (넘으면 **프로세스를 죽임**) | 20초 | `HEAVY_TIMEOUT_S` | 503 `heavy_timeout` |
| 계산을 죽인 사용자가 쉬는 시간 | 30초 | `HEAVY_COOLDOWN_S` | 429 `busy` |
| 무거운 계산 프로세스 메모리 상한 (POSIX `RLIMIT_AS`, 가상 주소 공간) | 3072 MiB (시작 크기 + 256 MiB 보다 작으면 올림) | `HEAVY_MEMORY_MB` | 500 (MemoryError) 또는 503 `heavy_crashed` |
| 변경·영향 요청의 작업 수 / 새 열 × 행 | 200 / 업로드 셀 한도 | (코드 기본) | 422 `too_many_operations` / `change_too_large` |

작업 (F10, T-52, T-53): 워커는 업로드 읽기(ingest)를 먼저 꺼내되 **사용자마다 가장 먼저 넣은 대기 업로드 하나만**, 그것도
그 사용자의 업로드 읽기가 실행 중이지 않을 때만 앞세운다 (업로드를 여러 개 넣어 남의 분석을 밀어내지 못하게). 다른
사용자들이 대기열을 채웠다고 내 작업이 거부되는 일은 없다. 업로드 저장과 읽기 작업 넣기는 한 트랜잭션 — 작업 한도에
걸리면 업로드도 저장하지 않는다 (저장 용량을 차지하지 않음). 계획 실행(`POST P/plan/run`)은 새로 넣을 작업 전체를 한
트랜잭션에서 넣거나 하나도 넣지 않는다.

메일 (T-52, T-53): 요청은 메일을 **데이터베이스 대기열**(`mail_outbox`; 받는 주소·본문은 서버 키로 암호화)에 넣기만 하고,
서버의 배경 작업이 2초마다 꺼내 보낸다 (실패하면 30초·60초·… 뒤 다시, 5번까지; 그 뒤 감사 기록 `alert.mail_failed`).
한도는 넣을 때 센다 (위 표). 로그인 코드·재설정 메일은 **활성 계정에만** 보낸다 (확인 전 → 확인 메일 다시 보내기를
쓰고, 중지 → 보내지 않음; 언제나 같은 202). 대기열 행마다 Resend `Idempotency-Key` (행 id) 를 붙인다 — 보낸 뒤 기록하기
전에 서버가 죽어 같은 행을 다시 보내도 Resend 가 24시간 안에는 한 번만 보낸다. 남는 것: **적어도 한 번(at-least-once)**
— 24시간이 지난 재시도, Resend 가 키를 받기 전의 네트워크 오류, `MAIL_BACKEND=log` 에서는 중복이 있을 수 있다.

무거운 끝점 (T-53): 스냅숏 프로필·범주·행·변경·영향·내보내기, 표 그리기, 요인분석·매핑 제안, 모형, 보고서, 계획 등
(`server.middleware.HEAVY_ROUTES`) 은 서버가 미리 띄운 **하위 프로세스** (`HEAVY_GLOBAL` 개; `server.heavy`) 에서 돈다.
모든 무거운 끝점을 같은 길로 옮겼다 (끝점마다 따로 고치지 않음 — 하위 프로세스는 프로젝트 API 라우터를 그대로 가지고
로그인 정보는 부모가 넘김). 시간 한도를 넘으면 그 프로세스를 **죽여** 자리를 바로 돌려주고 새로 띄운다 (약 1.5초).
계산을 죽인 사용자는 30초 쉰다. 계산 전에 크기도 본다 (변경·영향: 작업 200개, 새 열 × 행). 서버 프로세스의 메모리는
무거운 계산으로 늘지 않는다 (시험: 두 계정이 8초 동안 되풀이해도 0~10 MiB). 하위 프로세스 하나는 라이브러리를 읽은 뒤
약 160 MiB (RSS) — 기본 3개면 약 0.5 GiB 를 늘 쓴다.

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
T-53 에서 더한 것: **남의 확인·재설정 링크로 로그인 CSRF** (링크를 열자마자 보내지 않음 — 가린 주소를 보여 주고 [확인];
다른 계정으로 로그인된 요청은 409, 토큰을 쓰지 않음; 표시 이름·약관 동의는 확인 화면에서), **인증 메일 예산 소진·제3자
메일 폭탄** (활성 계정에만, 받는 주소마다 하루 5통, /48 한도, 관리자 몫), **대기 계정 한도로 가입 닫기** (가장 오래된
것을 지움, 클라이언트·/48 별 하루 한도, 메일을 못 넣으면 만들지 않음), **느린 본문으로 인증 자리 붙잡기** (본문 전체 시간
한도, 인증 본문 16 KiB, 클라이언트별 한도가 전체 한도 앞에, 전체 한도는 본문을 다 읽은 뒤에만), **정답 비밀번호로 Argon2
줄 채우기** (계정·클라이언트별 동시 1, 줄은 Turnstile 통과 요청만, 세션 20개), **무거운 끝점 독차지** (하위 프로세스에서
실행하고 시간 초과면 죽임, 계산 전 크기 검사, 사용자마다 1), 코드 요청이 앞선 코드를 없애던 것 (최근 3개 유효), 틀린
비밀번호가 코드 로그인까지 막던 것 (방법마다 따로 셈), 실패 예약 돌려주기 경쟁(음수 → 500).

막지 못하는 것 (남은 위험): **운영자 PC 가 뚫리면 전부** (DB, 키 저장소, `.env` 의 pepper·API 키가 같은 PC 에 있음).
**Cloudflare 는 TLS 를 풀어 모든 통신(자료·쿠키)을 본다.** Resend 는 받는 주소와 메일(링크·코드)을 본다.
**이메일 계정을 빼앗기면 이 서비스의 계정도 빼앗긴다** (코드 로그인·재설정·확인 링크가 메일에 기댐). 확인 링크로 로그인한
세션을 15분 안에 훔친 사람은 첫 비밀번호를 정할 수 있다. 공격자가 한 계정의 로그인을 계속 실패시키면 주인도 그 방법으로는
최대 15분씩 기다린다 (영구 잠금 없음; 다른 방법 — 코드 로그인·재설정 — 은 막히지 않음; 주소 키만 막힌 경우는 Turnstile
로 통과).

T-53 뒤에도 남는 위험 (분명히):
- **인증 메일 예산**: 받는 주소마다 하루 5통이므로, 공격자가 **활성 계정 주소를 N 개 알거나 가졌으면** 5N 통을 쓸 수
  있다. 관리자가 아닌 몫(`MAIL_AUTH_DAY - MAIL_AUTH_ADMIN_RESERVE` = 270)을 다 쓰려면 54개 주소와, 요청마다 푼 Turnstile,
  그리고 /48 마다 하루 60통 한도를 넘기 위한 여러 /48 이 필요하다. 그러면 그날 다른 보통 사용자의 코드·재설정 메일은
  나가지 않는다 (비밀번호 로그인은 됨). **관리자 계정의 메일은 사이트 예산으로 거절하지 않는다.** 대응: Cloudflare WAF
  요청 한도, `MAIL_AUTH_DAY` 를 메일 업체 한도 안에서 크게.
- **받는 주소 한도로 주인의 메일 막기**: 공격자가 남의 주소로 코드를 5번 요청하면 그 주소는 그날 더 받지 못한다. 그 5통은
  주인의 메일함으로 가고 그 가운데 가장 최근 3개 코드는 10분 동안 주인이 쓸 수 있다 (관리자도 같음 — 관리자는 비밀번호나
  이 PC 의 `python -m server.admin` 으로 들어온다).
- **Turnstile 을 풀 수 있는 공격자**는 Argon2 줄에 설 수 있다 (자리 2, 줄 4). 그래도 계정·클라이언트마다 동시 1 이다.
- 한 사용자가 여러 계정을 만들어 한도를 늘리는 것 (정원·새 계정 한도·클라이언트별 대기 계정 한도만).
- 무거운 계산: 하위 프로세스가 `HEAVY_GLOBAL` 개이므로, 서로 다른 계정 `HEAVY_GLOBAL` 개가 동시에 20초짜리 계산을 되풀이하면
  나머지 사용자는 기다린다 (시간을 넘기면 죽이고 30초 쉬게 하므로 오래가지는 않음; 시험은 두 계정 + 피해자 1 로 성공률
  100%). **Windows 에는 메모리 상한(RLIMIT_AS)을 걸지 않는다** (Job Object 를 쓰지 않음) — 업로드 셀·행 한도와 계산 전
  크기 검사만 묶는다.
- 느린 연결: 머리글 10초, 본문 전체 5초(인증)·10초~(그 밖), 연결 유지 5초. 한 클라이언트는 16개(인증 4개), 한 사용자는
  8개를 넘게 붙잡지 못하고 기다리는 요청은 5초 뒤 429. **Cloudflare 가 본문을 모아서 보낸다고 기대하지 않는다**
  (Cloudflare 의 요청 버퍼링에 기대지 않고 서버가 위 한도를 직접 지킨다). uvicorn `limit_concurrency` (400) 는 마지막
  안전망 — 25 개가 넘는 서로 다른 /64 가 동시에 한도까지 채우는 규모는 Cloudflare WAF 의 몫이다. 클라이언트 쪽 연결은
  Cloudflare 가 끝내므로 이 서버에는 cloudflared 의 연결만 온다.
- 처리 중 요청 수·계정별 로그인 동시 1·무거운 계산 자리는 **서버 프로세스 하나의 메모리**에 있다 (서버를 여러 개 띄우지
  않는 전제). 주소별 분당 요청 한도도 메모리에 있어 서버를 다시 시작하면 0 이 된다 (인증 실패·코드·메일·대기 계정 한도는
  DB 에 있어 유지).
- 메일은 적어도 한 번 (위 "메일").

Cloudflare 가 해 주어야 하는 것: TLS 종료와 Tunnel (공개 포트 없음), `cf-connecting-ip` 를 늘 덮어쓰기 (Pseudo IPv4 끔),
WAF 요청 한도 규칙 (위 12번), "Always Use HTTPS". 본문 버퍼링은 기대하지 않는다.

사용 중지된 계정 (T-52 결정, T-53 바꿈): 비밀번호 로그인은 틀린 비밀번호와 **같은 401** 이다 (비밀번호가 맞았는지 알리지
않음). T-53 부터 중지된 계정에는 코드·재설정 메일도 보내지 않으므로 (메일 폭탄·예산), 화면으로는 상태를 알 수 없다 —
운영자가 알린다. (예전에 보낸 코드가 아직 유효하면 그 코드가 맞은 뒤에만 403 `account_disabled`.)

보존 (T-52): 계정·보안 감사 기록은 180일 뒤 지운다 (한 시간마다의 정리). 계정을 지우면 그 계정의 감사 기록에서 사용자
id·이메일 HMAC 을 지운다. 확인하지 않은 가입은 24시간 뒤 지운다.

## Windows 에서 확인하지 못한 것

이 티켓은 Linux 에서만 시험했다. T-53: 무거운 계산 하위 프로세스 묶음(`server.heavy`)의 spawn·`kill()`·파이프 기다림
(`run_in_executor` 의 `poll`), 메모리 상한 없음(위). Windows 에서: spawn 하위 프로세스의 시작 시간(작업마다 numpy·scipy 를 다시 불러옴, 수 초),
`proc.kill()` (TerminateProcess) 뒤 PostgreSQL 연결 정리, Windows 자격 증명 관리자의 `__server__` 항목, 서비스 관리
프로그램이 워커를 끝낼 때 하위 작업 프로세스도 함께 끝나는지(daemon 하위 프로세스; PID 트리 종료면 함께 끝남), argon2 시간.
