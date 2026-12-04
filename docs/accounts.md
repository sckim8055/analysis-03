# 계정 모드 (ACCESS=accounts) — 인터넷 공개 운영 안내 (T-50, T-52, T-53, T-54, T-55, T-56)

> **처음 몇 주는 `SIGNUP_MODE=invite` 로 운영하세요 (T-56 검토: 누구나 가입(open)은 아직 받아들일 수 없고, 초대 방식은 아래 T-56 의 고친 것을 전제로 받아들일 수 있음).** 이유와 남는 위험은 아래 "T-56" 절.
>
> **메일 없이 운영 (시험 기간; 운영자 결정):** `MAIL_BACKEND=none` 이면 Resend 없이 시작한다. 어떤 메일도 나가지 않으므로
> 가입·메일 코드 로그인·비밀번호 재설정·잠금 알림이 모두 없다 (화면에는 "보낼 수 없음" 안내). 계정은 운영자가 이 PC 에서
> `python -m server.admin add-user <이메일> [--admin]` 으로 만들고 (비밀번호를 물음), 비밀번호를 잊은 사용자는 같은 명령으로 다시
> 정해 준다. 남는 위험: 남의 주소로 틀린 비밀번호를 보내 그 계정의 비밀번호 로그인을 막아도 사용자가 스스로 풀 길(재설정
> 메일)이 없다 — 운영자가 `add-user` 로 풀어 준다. 이 조합은 독립 보안 검토를 받지 않았다.
>
> **Turnstile 없이 시작 (시험 기간 전용; 운영자 결정):** `SIGNUP_MODE=invite` 와 `ALLOW_NO_TURNSTILE=1` 을 함께 두면 Turnstile 키 없이
> 공개 주소로 시작한다 (`open` 방식에서는 시작하지 않음). 이때 열려 있는 것: (1) 로그인 코드·재설정 메일의 익명 몫(하루 25통)을
> 사람 확인 없이 누구나 비울 수 있다 — 알려진 기기 몫과 관리자 몫은 남는다. (2) 비밀번호 실패 물러서기가 "Turnstile 요구" 대신
> "거부" 가 되어, 남의 주소로 틀린 비밀번호를 보내면 그 계정의 비밀번호 로그인이 한동안 막힌다 (코드 로그인·재설정은 따로 셈).
> 이 조합은 독립 보안 검토를 받지 않았다. Turnstile 키를 넣은 뒤 설정을 지운다.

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
   T-54: **`MAIL_PROVIDER_DAY` (필수)** = 메일 서비스의 실제 하루 한도. 지금 쓰는 **Resend 무료 요금제는 하루 100통, 한 달
   3,000통**이므로 `MAIL_PROVIDER_DAY=100`, `MAIL_PROVIDER_MONTH=3000` (선택; 주면 30일 × 하루 예산 ≤ 달 한도를 검사).
   `MAIL_SIGNUP_DAY + MAIL_AUTH_DAY` (기본 30 + 60 = 90) 가 하루 한도보다 크면 (또는 30 × 합이 달 한도보다 크면) 서버가
   시작하지 않고 `--check-config` 가 `문제:` 를 출력한다 — 메일 서비스가 거절하기 전에 서버가 먼저 멈추게. 기본 90통/일 ×
   30일 = 2,700통/월 (무료 3,000 안). (선택) `SIGNUP_MODE=invite` — 초대 링크로만 가입 (아래 "IPv4·NAT 와 초대 링크").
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
   - T-54: `python -m server.admin invite --count N --days D [--note 메모]` — 초대 링크 (가입 N 번, D 일; 링크는 이때 한 번만
     출력되고 데이터베이스에는 HMAC 만 남음). 관리자 화면의 "초대 링크" 에서도 만든다.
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
12. **Cloudflare WAF 요청 한도 규칙 (권장; T-54: 무료 요금제 기준으로 고침)**: Cloudflare **무료 요금제는 요청 한도 규칙이
    하나뿐**이고 기간(period)·차단 시간은 **10초**만 고를 수 있다. 그래서 규칙 하나를 인증 경로에만 쓴다:
    Security → WAF → Rate limiting rules → 규칙 1개: `URI Path` starts with `/api/v1/auth/` **그리고** `Method` = `POST` →
    같은 IP 에서 **10초에 10번**을 넘으면 **10초 차단** (Action: Block). 사람이 로그인·가입하며 10초에 10번을 넘기는 일은
    없고, 자동화된 추측·메일 요청은 분당 60번 안으로 묶인다. 그 밖의 경로(`/api/v1/` 전체)의 주소별 한도는 서버가 지킨다
    (아래 한도 표; 분당 600). 유료 요금제로 바꾸면 예전 권장(인증 POST 1분 20번 → 10분 차단, API 전체 1분 600번)을 더한다.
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
| GET `/auth/config` | 아니오 | — | 200 `{signup_open, terms_version, signup_mail_available, signup_mode, turnstile_site_key, public_origin, password_min_length, password_max_length}` (T-54: `signup_mail_available` = 오늘 가입 확인 메일 예산이 남았는지 — 사이트 전체 값, 주소마다의 정보 아님; `signup_mode` = `open`·`invite`) | |
| GET `/legal` | 아니오 | — | 200 `{version, terms, privacy}` (마크다운) | |
| POST `/auth/signup` | 아니오 | `{email, turnstile?, invite?}` (T-52: **비밀번호 없음**; T-53: 표시 이름·약관 필드도 없음 — 모르는 필드는 422; T-54: `invite` = 초대 링크 `#/signup?invite=…` 의 토큰 — 클라이언트별 대기 계정·메일 한도 대신 초대의 몫) | 202 `{status:"accepted", message}` (있는·없는 주소 같음; 확인 메일은 주소마다 10분에 한 번·하루 3통, 앞서 보낸 링크는 그대로 유효; 새 대기 계정은 확인 메일을 넣을 수 있을 때만 만듦) | 403 `signup_closed`·`signup_full` ("가입 정원이 찼습니다")·`invite_required` (`SIGNUP_MODE=invite` 인데 초대 없음)·`invalid_invite`, 422 `invalid_email`·`invalid_request`, 400 `turnstile_failed` |
| POST `/auth/verify/peek` (T-53) | 아니오 | `{token}` | 200 `{email_masked: "ab***@도메인", terms_version, signed_in_as_other}` — 토큰을 쓰지 않음 | 400 `invalid_token` |
| POST `/auth/verify` | 아니오 | `{token, accept_terms: true, terms_version, display_name?, email?}` (메일 링크 `PUBLIC_ORIGIN/#/verify?token=…` 를 연 확인 화면에서; 약관 동의는 이때 기록, 표시 이름은 이때 적은 것만 — 없으면 비움; T-54: 로그인하지 않았으면 **링크를 받은 주소 전체** `email` 이 있어야 함 — 서버가 정규화해 상수 시간으로 비교, 링크마다 1시간에 5번) | 200 = GET me 본문 (`first_password_allowed: true` 면 15분 안에 메일 코드 없이 첫 비밀번호를 만들 수 있음) + 쿠키 | 400 `invalid_token`·`email_mismatch` (`detail.tries_left`), 409 `signed_in_as_other` (다른 계정으로 로그인된 요청 — 토큰을 쓰지 않음)·`terms_outdated`, 422 `terms_not_accepted`·`email_required`, 429 `too_many_attempts` (주소 입력 5번 넘음), 403 `account_disabled`·`signup_full` |
| POST `/auth/resend-verification` | 아니오 | `{email, turnstile?}` | 202 (같은 본문) | 400 `turnstile_failed` |
| POST `/auth/login` | 아니오 | `{email, password, turnstile?}` | 200 = me + 쿠키 | 401 `invalid_credentials` (확인 전·사용 중지 계정도 같음), 400 `turnstile_required` (실패가 쌓였거나 — T-54: **계정 물러서기 중에도 거부하지 않고 Turnstile 을 요구**, 통과하면 검증함 — 또는 T-53: Argon2 자리가 차 있는데 Turnstile 이 없음 `detail.reason: "busy"`), 429 `too_many_attempts` (Turnstile 이 없는 루프백 시험 서버에서만; `detail.alternatives`)·`busy` |
| POST `/auth/code/request` | 아니오 | `{email, turnstile?}` | 202 (같은 본문; **활성 계정에만** 6자리 코드 메일, 10분; 가장 최근 코드 3개가 모두 유효). T-54: 언제나 짧게 사는 쿠키 `__Host-a03_code` (HttpOnly·Secure·SameSite=Strict, 10분) 를 준다 — 코드는 **그 쿠키를 가진 브라우저에서만** 쓸 수 있다 (이 브라우저에 이미 있으면 같은 값을 다시 씀). (주소, 클라이언트 /64) 마다 15분 3번·하루 10번, 인증 메일 한도(아래 표)를 넘으면 보내지 않고 같은 202 | 400 `turnstile_failed` |
| POST `/auth/code/login` | 아니오 | `{email, code}` (+ 쿠키 `__Host-a03_code`) | 200 = me + 세션 쿠키 + 알려진 기기 쿠키 (T-53: 확인 전 계정은 코드로 확인되지 않음) | 401 `invalid_code` (T-54: 쿠키가 없거나 맞는 코드가 없으면 실패 수·코드 시도 횟수를 **건드리지 않고** 거절; 틀린 코드는 그 브라우저의 코드 시도 횟수만 줄임), 403 `account_disabled` (코드가 맞은 뒤에만), 400 `turnstile_required` (실패가 쌓임) |
| POST `/auth/password/reset-request` | 아니오 | `{email, turnstile?}` | 202 (같은 본문; **활성 계정에만** 링크 `#/reset?token=…`, 30분) | |
| POST `/auth/password/reset/peek` (T-53) | 아니오 | `{token}` | 200 `{email_masked, terms_version, signed_in_as_other}` — 토큰을 쓰지 않음 | 400 `invalid_token` |
| POST `/auth/password/reset` | 아니오 | `{token, new_password, email?}` (T-54: 로그인하지 않았으면 링크를 받은 주소 전체) | 200 = me + 쿠키 (모든 세션 끊김) | 400 `invalid_token`·`email_mismatch`, 409 `signed_in_as_other`, 422 `password_*`·`email_required`, 429 `busy` (T-54: 해시 자리를 기다리지 않음) |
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
| POST `/admin/invites` (T-54) | 관리자+15분 | `{count: 1~1000, days: 1~90, note?}` | 201 `{id, link, count, days}` (링크는 이 응답에서만) | 422 |
| GET `/admin/invites` (T-54) | 관리자+15분 | — | 200 `{invites:[{id, created_at, expires_at, max_uses, used, note, revoked}], signup_mode}` | |
| POST `/admin/invites/{id}/revoke` (T-54) | 관리자+15분 | `{}` | 200 `{revoked}` | 404 |
| GET `/admin/audit?limit=` | 관리자+15분 | — | 200 `{entries:[{id, at, action, detail, user_id}]}` (보안 기록; 이메일 없음) | |
| 그 밖의 모든 `/projects/...` | 예 (소유자만) | 지금과 같음 | 지금과 같음 | 다른 사람·없는 프로젝트 모두 404 `not_found` (같은 본문), 한도: 403 `project_quota`, 413 `payload_too_large`·`storage_quota`, 507 `site_storage_full`, 429 `job_quota` (`detail{limit, queued, requested[, kind]}`)·`job_day_quota`·`export_quota`·`busy` (무거운 요청 동시 한도·계산을 죽인 뒤 쉬는 시간), 503 `heavy_timeout`·`heavy_crashed`, 422 `bootstrap_quota`·`too_many_rows`·`too_many_cells`, T-53: 변경·영향 422 `too_many_operations` (작업 200개 넘음)·`change_too_large` (새 열 × 행 > 업로드 셀 한도); T-54: 422 `change_history_full` (스냅숏의 누적 변경 기록 전체 5,000개 또는 열을 훑는 작업 — 값 바꾸기·새 열·정의 바꾸기·취소 — 300개 넘음; 지금 자료를 엑셀로 내려받아 새로 올리면 처음부터), 422 `too_many_variables` (분석 하나의 변수 이름 300개 넘음), **`POST …/uploads` 는 계정 모드에서 언제나 202** (구조는 `GET …/uploads/{id}`) |
| POST `/session` | — | — | 403 `launch_disabled` (계정 모드) | |
| 모든 요청 | — | — | | 429 `too_many_requests` (아래 한도 표), 429 `busy` (처리 중 한도 — 기다리는 요청은 클라이언트·사용자마다 4개까지 5초, 그다음은 바로; 무거운 계산을 5분 안에 두 번 죽인 뒤 쉬는 동안 `detail.reason: "heavy_cooldown"` 과 실제 남은 `retry_after`), 403 `csrf_failed`, 408 `request_timeout` (본문 전체 시간 한도), 413 `payload_too_large` (인증 경로 본문 16 KiB), 400 `bad_client_header` (`cf-connecting-ip` 가 여러 번·목록·주소 아님) |
| launch·local 모드의 모든 요청 | — | — | | 403 `proxied_request` (프록시·터널 머리글이 있으면; T-52) |

### 한도 표 (T-53·T-54: 모든 기본값과 `.env` 이름)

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
| 처리 중 요청, 클라이언트(/64)마다 (본문을 읽는 동안 포함) | 16 | `CLIENT_INFLIGHT` | 기다림 (아래) 또는 429 `busy` |
| 처리 중 요청, 로그인한 사용자마다 | 8 | `USER_INFLIGHT` | 기다림 (아래) 또는 429 `busy` |
| T-54: 한도가 차 있을 때 기다릴 수 있는 요청, 클라이언트마다 / 사용자마다 / 전체 (각 5초) | 4 / 4 / 32 | `CLIENT_WAITERS`, `USER_WAITERS`, `GLOBAL_WAITERS` | 바로 429 `busy` |
| T-54: 처리 중 요청 전체 (`/health`·`GET /auth/*` 는 빼고 셈 — 그 몫은 늘 남음) | 150 | `GLOBAL_INFLIGHT` | 바로 429 `busy` |
| 처리 중 인증 요청, 클라이언트마다 (`GET /auth/config`·`/auth/me` 제외) | 4 (T-55: `SIGNUP_MODE=invite` 이면 IPv4 클라이언트 8 — 교실) | `AUTH_CLIENT_INFLIGHT` | 기다림 또는 429 `busy` |
| 처리 중 인증 요청, 전체 (**본문을 다 읽은 뒤에만** 셈) | 32 | `AUTH_INFLIGHT` | 429 `busy` |
| 인증 경로 본문 크기 / 전체 시간 | 16 KiB / 5초 | (코드 기본) | 413 / 408 |
| 그 밖의 본문 전체 시간 | 선언한 길이(없으면 크기 한도)의 MiB 마다 60초, 적어도 10초 | (코드 기본) | 408 |
| 요청 머리글 읽기 | 10초 | (코드 기본) | 연결 닫음 |
| uvicorn `limit_concurrency` (연결 + 작업; 마지막 안전망) | 400 | (코드 기본) | 503 (uvicorn) |
| Argon2 동시 해시 (프로세스 전체; 64 MiB 씩) | 2 | `HASH_CONCURRENCY` | 줄에 섬 |
| Argon2 줄 길이 / 기다림 | 4 / 5초 | (코드 기본) | 429 `busy` |
| Argon2 줄에 설 수 있는 요청 | Turnstile 을 통과한 요청만 | — | 400 `turnstile_required` (`reason: busy`) |
| 같은 계정·같은 클라이언트의 비밀번호 로그인 동시 | 1 (다음은 3초 기다림) | (코드 기본) | 429 `busy` |
| T-54: 본인 확인·비밀번호 변경·재설정·계정 삭제 (Turnstile 없는 경로) | 계정마다 동시 1, 해시 줄에서 기다리지 않음 | (코드 기본) | 바로 429 `busy` |
| 로그인 실패 (계정·클라이언트마다; 비밀번호와 코드 **따로**) | 15분에 5번 뒤 Turnstile 필요 (T-54: 계정 물러서기 중에도 **거부하지 않음** — Turnstile 을 통과하면 검증). Turnstile 이 없는 루프백 시험 서버에서만 30초부터 두 배, 최대 15분 거부 | (코드 기본) | 400 `turnstile_required` |
| 활성 세션, 사용자마다 | 20 (가장 오래된 것부터 끊음) | `SESSION_MAX_PER_USER` | — |
| 세션 유휴 / 최대 | 12시간 / 14일 | (코드 기본) | 다시 로그인 |
| 공개 인증 끝점의 최소 응답 시간 | 0.25초 | (코드 기본) | — |
| 확인한 계정 수 (정원) | 500 | `SITE_MAX_USERS` | 403 `signup_full` |
| 확인 대기 계정 수 | 200 (차면 **가장 오래된 대기 계정을 지우고** 받음) | `SITE_MAX_PENDING` | 알림 `alert.pending_cap` |
| 새 대기 계정, 클라이언트(/64·IPv4 주소)마다 하루 | 3 | `SIGNUP_PENDING_PER_CLIENT_DAY` | 같은 202, 만들지 않음 |
| 새 대기 계정, /48 (IPv4 /24) 마다 하루 | 10 | `SIGNUP_PENDING_PER_48_DAY` | 같은 202, 만들지 않음 |
| 확인하지 않은 가입을 지우는 때 | 24시간 | (코드 기본) | — |
| T-54: 메일 서비스의 하루 / 달 한도 (Resend 무료 100 / 3,000) | 없음 (**resend 면 필수**) / 없음 | `MAIL_PROVIDER_DAY`, `MAIL_PROVIDER_MONTH` | 가입 + 인증 예산 > 하루 한도 (또는 30 × 합 > 달 한도) 면 시작·`--check-config` 거부 |
| 가입·확인 메일, 사이트 하루 | 30 (T-54: 100 → 30) | `MAIL_SIGNUP_DAY` | 같은 202, 보내지 않음 (새 계정도 만들지 않음). 화면은 `signup_mail_available: false` 를 보고 "오늘 보낼 수 있는 가입 메일을 다 썼습니다" 라고 알림 |
| 가입·확인 메일, 요청한 클라이언트(/64)마다 하루 | 5 | `MAIL_SIGNUP_PER_CLIENT_DAY` | 같은 202 |
| 가입·확인 메일, 요청한 /48 마다 하루 | 15 | `MAIL_SIGNUP_PER_48_DAY` | 같은 202 |
| 가입·확인 메일, 받는 주소마다 하루 (요청한 곳과 관계없이) | 3 (+ 같은 주소 10분에 한 번) | `MAIL_SIGNUP_PER_ADDRESS_DAY` | 같은 202 |
| 로그인 코드·재설정 메일, 사이트 하루 | 60 | `MAIL_AUTH_DAY` | (아래 몫의 합이 이 값을 넘으면 시작 거부) |
| T-55: 인증 메일 몫 — 알려진 기기 (그 주소의 `__Host-a03_device` 쿠키를 가진 요청) | 25 | `MAIL_AUTH_KNOWN_DAY` | 같은 202; `/auth/config` 의 `auth_mail_available.known = false` |
| T-55: 인증 메일 몫 — 익명 (그 밖의 모든 요청; **다른 몫을 쓸 수 없음**) | 25 | `MAIL_AUTH_ANONYMOUS_DAY` | 같은 202; `auth_mail_available.anonymous = false` — 로그인·재설정 화면이 "오늘은 보낼 수 없습니다" 를 정직하게 알림 |
| T-55: 인증 메일 몫 — 관리자 (관리자 계정의 코드·재설정, 비밀번호 잠금 알림; **단단함** — 관리자도 넘지 못함) | 10 | `MAIL_AUTH_ADMIN_RESERVE` | 같은 202 |
| 인증 메일, 요청한 클라이언트(/64)마다 하루 | 6 (T-55: 20 → 6) | `MAIL_AUTH_PER_CLIENT_DAY` | 같은 202 |
| 인증 메일, 요청한 /48 (IPv4 /24) 마다 하루 | 6 (T-55: 60 → 6 — 익명 몫 25 보다 한참 아래여야 시작) | `MAIL_AUTH_PER_48_DAY` | 같은 202 |
| T-54: 인증 메일, (받는 주소, 요청한 /48 — IPv4 는 /24) 마다 하루 | 5 | `MAIL_AUTH_PER_ADDRESS_NETWORK_DAY` | 같은 202 |
| 인증 메일, 받는 주소마다 하루 (코드 + 재설정, 모든 곳 합쳐) | 15 (T-54: 5 → 15) — T-55: 닿은 뒤에도 **받는 주소마다 한 시간에 한 통** (이 경로는 늘 Turnstile 을 통과한 요청) | `MAIL_AUTH_PER_ADDRESS_DAY` | 같은 202 |
| T-55: 알려진 기기가 아닌 요청의 비밀번호 실패, 계정마다 하루 (있는·없는 주소가 같음) | 50 | `PASSWORD_UNKNOWN_DEVICE_DAY` | 429 `password_locked` (해시도 하지 않음; 알려진 기기·코드 로그인·재설정은 열림), 주인에게 하루 한 통 알림 (T-56: 알림 몫 5/일 + 재설정 링크) |
| T-55: 가입 완료 | 확인 화면에서 **비밀번호를 반드시** 정함 (코드만 쓰는 계정 없음) | — | 422 (비밀번호 규칙); 비밀번호 없는 예전 계정·`promote --create` 계정의 코드 로그인은 403 `password_setup_required` → 재설정 링크로 비밀번호를 만든 뒤 |
| T-54: 알려진 기기(그 주소로 로그인한 적이 있는 브라우저; 서명한 쿠키 `__Host-a03_device`, 90일)의 인증 메일 — 받는 주소 한도 대신 | 기기마다 하루 5 | `MAIL_KNOWN_DEVICE_DAY` | 같은 202 |
| 코드 요청, (주소, 클라이언트) 마다 | 15분 3번, 하루 10번 | (코드 기본) | 같은 202 (앞 코드는 그대로) |
| 받아 주는 로그인 코드 | 그 코드를 요청한 브라우저(쿠키)에서, 가장 최근 3개 (각 10분, 시도 5번) | (코드 기본) | 401 `invalid_code` |
| T-54: 확인·재설정 화면의 주소 입력 | 링크마다 1시간에 5번 | (코드 기본) | 429 `too_many_attempts` |
| T-54: 가입 방식 | `open` | `SIGNUP_MODE` (`open`·`invite`) | `invite` 면 초대 없는 가입 403 `invite_required` |
| 프로젝트 수 (새 계정) | 5 (2) | `QUOTA_PROJECTS` (`QUOTA_NEW_PROJECTS`) | 403 `project_quota` |
| 업로드 크기 / 셀 / 행 | 20 MiB / 500,000 / 25,000 (T-54: 1,000,000 / 50,000 에서 줄임 — 아래 측정표) | `QUOTA_UPLOAD_BYTES`, `QUOTA_UPLOAD_CELLS`, `QUOTA_UPLOAD_ROWS` | 413 / 422 |
| 저장 용량, 사용자 (T-55: **모든 쓰기** — 업로드·스냅숏·변경 기록·문서·실행 결과·작업; 저장소의 회계 함수 하나) | 300 MiB | `QUOTA_STORED_BYTES` | 413 `storage_quota` |
| T-55: 사이트 저장 — 전체 저장 바이트 / DB 볼륨 여유 공간 | 20 GiB / 5 GiB 아래면 | `SITE_MAX_STORED_GB` (예전 `SITE_STORAGE_BYTES` 도 읽음), `SITE_MIN_FREE_GB`, `SITE_DB_VOLUME` (PostgreSQL 데이터 폴더; 비우면 DB 가 알려 주는 `data_directory` — 권한이 없으면 여유 공간을 재지 못함, 시작 때 경고) | 507 `site_storage_low` (모든 쓰기), 관리자 알림 `alert.site_storage` (한 시간에 한 번), `/health` = `degraded` |
| T-55: 문서 버전 (종류마다) / 문서 본문 / light 경로 JSON 본문 | 최근 20개 / 1 MiB / 1 MiB (T-56: light 64 KiB) | (코드 기본) | 오래된 버전은 같은 트랜잭션에서 지움 / 413 `doc_too_large` / 413 |
| T-55: 사유·레이블 / 변경 작업자 이름 (모든 모드) | 500자 / 100자 | (코드 기본) | 422 |
| T-55: JSON 응답 크기 (모든 모드) | 8 MiB | (코드 기본) | 413 `response_too_large` (쪽을 나누거나 범위를 좁히라는 안내) |
| T-55: 변수 프로필 | 변수마다 많은 순 상위 50 개 값 (`truncated`·`distinct`), 척도 밖 셀 앞 50 개 (`out_of_range_count`), 한 쪽 50 열 | (코드 기본) | 422 (`limit` > 50) |
| T-55: 응답 보내기 — 전체 시간 한도 JSON / 내려받기 | 60초 / 300초 (64 KiB 조각, 클라이언트가 읽는 만큼; 처리 중 수는 다 보낼 때까지) | (코드 기본) | 나머지를 버리고 연결을 닫음 |
| T-55: 동시 내려받기 (.xlsx·.docx·.zip), 사용자마다 | 2 | `USER_DOWNLOADS` | 429 `busy` |
| T-55: 무거운 계산 시간 예산, 사용자마다 (계산 자리를 쥔 벽시계 시간) | 움직이는 10분에 90초 (절반을 넘으면 줄에서 양보) | `HEAVY_BUDGET_S`, `HEAVY_BUDGET_WINDOW_S` | 429 `heavy_budget` + `retry_after` (화면은 자동으로 3번까지 다시) |
| T-55: 작업 실행 시간, 사용자마다 하루 (움직이는 24시간) | 30분 | `QUOTA_JOB_RUNTIME_S_DAY` | 429 `job_runtime_quota` (새 작업을 넣지 않음) |
| T-55: 작업 하위 프로세스 메모리 상한 (POSIX `RLIMIT_AS`) | `HEAVY_MEMORY_MB` 와 같음 (1024 MiB). **Windows 에는 상한 없음** | `HEAVY_MEMORY_MB` | 작업 실패 (MemoryError) 또는 `job_crashed` |
| 분석 대기 작업 (새 계정) | 120 (40) | `QUOTA_JOBS_ACTIVE` (`QUOTA_NEW_JOBS_ACTIVE`) | 429 `job_quota` |
| 동시 실행 작업 | 1 | `QUOTA_JOBS_RUNNING` | 기다림 (워커가 사용자 사이를 돌아감) |
| 하루 작업 수 (새 계정) — 분석·업로드 읽기 따로 | 500 (150) | `QUOTA_JOBS_PER_DAY` (`QUOTA_NEW_JOBS_PER_DAY`) | 429 `job_day_quota` |
| 업로드 읽기 대기 | 3 | `QUOTA_INGEST_QUEUED` | 429 `job_quota` (`kind: ingest`) |
| 부트스트랩 표본 / 시간당 내보내기 | 10,000 / 60 | `QUOTA_BOOTSTRAP`, `QUOTA_EXPORTS_PER_HOUR` | 422 / 429 |
| 새 계정 기간 | 24시간 | `NEW_ACCOUNT_HOURS` | — |
| 사이트 대기열 길이 (받아들이는 규칙이 아님) | 3000 | `SITE_MAX_QUEUE` | 알림 `alert.queue_length` 만 |
| 작업 시간 한도, 분석 / 업로드 읽기 | 120초 / 120초 | `JOB_TIMEOUT_ANALYSIS_S`, `JOB_TIMEOUT_INGEST_S` | 작업 실패 `job_timeout` |
| 무거운 계산 하위 프로세스 수 (= 전체 동시) | T-54: max(1, 코어 수 − 1), 많아야 3 (2 코어 PC = 1) | `HEAVY_GLOBAL` | 줄에서 기다린 뒤 (T-55: 15초) 429 `busy` (줄은 사용자 사이를 돌아가며; 사용자마다 4·전체 16 개까지 기다림, 그다음은 바로 429) |
| 무거운 계산, 사용자마다 동시 | 1 (다음은 줄에서 15초) | `HEAVY_PER_USER`, `HEAVY_WAIT_S` | 429 `busy` |
| 무거운 계산 시간 한도 (넘으면 **프로세스를 죽임**) | 20초 | `HEAVY_TIMEOUT_S` | 503 `heavy_timeout` |
| 계산을 죽인 사용자가 쉬는 시간 | 30초 — T-54: **5분 안에 두 번째로 죽였을 때만** (한 번의 시간 초과로는 쉬지 않음) | `HEAVY_COOLDOWN_S` | 429 `busy` (`reason: heavy_cooldown`, 실제 남은 `retry_after`) |
| 무거운 계산 프로세스 메모리 상한 (POSIX `RLIMIT_AS`, 가상 주소 공간) | T-54: 1024 MiB (3072 에서 줄임; 시작 크기 + 256 MiB 보다 작으면 올림). **Windows 에는 상한 없음** | `HEAVY_MEMORY_MB` | 500 (MemoryError) 또는 503 `heavy_crashed` |
| T-54: 무거운 계산 프로세스를 띄우지 못할 때 다시 띄우기 | 2, 4, 8 … 초 뒤, 최대 60초 간격 (그동안 `/health` 의 `status` = `degraded`) | (코드 기본) | — |
| T-54: 스냅숏의 누적 변경 기록 — 전체 / 열을 훑는 작업 | 5,000 / 300 | (코드 기본) | 422 `change_history_full` |
| T-54: 분석 요청 하나의 변수 이름 수 (계정 모드) | 300 | (코드 기본) | 422 `too_many_variables` |
| T-54: 종료 신호(Ctrl+C·SIGTERM·CTRL_BREAK) 뒤 강제 종료까지 | 8초 (uvicorn 정상 종료 6초) — 신호를 받자마자 무거운 계산 프로세스를 죽이고 워커를 끝내기 시작 | (코드 기본) | 강제 종료 (워커도 죽임) |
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
(T-54: `server.routeclass` 의 heavy 경로 — 아래 "경로 분류") 은 서버가 미리 띄운 **하위 프로세스** (`HEAVY_GLOBAL` 개; `server.heavy`) 에서 돈다.
모든 무거운 끝점을 같은 길로 옮겼다 (끝점마다 따로 고치지 않음 — 하위 프로세스는 프로젝트 API 라우터를 그대로 가지고
로그인 정보는 부모가 넘김). 시간 한도를 넘으면 그 프로세스를 **죽여** 자리를 바로 돌려주고 새로 띄운다 (약 1.5초).
계산을 죽인 사용자는 (T-54: 5분 안에 두 번째면) 30초 쉰다. 계산 전에 크기도 본다 (변경·영향: 작업 200개, 새 열 × 행). 서버 프로세스의 메모리는
무거운 계산으로 늘지 않는다 (시험: 두 계정이 8초 동안 되풀이해도 0~10 MiB). 하위 프로세스 하나는 라이브러리를 읽은 뒤
약 160 MiB (RSS) — T-54 기본(2 코어 PC 에서 1개)이면 약 0.16 GiB, 3개면 약 0.5 GiB 를 늘 쓴다.

Turnstile (F10; T-52 부터 공개 주소에서 필수): 화면이 가입·코드 요청·재설정·(실패가 쌓인 뒤의) 로그인에서만
`https://challenges.cloudflare.com/turnstile/v0/api.js` 를 불러 위젯을 그린다. 정적 화면의 CSP 는 그때만 그 출처
하나를 `script-src`·`frame-src` 에 더한다 (server.static).

작업 실패 코드 (GET jobs·uploads 의 `error.code`): `job_timeout` (시간 한도), `job_crashed` (작업 프로세스 비정상 종료).

## T-55: 다섯 번째 보안 검토 반영 — 무엇이 바뀌었고 무엇이 남았나

**저장 (F1).** 사용자 탓으로 돌릴 수 있는 모든 쓰기(프로젝트, 업로드, 스냅숏, 변경 기록, 문서와 그 버전, 분석 실행과
결과, 작업 지시·결과, 작업 상태 문서)는 저장소(`store.storage`)의 회계 함수 하나를 같은 트랜잭션·소유자 잠금 아래에서
거친다 — 쓰기 전에 그 사용자의 지금 사용량(행마다 `pg_column_size` 합 + 행 100 바이트; 실제로 저장된 크기)을 재고 넘으면
413. 내 계정의 사용량도 같은 쿼리다 (시험: 실제 행 크기 합과 1 % + 행당 120 바이트 안). 작업·실행 오류와 감사 기록만은 크기가
묶여 있어 거절하지 않는다 (한도를 넘은 사용자의 작업이 "실행 중" 에 머물지 않게; 사용량에는 들어감). 변경 기록은 이제 덧붙여
저장한다 (새 행 = 새 작업만 + 앞 행 `prev_id`; 예전 행은 그대로 읽힘) — 300 작업에서 저장 바이트가 예전 방식의 약 1/50.
정책은 데이터베이스(`site_setting.storage_policy`)에 있어 무거운 계산 하위 프로세스·워커·작업 하위 프로세스가 모두 같은 규칙을
따른다 (launch·local 로 시작하면 지움 — 길이 한도는 모든 모드에 남음). 측정: 검토자의 문서 되풀이(22.9 MB/s) 는 한도
3 MiB 시험에서 17 번 뒤 413 (버전 20 개만 남음), 한 작업짜리 변경 되풀이는 32 번 뒤 413; 사용량은 한도를 넘지 않음.

**응답 (F2).** 계정 모드의 응답은 64 KiB 조각으로 클라이언트가 읽는 만큼만 보낸다. 무거운 계산의 256 KiB 넘는 본문은
하위 프로세스가 응답마다 새 키로 암호화한 임시 파일(운영체제 임시 폴더의 `a03-spool-*`, 0700)에 쓰고 부모는 조각씩 풀어
보낸다 — 평문은 디스크에 없고, 다 보내거나 시간 한도(JSON 60초·내려받기 300초)가 지나면 지운다. 계산 자리는 답이 나오면
바로 돌려주고, 처리 중 수는 다 보낼 때까지 그대로 둔다. 측정 (실제 uvicorn + 하위 프로세스, 7 MiB JSON 을 읽지 않는 연결
7 개): 부모 RSS +2.8 MiB (임시 파일 없이 = 예전 방식 +43.6 MiB), 그동안 다른 사용자의 무거운 요청 200 (0.1초), 시간 한도 뒤
자리가 돌아오고, 클라이언트가 닫으면 0.05초 안에 돌아옴.

**인증 (F3·F5·F6).** (a) 가입은 확인 화면에서 비밀번호를 정해야 끝난다. (b) 인증 메일은 몫으로: 알려진 기기 25, 익명 25,
관리자 10 (합 60 = `MAIL_AUTH_DAY`; 가입 30 과 합 90 ≤ Resend 무료 100). 익명 요청은 /48 하루 6 통이고 다른 몫을 쓸 수
없다 — 익명 몫을 다 쓰는 데 /48 다섯 곳 이상이 들고, 그래도 알려진 기기의 주인과 관리자는 받는다. (c) 받는 주소 상한(15)
뒤에도 주소마다 한 시간에 한 통 — 주인을 계속 막으려면 공격자가 매시간 Turnstile 을 풀어야 한다. (d) 비밀번호 추측:
알려진 기기가 아니면 계정마다 하루 50 번 — **최악의 추측 수 = 계정마다 하루 50 번 (1년 18,250 번)**, 그 안에서도 15분에 5 번
뒤로는 시도마다 Turnstile. 잠그는 비용: 공격자는 매일 Turnstile 50 번을 풀어야 그 계정의 "처음 보는 기기에서 비밀번호" 만
닫을 수 있고, 주인은 전에 로그인한 기기·이메일 코드·재설정으로 그대로 들어온다 (주인에게 하루 한 통 알림).

**계산 몫 (F4).** 사용자마다 무거운 계산 시간 예산 (10분에 90초; 넘으면 429 `heavy_budget` + `retry_after`), 절반을 넘은
사용자는 줄에서 양보, 예산 안이면 15초까지 기다림. 화면은 429 `busy`·`heavy_budget` 를 `retry_after` 를 따라 3번까지 다시
보낸다 (GET·PUT·DELETE; "잠시 기다리는 중" 표시). 프로젝트를 열 때의 `GET …/workspace` 는 프로젝트 상태 지문(문서 버전·
스냅숏·작업·실행의 작은 집계)이 같으면 부모가 기억한 응답이다. 측정 (예산을 4초/30초로 줄인 같은 비율의 시험; 공격자 = 내보내기
3 개 동시 + 변경 되풀이, 요청마다 1초 계산): 피해자의 무거운 요청 30/30 성공 (화면의 재시도 규칙), 중앙값 0.21초, p95 1.26초,
최대 22초 (한 번 `busy` 뒤 재시도).

**작업 (F7).** 워커는 하나이고 작업은 사용자 사이를 돌아가며 하나씩 돈다 — 내 작업이 기다리는 시간은 최악으로 (앞선
다른 사용자 수 k) × 작업 시간 한도 (120초); 사용자마다 동시 실행 1 이므로 k ≤ 활성 사용자 수 − 1. 사용자마다 하루 작업 실행
시간 30분 (넘으면 새 작업 거부 `job_runtime_quota`) 이 한 사람이 워커를 하루 종일 차지하지 못하게 한다. 부트스트랩 10,000
(한도 25,000 행, 2 코어·BLAS 1 스레드): 모형 4·6·7·14·59 (매개 1~3, 공변량 5) 10~13초, 가장 무거운 경우 (모형 4, 매개 10 +
공변량 10) 54초 — 작업 시간 한도 120초 안이므로 부트스트랩 한도는 그대로 둔다. 작업 하위 프로세스에도 POSIX 메모리 상한
(`HEAVY_MEMORY_MB`) — 시험: 상한 위 할당은 거절되고 작업만 실패, 시간 한도를 넘은 작업은 2.1초 만에 죽임.

**처음 몇 주는 `SIGNUP_MODE=invite` 를 권한다.** 초대 방식이면 다음이 사라진다: 익명 가입으로 대기 계정·가입 메일 예산을
채우기, 남의 주소로 가입 메일 보내기, 가입 정원 채우기, 새 무료 계정을 여럿 만들어 계정마다의 한도(저장 300 MiB, 계산 예산,
작업 시간, 동시 1)를 곱하기. 남는 것: 로그인 화면의 코드·재설정 요청 (익명 인증 메일 몫 25 를 바닥내기 — 알려진 기기·관리자
몫은 남음), 비밀번호 추측 (계정마다 하루 50), 초대받은 계정 하나가 자기 한도 안에서 쓰는 자원, Cloudflare 앞단을 넘는 대량
요청 (WAF 규칙의 몫).

**남은 위험 (분명히).** 저장 용량 회계는 사용량을 쓰기마다 다시 잰다 (사용자의 행 수에 비례하는 작은 집계; 수만 행이면 쓰기마다
수십 ms). 사이트 전체 합과 여유 공간은 프로세스마다 10초 동안 기억하므로 그 사이의 쓰기는 사용자 한도로만 묶인다. 같은 열
되풀이 변경처럼 거절된 쓰기는 트랜잭션을 되돌리므로 디스크에 남지 않지만, 응답 임시 파일은 보내는 동안 (최대 300초) 디스크를
쓴다 (사용자마다 처리 중 8 · 내려받기 2 개 × 응답 크기). 알려진 기기 몫은 공격자가 자기 계정 여럿의 알려진 기기로 쓸 수 있다
(기기마다 하루 5, /48 하루 6 — 25 를 다 쓰려면 /48 다섯 곳 + 계정 다섯 개). Windows 에는 작업·계산 하위 프로세스의 메모리 상한이
없다.

### 운영자 확인 목록 (T-55; 공개 전과 공개 뒤 첫 주)

검토서의 (e) 절 원문은 이 작업 환경에 없어, 이 티켓의 항목에서 운영자 PC 에서만 확인할 수 있는 것 일곱 가지를 적는다.

1. `python -m server --check-config` 가 OK 이고 `SITE_DB_VOLUME` (PostgreSQL 데이터 폴더) 를 적었는지 — 시작 로그에 "DB 볼륨의
   여유 공간을 잴 수 없음" 경고가 없어야 한다. 그 볼륨의 여유 공간이 `SITE_MIN_FREE_GB` (5) 보다 넉넉한지.
2. `/health` 가 `ok` 인지 (`degraded` = 무거운 계산 프로세스를 띄우지 못함 또는 저장 공간 부족). 관리 화면의 보안 기록에
   `alert.site_storage`·`alert.mail_site_cap` 이 없는지 매일 본다.
3. 운영체제 임시 폴더가 데이터베이스와 같은 디스크에 있고 여유가 있는지 (큰 응답의 암호화 임시 파일 `a03-spool-*`; 서버가
   끝나면 지우고, 죽은 서버가 남긴 하루 넘은 폴더는 다음 시작 때 지움).
4. 메일: `MAIL_PROVIDER_DAY`·`MAIL_PROVIDER_MONTH` 를 실제 요금제 값으로 적고, Resend 대시보드의 하루 보낸 수가 90 을 넘지 않는지.
5. 처음 몇 주는 `SIGNUP_MODE=invite` (위). 열 때는 Cloudflare 의 요청 수 규칙 (아래 WAF) 을 먼저 켠다.
6. 작업 관리자에서 하위 프로세스(무거운 계산 `HEAVY_GLOBAL` 개 + 작업 하나)의 메모리를 하루 한 번 본다 — Windows 에는 상한이
   없으므로 PC 메모리가 `HEAVY_GLOBAL + 1` × 약 1 GiB 를 견디는지.
7. 실제 터널 뒤에서 큰 내려받기(보고서 .docx·재현 .zip)를 느린 회선으로 받아 보고 300초 안에 끝나는지 (아니면 데이터를 줄이거나
   한도를 조정). 위의 "운영자 PC 에서 실제 터널 뒤에서 확인할 것" 도 함께.

## T-56: 여섯 번째 보안 검토 반영 — 무엇이 바뀌었고 무엇이 남았나

검토 판정: 누구나 가입(`SIGNUP_MODE=open`) 은 **받아들일 수 없음**, 초대 방식(`invite`) 은 N2 를 고친다는 조건으로 받아들일 수
있음. **그래서 처음 몇 주는 `SIGNUP_MODE=invite` 로 운영한다** (가입 정원·대기 계정·가입 메일·계정을 여럿 만들어 계정마다의
한도를 곱하는 길이 모두 사라짐). 아래 측정값은 이 저장소의 시험(2 코어 CI 상자, 실제 PostgreSQL; Cloudflare 없음)에서 잰 것이다.

### 한도 표 (T-56 에서 더하거나 바뀐 것)

| 무엇 | 기본값 | `.env` 이름 | 넘으면 |
|---|---|---|---|
| N2: 인증 메일 예산 (몫의 합) | 65 = 알려진 기기 25 + 익명 25 + 관리자 10 + **잠금 알림 5** (가입 30 과 합 95 ≤ Resend 무료 100; 예전 60) | `MAIL_AUTH_DAY`, `MAIL_NOTICE_DAY` | 시작 거부 (합이 맞지 않으면) |
| N2: 받는 주소마다 하루 3통 뒤의 코드 메일·모든 잠금 알림 | 어느 브라우저에서나 쓰는 **재설정 링크**를 함께 (24시간, 한 번, 주소 전체 입력은 그대로) | (코드 기본) | — |
| N2: 받는 주소 상한 뒤의 한 시간 한 통 | 그 주소로 오늘 이미 3통 이상 보내게 한 곳(/48, IPv4 /24)에서 온 요청에는 주지 않음 | (코드 기본) | 202 + `mail_limited: true` (정직한 안내; 없는 주소도 같은 수에서 같은 답) |
| N2: `password_locked` 의 `retry_after` | 움직이는 24시간 창에서 실패 수가 한도 아래로 내려가는 실제 초 | — | — |
| N2·N7: 알려진 기기 쿠키 | 서명에 계정 시대(비밀번호 해시에서 유도) — 비밀번호 변경·재설정이면 앞서 준 쿠키가 모두 무효 | — | — |
| N1: 계정 감사 기록 (project_id 없음), 주체(사용자·주소 HMAC·익명) × 종류마다 | 움직이는 24시간 20 행 + 되풀이 행 1 (`{"repeated": n}`) | (코드 기본) | 거절하지 않고 되풀이 행의 수만 올림 |
| N1: 사용자 id 없는 계정 감사 기록, 종류마다 사이트 전체 | 하루 2,000 행 + 되풀이 행 1 | (코드 기본) | 같음 |
| N1: 표시 이름 바꾸기, 사용자마다 | 하루 20 (바뀌는 것이 없으면 쓰지도 세지도 않음) | (코드 기본) | 429 `too_many_requests` (+ `retry_after`) |
| N1: 사이트 저장 합 | 프로젝트 행 + **계정 수준 행** (감사 기록 전체·계정·세션·토큰·횟수·초대·메일 대기열) | `SITE_MAX_STORED_GB` | 507 (표시 이름 쓰기 포함; 보안 감사 기록은 거절 없이 되풀이 행으로) |
| N3: light 경로 JSON 본문 | 64 KiB (예전 1 MiB; 문서 1 MiB 는 heavy 경로 `PUT docs/*` 에서 하위 프로세스가 풂) | (코드 기본) | 413 |
| N3: JSON 모양 (파서 전에) | 중첩 32 단계, 원소 heavy 20,000 · light 2,000 | (코드 기본) | 422 `json_too_complex` |
| N3: 처리 중 JSON 요청 본문, 사용자마다 (업로드 제외) | 2 MiB (선언한 길이로 예약) | (코드 기본) | 429 `busy` |
| N4: 하루 쓰기 예산, 사용자마다 (업로드·스냅숏·변경 기록·문서; **지운 자료도 셈**) | 저장 한도 × 3 (300 MiB → 900 MiB, 새 계정 50 MiB → 150 MiB) | (저장 한도에서) | 413 `daily_write_quota` (`retry_after`·`reset_at`); 내 계정에 "오늘 쓴 양" |
| N5: 새 계정 저장 한도 (확인한 지 7일 안, 확인 전 포함) | 50 MiB (그 뒤 300 MiB; 관리자 재정의가 우선) | `QUOTA_NEW_STORED_BYTES`, `NEW_STORAGE_DAYS` | 413 `storage_quota` |
| N6: 새 계정(확인한 지 `NEW_ACCOUNT_HOURS` 안)의 무거운 계산 예산 | 절반 (10분에 45초) | (`HEAVY_BUDGET_S` 의 절반) | 429 `heavy_budget` |
| N7: 큰 응답 임시 폴더 | `file:` 키 저장소 폴더 옆 `a03-spool` (아니면 시스템 임시 폴더); 여유가 본문 + 512 MiB 보다 작으면 쓰지 않음 | `SPOOL_DIR` | 507 `site_storage_low` (`reason: spool_free_space`) |
| N7: 공개 주소의 계정 모드에서 DB 볼륨 | **반드시** (여유 공간을 잴 수 있어야) | `SITE_DB_VOLUME` | 시작·`--check-config` 거부 |

`SITE_MAX_STORED_GB` 와 사용자 수: 사이트 합 = (사용자 수 × 사용자 저장 한도) 가 넘을 수 있는 최댓값이다. 기본(20 GiB, 300 MiB)
이면 가득 찬 사용자 68 명이면 사이트 보호(507)가 켜진다 (검토의 "69 계정"). 새 계정은 첫 7일 50 MiB 이므로 새로 만든 계정만으로는
409 개가 필요하고, 하루 쓰기 예산(한도 × 3)이 하루에 채울 수 있는 양을 묶는다. 운영 기준: `SITE_MAX_STORED_GB` ≥ (예상 활성
사용자 × 300 MiB) × 1.5, 그리고 DB 볼륨 여유 ≥ `SITE_MAX_STORED_GB` + `SITE_MIN_FREE_GB`. 보호가 켜지면 관리 화면 "사이트 사용량"
에 경고와 **저장 용량 상위 10 사용자** 가 보이고 (`python -m server.admin usage` 도 같음), 보안 기록 `alert.site_storage` 에 상위
10 사용자 id 와 바이트가 남는다.

`HEAVY_GLOBAL` (4 코어 이상): 기본은 max(1, 코어 − 1) 이고 많아야 3 — 4 코어 PC 면 3 이 맞다. 늘리면 프로세스마다 약 160 MiB
(+ 계산 중 `HEAVY_MEMORY_MB` 까지) 를 더 쓰고 API 부모·PostgreSQL·워커가 쓸 코어가 줄어든다 (Windows 에는 메모리 상한이 없다).

### 항목마다: 바뀐 것, 시험, 측정값, 남은 위험

**N2 (높음) 처음 쓰는 기기의 영구 잠금.** 받는 주소마다 하루 4번째부터의 코드 메일과 잠금 알림에 어느 브라우저에서나 쓰는
재설정 링크 (24시간; 새 재설정 링크가 앞선 것을 없애지 않음 — 공격자가 부른 다음 메일이 주인이 열고 있는 링크를 끊지 못함).
재설정을 마치면 그 기기는 그 응답에서 알려진 기기 쿠키를 받고, `password_locked` 가 풀리고, 남은 재설정 링크는 모두 끝난다.
잠금 알림은 자기 몫(5/일). 시험 `tests/test_t56_n2.py`: 공격자가 /48 스무 곳에서 사슬 전체 (비밀번호 60 번 → 50 번 검증 뒤
`password_locked`; 코드 요청 40 번) → 주인에게 간 코드 메일 16 통 가운데 13 통에 재설정 링크, 주인은 **처음 쓰는 브라우저에서
공격자가 부른 메일 한 통의 링크로** 재설정 → 바로 비밀번호 로그인, 또 다른 새 기기에서도 됨, 예전 기기 쿠키는 무효. 공격자의 비용:
Turnstile 45 (추측) + 40 (메일) = **85 번/일** 로도 주인을 막지 못한다 (주인의 최악 = 메일 한 통 기다리기; 공격자가 메일을
부르지 않으면 주인 스스로의 요청이 그 시간의 자리를 얻음). 없는 주소도 같은 수에서 같은 `mail_limited` 답 (시험). 남은 위험:
공격자가 /48 을 많이 가지면 곳마다 2 통씩 써서 한 시간 자리를 먼저 얻을 수 있다 (그래도 그 메일에 링크가 있음); 재설정 링크는
24시간 메일함에 남는다 (메일함 = 신뢰의 뿌리; 주소 전체 입력은 그대로); 익명 몫(25)을 바닥내면 그날 처음 쓰는 기기의 주인은
**공격자가 부른 메일의 링크**에 기대야 한다.

**N1 (높음) 계정 감사 기록.** 한 곳 (`store.storage._audit_account`; `audit_user` 가 모두 지남) — 주체·종류마다 하루 20 행,
넘으면 되풀이 행의 수만; 바뀌는 것 없는 PATCH 는 쓰지 않음; 표시 이름 하루 20 번; 계정 수준 표를 사이트 합에 넣음; 모든 표 →
규칙 표 `store.storage.TABLE_RULES` (빠진 표가 있으면 시험 실패). 측정 (`tests/test_t56_n1.py`): 8 스레드가 PATCH 200 번 → 200 20번,
429 180번, 감사 행 +20 (2,100 B) (예전: 요청마다 한 행, 끝없이). **한 계정의 최악 (하루)**: 스스로 일으킬 수 있는 감사 종류 약
12 가지 × 21 행 × 약 120 B ≈ **30 KB/일**, 세션 행 ≤ 20 (약 5 KB, 쌓이지 않음), 횟수 행은 3일 보존 (시험: 로그인·본인 확인·표시 이름·
로그아웃·틀린 로그인 60 번씩 → 감사 +91 행, 10.7 KB). **익명 클라이언트 하나**: 감사 행은 주소마다 21, 종류마다 사이트 하루 2,001
(≈ 350 KB/일, 모든 익명 합); 횟수 행은 인증 요청마다 약 1.4 행 (약 110 B; 시험: 실패 로그인 100 + 코드 요청 30 → 182 행, 20 KB)
— 분당 30 요청 한도로 이론상 /64 마다 약 6.7 MB/일이지만 코드·재설정·가입은 요청마다, 로그인은 15분에 5 번 실패 뒤 요청마다
Turnstile 이 필요하다 (Turnstile 없이는 하루 약 480 번 ≈ 75 KB). 남은 위험: 횟수 행(`rate_counter`) 은 사용자마다 상한이 아니라
보존 기간(3일) + 요청 비율로 묶인다 (이제 사이트 합에 들어 507 보호를 받음).

**N3 (중간) 큰 JSON 본문.** light 경로 64 KiB, 파서 전 모양 검사, 사용자마다 처리 중 본문 2 MiB. `PUT docs/*` 는 heavy (하위
프로세스에서 풂) — 확인함 (`server.routeclass`). 측정 (`tests/test_t56_n3.py`, 실제 uvicorn, 공격자는 다른 프로세스): 5 계정 × 8
스레드가 한도 바로 아래의 가장 비싼 본문 (64 KiB, 원소 1,900, 중첩 30) → 다른 사용자의 `GET /projects` p50 5~7 ms, **p95 240~297 ms**
(여러 번 실행), 서버 프로세스 RSS +16~79 MiB. 남은 위험: p95 가 목표(300 ms) 에 가깝다 — 2 코어 상자에서 시험 프로세스와 서버가
같은 프로세스라 그렇고, 운영자 PC 에서 다시 잴 것 (아래 목록).

**N4 (중간) 올리고 지우기.** 하루 쓰기 예산 (저장 한도 × 3, 지운 자료 포함). 측정 (`tests/test_t56_n4.py`; 한도 2 MiB → 예산
6 MiB): 0.9 MB 업로드 → 프로젝트 지우기 되풀이가 6 번 뒤 413 `daily_write_quota` (5.16 MiB 씀, `retry_after` 약 23.4 시간), 다른
사용자는 영향 없음. 기본값이면 한 계정이 하루 900 MiB (새 계정 150 MiB) 까지 — 예전 초당 40 MB 의 끝없는 되풀이가 하루 몫으로
묶인다. 남은 위험: 예산 안에서는 여전히 빠르게 쓰고 지울 수 있다 (PostgreSQL 의 자리 재사용·VACUUM 이 따라가야 함).

**N5 (중간) 사이트 507 을 계정 여럿으로.** 새 계정 7일 50 MiB, 상위 10 사용자 알림·화면·CLI. 시험 `tests/test_t56_n5.py`.
남은 위험: 7일이 지난 계정 68 개면 여전히 기본 20 GiB 를 채운다 — `SIGNUP_MODE=invite` 와 위의 운영 기준으로.

**N6·N7 (낮음).** 새 계정 계산 예산 절반; `SPOOL_DIR` (여유 공간 확인, 시작할 때마다 죽은 서버의 폴더를 나이와 관계없이 지움 —
Windows 는 `OpenProcess` 로 확인, 그 경로는 Windows 에서 시험하지 못함); 공개 주소에서 `SITE_DB_VOLUME` 필수. 시험
`tests/test_t56_n6n7.py`.

**연기 시험.** 계정 모드 연기 시험은 기대값을 자료에서 계산한 파일에서 읽는다 (`tools/e2e_synthetic.py`); 320 × 80 합성 자료로
1 → 9단계를 화면 오류 없이 지남 (web/README.md).

### 운영자 확인 목록 (T-56; 공개 전과 공개 뒤 첫 주)

검토서의 열 가지 원문은 이 작업 환경에 없어, T-56 의 항목에서 운영자 PC 에서만 확인할 수 있는 것을 열 가지로 적는다.

1. `.env` 에 `SIGNUP_MODE=invite` (처음 몇 주), 초대 링크는 `python -m server.admin invite --count N --days D`.
2. `SITE_DB_VOLUME` 에 PostgreSQL 데이터 폴더를 적고 `python -m server --check-config` 가 OK 인지 (없으면 시작하지 않음).
3. `MAIL_AUTH_DAY=65` (또는 몫의 합 이상) 와 `MAIL_NOTICE_DAY=5` — 예전 `.env` 의 60 이면 시작이 거부된다. Resend 의 하루 보낸 수가
   95 를 넘지 않는지.
4. `SPOOL_DIR` (또는 키 저장소 옆 `a03-spool`) 가 DB 와 같은 디스크에 있고 여유가 넉넉한지; 서버를 강제로 끈 뒤 다시 켜면 남은
   `a03-spool-*` 폴더가 지워지는지 (Windows 의 프로세스 확인 경로).
5. `SITE_MAX_STORED_GB` 를 위의 기준 (예상 활성 사용자 × 300 MiB × 1.5) 으로, DB 볼륨 여유가 그보다 `SITE_MIN_FREE_GB` 이상 큰지.
6. 관리 화면 "사이트 사용량" 에서 저장 보호 경고와 상위 10 사용자를 매일 본다 (또는 `python -m server.admin usage`).
7. 보안 기록에 `repeated` 가 큰 되풀이 행이 있으면 (같은 계정·주소의 로그인 실패가 하루 20 번 넘음) 그 주소를 Cloudflare 에서 본다.
8. 실제 터널 뒤에서 처음 쓰는 브라우저로 "비밀번호 재설정" 메일의 링크를 열어 재설정 → 바로 로그인되는지, 그 뒤 예전 브라우저의
   "알려진 기기" 가 풀리는지 (다시 로그인하면 됨).
9. 운영자 PC 에서 큰 JSON 본문 되풀이 (`tests/test_t56_n3.py` 와 같은 조건) 동안 다른 사용자의 화면 응답이 느려지지 않는지 — 시험
   상자의 p95 가 목표에 가까웠다.
10. 작업 관리자에서 서버·하위 프로세스 메모리와 디스크(임시 폴더·DB) 를 첫 주 매일 본다; 내 계정 화면의 "오늘 쓴 양" 이 예산에
    닿는 사용자가 있는지 관리 화면에서 본다.

## 경로 분류 (T-54 N1)

모든 경로는 `server/routeclass.py` 의 표에 **light** 또는 **heavy** 로 적혀 있다 (표에 없는 경로는 heavy; 새 경로를 분류하지
않으면 `tests/test_t54_routes.py` 가 실패). light = 스냅숏·업로드 내용을 풀지 않고 자료 크기에 비례하는 일을 하지 않는 경로
(프로젝트 목록·만들기·이름·지우기, 스냅숏 목록, 문서 읽기·버전, 저장된 계획 읽기, 작업 상태·취소, 가설 수동 판정·기준,
인증·관리, 정적 화면, 그리고 업로드 받기 — 계정 모드에서는 읽기를 기다리지 않고 202). 그 밖은 heavy — 하위 프로세스에서
돈다 (분석 제출, 문서 저장, 업로드 상세, 단계 상태 `workspace`, 계획 상태 등 스냅숏을 풀 수 있는 모든 것). 계정 모드에서
light 요청 안에서 스냅숏을 풀려고 하면 서버가 `heavy_in_light_route` 로 거절한다 (분류 실수를 실행 중에도 막음). 화면은
요청 묶음을 차례로 보낸다 (한 탭에서 동시에 4개, 무거운 요청은 1개씩 — `web/src/api/limit.ts`).

**측정 (2 코어, 캐시 없음 = 하위 프로세스마다 캐시가 따로인 최악)** — 무거운 끝점마다 업로드 한도의 자료에서 걸린 시간.
시간 한도(20초)의 절반(10초) 안이어야 한다.

| 끝점 | 50,000 × 20 (T-54 전 한도) | 25,000 × 20 (새 한도, 열을 훑는 기록 299개) | 500 × 1,000 (새 한도, 기록 5,000개) |
|---|---|---|---|
| 분석 표본 확정 함수 (T-54 N1 수정 전 → 뒤) | 141.9초 → 0.35초 | — | — |
| `GET uploads/{id}` (구조) | 1.4초 | 0.7초 | 0.8초 |
| `POST changes` (요청 하나) | 4.3초 | ≤ 7.5초 | ≤ 2.5초 |
| `GET snapshots/{id}` | 2.3초 | 2.7초 | 1.9초 이하 |
| `GET rows` / `profile` / `categories` / `code-suggestion` | 1.4 / 1.8 / 1.5 / 1.4초 | 2.1 / 2.3 / 2.6 / 1.8초 | ≤ 1.7초 |
| `POST changes/impact` | 7.6초 (작업 200) | 5.9초 (작업 1, 기록 299) | 1.4초 |
| `GET snapshots/{id}/export.xlsx` | **13.2초 (한도의 절반 넘음)** | 7.5초 | 5.5초 |
| `POST confirm-sample` / `PUT docs/mapping` / `POST analyses` | 1.9 / 2.0 / 2.0초 | 2.0 / 2.1 / 1.9초 | ≤ 1.4초 |
| `POST plan` / `POST plan/run` / `GET workspace` | 1.7 / 1.5 / 1.8초 | 2.3 / 2.1 / 1.8초 | ≤ 0.9초 |

단계 자료 엑셀 내보내기는 셀 1,000,000 개면 약 12~13초 (엑셀 파일 쓰기가 셀 수에 비례; exporting 패키지는 이 티켓 범위
밖) — 그래서 **계정 모드의 업로드 예산을 셀 500,000 · 행 25,000 으로 줄였다** (로컬 모드는 그대로). 결과 기반 끝점(표·SPSS
배치·내보내기)은 자료 크기가 아니라 분석의 변수 수에 따라 늘어난다: 기술통계 변수 1,000개의 표 9.2초·docx 24.6초 (300개면
0.8초·2.9초) → 계정 모드에서 분석 하나의 변수를 300개로 묶었다. 상관 300 × 300 은 표 크기 한도(`table_too_large`)로
4~6초 안에 422. 남는 것: 내보내기 요청 하나에 실행을 여러 개 (최대 200) 넣으면 시간은 실행 수에 비례한다 — 한도를 넘으면
그 계산만 죽이고 503 (그 사용자만; 두 번이면 30초 쉼).

## IPv4·NAT (교실) 와 초대 링크 (T-54 N8)

주소별 한도는 남용을 막지만, 한 공인 IPv4 를 함께 쓰는 교실·사무실에서는 여러 사람이 한 "클라이언트"로 세어진다.

| 한도 (IPv4 는 주소 하나, IPv6 은 /64 가 한 클라이언트) | 값 | 교실 30명이 한 IPv4 뒤에 있을 때 |
|---|---|---|
| 새 대기 계정, 클라이언트마다 하루 / /24 마다 하루 | 3 / 10 | **4번째 가입부터 메일이 가지 않음** (같은 202) → 초대 링크를 쓴다 |
| 가입 메일, 클라이언트마다 하루 / /24 마다 하루 | 5 / 15 | 위와 같음 |
| 인증 메일, 클라이언트마다 하루 / /24 마다 하루 | 20 / 60 | 하루 코드·재설정 20통을 넘으면 메일이 가지 않음 (비밀번호 로그인은 됨) |
| 인증 메일, (받는 주소, /24) 마다 하루 | 5 | 한 사람당 5통 — 대개 충분 |
| 요청 수, 분당 / 인증 경로 분당 | 600 / 30 | 30명이 동시에 로그인하면 1분 안에 30번에 닿을 수 있다 (다음 분에 풀림) |
| 처리 중 요청, 클라이언트마다 | 16 (기다림 4) | 30명이 한꺼번에 무거운 화면을 열면 일부가 429 → 화면이 잠시 뒤 다시 |

대응: **초대 링크** — `python -m server.admin invite --count 30 --days 14` (또는 관리자 화면 "초대 링크"). 링크
`https://<공개 호스트>/#/signup?invite=…` 로 가입하면 클라이언트별 대기 계정·메일 한도 대신 **그 초대의 몫**(가입 수)을 쓴다
(Turnstile, 같은 주소로 10분에 한 통, 사이트 하루 메일 예산은 그대로). `SIGNUP_MODE=invite` 로 두면 초대 링크로만 가입을
받는다 — **익명 남용 경로(가입 홍수, 남의 주소로 가입 메일 보내기, 대기 계정 채우기)가 거의 모두 없어진다**. 기본은
`open` (운영자의 앞선 결정). 요청 수·처리 중 한도는 초대와 관계없다 (교실 규모가 크면 클라우드로 옮긴 뒤 아래처럼 올림).

## 메일 예산: 공격자가 아직 할 수 있는 것과 비용 (T-54 N5)

메일 서비스는 **Resend 무료 (하루 100통, 한 달 3,000통)**. 서버 예산은 가입 30 + 인증 60 = 하루 90 (달 2,700) 으로 그 안에
있으므로 메일 서비스가 거절해 엉뚱한 메일(관리자 코드 등)이 막히는 일은 없다. 그 대신:
- **가입 메일 30통**: 공격자가 Turnstile 을 풀고 클라이언트(/64·IPv4)마다 하루 5통 · /48 마다 15통 한도 안에서 **서로 다른
  주소 30개**로 가입을 요청하면 그날 새 가입 메일이 끝난다 (가입 화면이 정직하게 알림; 이미 받은 링크·초대 가입·로그인은
  그대로). 비용: Turnstile 30번 + /48 두세 곳. 대응: `SIGNUP_MODE=invite`, Cloudflare 규칙, 운영자가 그날 가입을 닫음.
- **인증 메일 60통 (관리자가 아닌 몫 50)**: 활성 계정 주소가 필요하다 (없는 주소·확인 전·중지 계정에는 보내지 않음).
  (받는 주소, /48) 마다 5통, 받는 주소마다 15통이므로 50통을 쓰려면 **활성 계정 주소 4개 이상과 /48 10곳 이상**, 요청마다
  Turnstile. 그날 다른 보통 사용자의 코드·재설정 메일은 나가지 않지만 **비밀번호 로그인은 되고, 그 주소로 로그인한 적이 있는
  브라우저(알려진 기기)는 받는 주소 한도와 관계없이 기기마다 5통**을 받는다 (사이트 예산이 남아 있는 한). 관리자의 메일은
  사이트 예산으로 거절하지 않는다 (10통 몫).
- **피해자 한 사람 잠그기 (N4)**: 비밀번호를 계속 틀려도 주인은 Turnstile 을 풀고 로그인한다 (거부 없음). 공격자가 요청한
  코드는 공격자 브라우저에 묶여 주인의 코드를 태우지 못한다. 받는 주소 한도(15)를 공격자가 다 써도 주인의 알려진 기기는
  자기 몫(5)으로 코드·재설정 메일을 받는다. **처음 쓰는 브라우저**에서는 그날 메일 로그인·재설정이 막힐 수 있다 (비밀번호
  로그인은 됨).

## 운영자 PC 에서 실제 터널 뒤에서 확인할 것 (T-54; 이 시험 환경에는 Cloudflare 가 없어 확인하지 못함)

1. 공개 주소에서 응답 머리글에 `cf-ray` 가 있고, 서버 로그의 클라이언트 주소가 내 공인 주소(또는 /64)다 (127.0.0.1 이 아님).
   `cf-connecting-ip` 를 직접 붙여 보낸 요청이 다른 주소로 세어지지 않는다 (Cloudflare 가 덮어씀).
2. Cloudflare 대시보드의 요청 한도 규칙 하나 (인증 POST 10초 10번) 가 켜져 있고, 로그인 화면에서 빠르게 11번 누르면 10초
   동안 Cloudflare 차단 화면이 나온다.
3. 휴대폰(LTE, IPv6)으로 가입·로그인 — 한도 표의 /64 로 세어진다 (Pseudo IPv4 꺼짐 확인).
4. 코드 로그인: 노트북에서 코드를 요청하고 휴대폰의 메일에서 본 코드를 **노트북에** 넣으면 된다 (휴대폰 브라우저에 넣으면
   안 됨 — 의도한 동작). 개발자 도구에서 `__Host-a03_code`·`__Host-a03_device` 쿠키가 HttpOnly·Secure·SameSite=Strict.
5. 확인·재설정 메일의 링크를 열면 가린 주소와 함께 **주소 전체를 입력하는 칸**이 있다.
6. 서비스 관리 프로그램으로 서버를 끈다 — 10초 안에 서버·워커·무거운 계산 프로세스가 모두 끝난다 (작업 관리자에서
   `python` 이 남지 않음). Windows 의 CTRL_BREAK·서비스 중지에서도 같아야 한다 (이 시험 환경은 Linux 라 확인하지 못함).
7. `/api/v1/health` 의 `status` 가 `ok` (무거운 계산 프로세스를 띄우지 못하면 `degraded`).
8. Resend 대시보드의 하루 보낸 수가 서버의 "오늘 보낸 메일" (관리자 화면) 과 맞는다.
9. 큰 자료(셀 500,000)로 1 → 3단계를 한 번 해 보고 "계산이 시간 한도를 넘었습니다" 가 나오지 않는다 (PC 의 코어·디스크가
   시험 환경과 다르므로).

## 지금의 규모와 클라우드로 옮긴 뒤 올릴 한도 (T-54)

지금은 **PC 한 대, 동시 사용자 5명 미만**을 전제로 보수적으로 둔다 (`HEAVY_GLOBAL` = 코어 − 1, 업로드 셀 500,000, 메일 하루 90).
클라우드 서버(코어·메모리가 더 많은 리눅스)로 옮긴 뒤 올릴 것:
- `HEAVY_GLOBAL` (코어 − 1, 코드 상한 3 — 더 올리려면 코드의 상한도 함께), `HEAVY_MEMORY_MB` (리눅스에서는 상한이 실제로 걸림).
- `QUOTA_UPLOAD_CELLS`·`QUOTA_UPLOAD_ROWS` — 올리기 전에 위 측정표처럼 단계 자료 엑셀 내보내기가 `HEAVY_TIMEOUT_S` 의 절반
  안인지 그 서버에서 잰다.
- `GLOBAL_INFLIGHT` (uvicorn `limit_concurrency` 400 보다 한참 아래로), `CLIENT_INFLIGHT`·`USER_INFLIGHT`·`AUTH_INFLIGHT`·
  `HASH_CONCURRENCY` (메모리: Argon2 하나 64 MiB).
- 메일: 요금제를 올리면 `MAIL_PROVIDER_DAY`·`MAIL_PROVIDER_MONTH` 를 먼저 바꾸고 `MAIL_SIGNUP_DAY`·`MAIL_AUTH_DAY` 를 그 안에서.
- 교실 등 큰 묶음: `SIGNUP_PENDING_PER_CLIENT_DAY`·`MAIL_*_PER_CLIENT_DAY` 를 올리기보다 초대 링크를 쓴다.
- Cloudflare 유료 요금제면 요청 한도 규칙을 더한다 (위 12번).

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

T-53 뒤에도 남는 위험 (분명히; **T-54 에서 값이 바뀐 것** — 인증 메일은 (주소, /48) 마다 5·주소마다 15·알려진 기기, 계정 물러서기는
Turnstile, 무거운 계산은 5분 안 두 번째에 쉼 — 은 위 "메일 예산"·한도 표가 앞선다):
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

T-54: 종료 감시(신호 뒤 8초에 강제 종료)는 uvicorn 의 신호 처리(Windows 는 SIGINT·SIGBREAK)에 기대며 Linux 에서만
시험했다. Windows 의 서비스 중지·CTRL_BREAK, 무거운 계산 하위 프로세스를 다시 띄우는 간격(2~60초)과 `/health` 의
`degraded`, 메모리 상한 없음(위)은 운영자 PC 에서 확인해야 한다.


이 티켓은 Linux 에서만 시험했다. T-53: 무거운 계산 하위 프로세스 묶음(`server.heavy`)의 spawn·`kill()`·파이프 기다림
(`run_in_executor` 의 `poll`), 메모리 상한 없음(위). Windows 에서: spawn 하위 프로세스의 시작 시간(작업마다 numpy·scipy 를 다시 불러옴, 수 초),
`proc.kill()` (TerminateProcess) 뒤 PostgreSQL 연결 정리, Windows 자격 증명 관리자의 `__server__` 항목, 서비스 관리
프로그램이 워커를 끝낼 때 하위 작업 프로세스도 함께 끝나는지(daemon 하위 프로세스; PID 트리 종료면 함께 끝남), argon2 시간.
