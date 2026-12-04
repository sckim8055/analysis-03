"""운영자용 로컬 관리 명령 (T-52): ``python -m server.admin <명령>``.

인터넷으로 열린 API 가 아니라 이 PC 에서만 쓰는 도구다. 저장소 루트의 ``.env`` 를 읽고 (서버와 같음) 데이터베이스와 키
저장소에 직접 접속한다. 비밀 값(DSN, 키, pepper, 토큰)은 출력하지 않는다. 모든 변경은 감사 기록에 남는다
(``admin.cli.*``; 사용자 id 만).

명령
- ``list-users``                   계정 목록 (id, 이메일, 역할, 권한 출처, 상태, 확인 여부·시각, 프로젝트 수)
- ``promote <email> [--create]``   관리자로 (권한 출처 cli — ADMIN_EMAILS 와 관계없이 유지). ``--create`` 를 주면 그 주소의
                                   계정이 없을 때 비밀번호 없는 활성 관리자 계정을 만든다 (공개 전 로컬에서; 터널을 연 뒤
                                   메일 코드로 로그인하고 내 계정에서 비밀번호를 만든다). 주소를 잘못 적으면 그 메일함의
                                   주인이 관리자가 되므로, 만들기 전에 주소를 그대로 다시 출력한다.
- ``demote <email>``               관리자 해제
- ``assign-orphans <email>``       소유자 없는 기존 프로젝트(launch·local 시절)를 이 활성 관리자에게 넘김
- ``disable <email>``              계정 사용 중지 (세션을 모두 끊음)
- ``signup open|close``            가입 받기·닫기 (사이트 설정)
- ``usage``                        T-56 (N5): 사이트 저장 상태 + 저장 바이트 상위 10 사용자 (사이트 보호가 켜졌을 때 볼 것)

종료 코드: 0 성공, 1 대상 없음·할 수 없음·확인하지 않음, 2 설정·연결 오류.

T-53
- 무엇을 하든 먼저 대상 데이터베이스 ``host/dbname`` (비밀번호·사용자 이름 없음), 접속 방식(ACCESS), 계정 수를 출력한다.
- ``ACCESS`` 가 ``accounts`` 가 아니면 거부한다 (``--force`` 로만; 다른 데이터베이스·설정에 잘못 쓰지 않게).
- 바꾸는 명령(promote, demote, assign-orphans, disable, signup)은 ``y`` 를 입력해 확인해야 한다 (``--yes`` 로 건너뜀).
  ``promote --create`` 는 만들 주소를 보여 주고 **그 주소를 다시 입력**해야 만든다 (``--yes`` 로 건너뜀) — 주소를 잘못 적으면
  그 메일함의 주인이 관리자가 된다.
"""

from __future__ import annotations

import argparse
import sys

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_CONFIG = 2


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--yes", action="store_true", help="확인 질문을 건너뜀 (스크립트용)")
    common.add_argument("--force", action="store_true", help="ACCESS 가 accounts 가 아니어도 실행")
    parser = argparse.ArgumentParser(prog="python -m server.admin",
                                     description="analysis-03 계정 모드 관리 (이 PC 에서만; .env 를 읽음)")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list-users", help="계정 목록", parents=[common])
    sub.add_parser("usage", help="사이트 저장 상태와 저장 바이트 상위 10 사용자 (T-56)", parents=[common])
    for name, text in (("promote", "관리자로"), ("demote", "관리자 해제"),
                       ("assign-orphans", "소유자 없는 프로젝트를 이 관리자에게"), ("disable", "계정 사용 중지")):
        p = sub.add_parser(name, help=text, parents=[common])
        p.add_argument("email")
        if name == "promote":
            p.add_argument("--create", action="store_true",
                           help="계정이 없으면 비밀번호 없는 활성 관리자 계정을 만듦 (공개 전 로컬에서; 주소를 다시 입력해 확인)")
    p = sub.add_parser("add-user", parents=[common],
                       help="비밀번호가 있는 활성 계정을 만들거나 (있으면) 비밀번호를 바꿈 — 메일 없이 운영할 때 (MAIL_BACKEND=none)")
    p.add_argument("email")
    p.add_argument("--admin", action="store_true", help="관리자로")
    p = sub.add_parser("signup", help="가입 받기(open)·닫기(close)", parents=[common])
    p.add_argument("state", choices=("open", "close"))
    p = sub.add_parser("invite", help="초대 링크 만들기 (T-54; 교실 등 한 주소 뒤의 여러 사람)", parents=[common])
    p.add_argument("--count", type=int, required=True, help="이 링크로 가입할 수 있는 수 (1~1000)")
    p.add_argument("--days", type=int, required=True, help="유효 기간 (일, 1~90)")
    p.add_argument("--note", default=None, help="메모 (100자까지; 관리 화면에 보임)")
    return parser


MUTATING = frozenset({"add-user", "promote", "demote", "assign-orphans", "disable", "signup", "invite"})


def describe_target(dsn: str | None) -> str:
    """DSN → ``host/dbname`` (비밀번호·사용자 이름·그 밖의 값은 넣지 않음; store.setup.describe_dsn)."""
    from store.setup import describe_dsn

    return describe_dsn(dsn)


def open_store():  # pragma: no cover - 실제 환경 (시험은 run(..., st=) 로 store 를 넘김)
    """(store, 접속 방식, 대상 host/dbname)."""
    import os

    import store
    from store.envfile import EnvFileError

    from server.settings import Settings, SettingsError, load_env, open_keystore

    try:
        load_env()
        settings = Settings.from_env()
        keystore = open_keystore(settings.keystore)
        st = store.Store.from_env(keystore=keystore, min_size=1, max_size=2)
    except (SettingsError, EnvFileError, store.StoreConnectionError, store.StoreConfigError) as exc:
        print(f"설정·연결 오류: {exc}", file=sys.stderr, flush=True)
        raise SystemExit(EXIT_CONFIG) from None
    return st, settings.access, describe_target(os.environ.get("ANALYSIS03_DSN")), settings.accounts


def _user(st, email: str):
    from server.settings import normalize_email

    norm = normalize_email(email)
    return None if norm is None else st.find_user(norm)


def _create_admin(st, email: str, out, err):
    from server.accounts import legal
    from server.settings import normalize_email

    norm = normalize_email(email)
    if norm is None:
        print("이메일 주소 형식이 올바르지 않습니다", file=err)
        return None
    user, _created = st.create_user(norm, display_name=None, terms_version=legal.load().version)
    user, _changed = st.activate_user(user.id)
    st.audit_user("admin.cli.create", {"target": str(user.id)})
    print(f"계정을 만들었습니다: {norm} (비밀번호 없음 — 공개 뒤 메일 코드로 로그인)", file=out)
    return user


def _read_password(stdin_, out) -> str:
    """비밀번호를 읽는다 — 터미널이면 화면에 보이지 않게 (getpass), 아니면 (시험·파이프) 한 줄."""
    if stdin_ is sys.stdin and sys.stdin.isatty():  # pragma: no cover - 실제 터미널
        import getpass

        return getpass.getpass("비밀번호 (화면에 보이지 않음): ")
    print("비밀번호:", file=out, flush=True)
    return stdin_.readline().rstrip("\r\n")


def _add_user(st, args, out, err, stdin_) -> int:
    """비밀번호가 있는 활성 계정을 만든다 (있으면 비밀번호를 바꾸고 그 계정의 세션을 모두 끊음). 비밀번호는 출력·기록하지 않음."""
    from server.accounts import legal, passwords
    from server.settings import normalize_email

    norm = normalize_email(args.email)
    if norm is None:
        print("이메일 주소 형식이 올바르지 않습니다", file=err)
        return EXIT_FAILED
    first = _read_password(stdin_, out)
    try:
        pw = passwords.check(first, norm)
    except passwords.PasswordRejected as exc:
        print(f"비밀번호를 쓸 수 없습니다: {exc.message}", file=err)
        return EXIT_FAILED
    if stdin_ is sys.stdin and sys.stdin.isatty():  # pragma: no cover - 실제 터미널: 한 번 더
        if _read_password(stdin_, out) != first:
            print("두 번 입력한 비밀번호가 다릅니다", file=err)
            return EXIT_FAILED
    user = st.find_user(norm)
    created = user is None
    if created:
        user, _ = st.create_user(norm, display_name=None, terms_version=legal.load().version)
    user, _ = st.activate_user(user.id)
    if args.admin:
        st.set_user_role(user.id, "admin", source="cli", action="admin.cli.promote")
    st.set_password_hash(user.id, passwords.hash_password(pw))
    st.revoke_user_sessions(user.id)
    st.audit_user("admin.cli.add_user", {"target": str(user.id), "created": created, "admin": bool(args.admin)})
    print(f"{'계정을 만들었습니다' if created else '비밀번호를 바꿨습니다'}: {norm}"
          f"{' (관리자)' if args.admin else ''} — 이 이메일과 비밀번호로 로그인합니다", file=out)
    return EXIT_OK


def _confirm(prompt: str, expected: str, stdin_, out) -> bool:
    print(prompt, file=out, flush=True)
    try:
        answer = stdin_.readline()
    except (OSError, ValueError):
        return False
    return answer.strip() == expected


def run(argv, *, st, out=None, err=None, stdin_=None, access: str = "accounts", target: str = "(알 수 없음)",
        accounts=None) -> int:
    """명령 하나를 실행한다. st = store.Store (계정 표가 있는 데이터베이스). access = 설정의 접속 방식 (T-53: accounts 가
    아니면 --force 없이 거부), target = 출력할 대상 ``host/dbname``, stdin_ = 확인 입력 (기본 stdin)."""
    from store.errors import InvalidArgument

    out = out or sys.stdout
    err = err or sys.stderr
    stdin_ = stdin_ or sys.stdin
    args = build_parser().parse_args(argv)
    cmd = args.command
    print(f"대상 데이터베이스: {target}, 접속 방식(ACCESS): {access}, 계정 {len(st.list_users())}개", file=out, flush=True)
    if access != "accounts" and not args.force:
        print("ACCESS 가 accounts 가 아닙니다 — 다른 설정의 데이터베이스일 수 있어 하지 않습니다 (정말이면 --force)",
              file=err)
        return EXIT_FAILED
    if cmd in MUTATING and not args.yes and not (cmd == "promote" and args.create and _user(st, args.email) is None):
        what = f"{cmd} {getattr(args, 'email', getattr(args, 'state', ''))}"
        if not _confirm(f"이 데이터베이스에서 '{what}' 을(를) 합니다. 계속하려면 y 를 입력하세요:", "y", stdin_, out):
            print("하지 않았습니다 (확인하지 않음)", file=err)
            return EXIT_FAILED
    if cmd == "add-user":
        return _add_user(st, args, out, err, stdin_)
    if cmd == "list-users":
        users = st.list_users()
        for u in users:
            projects = st.user_usage(u.id)["projects"]
            verified = "-" if u.verified_at is None else u.verified_at.isoformat(timespec="seconds")
            print(f"{u.id}  {u.email}  {u.role}  {u.status}  확인:{verified}  프로젝트:{projects}", file=out)
        print(f"계정 {len(users)}개, 소유자 없는 프로젝트 {st.count_orphan_projects()}개", file=out)
        st.audit_user("admin.cli.list_users", {"count": len(users)})
        return EXIT_OK
    if cmd == "usage":  # T-56 (N5)
        state = st.storage_state()
        print(f"사이트 저장: {state.get('stored_bytes')} 바이트 (한도 {state.get('limit_bytes')}), DB 볼륨 여유 "
              f"{state.get('free_bytes')} 바이트, 보호 중: {'예 (' + str(state.get('reason')) + ')' if state.get('low') else '아니요'}",
              file=out)
        emails = {str(u.id): u.email for u in st.list_users()}
        for i, row in enumerate(st.top_users_by_storage(10), 1):
            print(f"{i:2d}. {row['user_id']}  {emails.get(row['user_id'], '-')}  {row['stored_bytes']} 바이트  "
                  f"프로젝트 {row['projects']}", file=out)
        st.audit_user("admin.cli.usage", {})
        return EXIT_OK
    if cmd == "signup":
        st.set_site_setting("signup_open", args.state == "open")
        st.audit_user("admin.cli.signup", {"open": args.state == "open"})
        print(f"가입: {'받음' if args.state == 'open' else '닫음'}", file=out)
        return EXIT_OK
    if cmd == "invite":
        from server.accounts.service import new_invite

        if accounts is None:
            print("계정 모드 설정(.env)이 없어 초대 링크를 만들 수 없습니다", file=err)
            return EXIT_CONFIG
        if not 1 <= args.count <= 1000 or not 1 <= args.days <= 90:
            print("--count 는 1~1000, --days 는 1~90", file=err)
            return EXIT_FAILED
        iid, link = new_invite(st, accounts, args.count, args.days, None, args.note)
        st.audit_user("admin.cli.invite", {"invite_id": str(iid), "count": args.count, "days": args.days})
        print(f"초대 링크 (이번에만 보입니다; 가입 {args.count}번, {args.days}일): {link}", file=out)
        return EXIT_OK
    user = _user(st, args.email)
    if user is None and cmd == "promote" and args.create:
        from server.settings import normalize_email

        norm = normalize_email(args.email)
        if norm is not None and not args.yes and not _confirm(
                f"새 관리자 계정을 만듭니다: {norm}\n이 주소의 메일함을 가진 사람이 관리자가 됩니다. 확인하려면 주소를 그대로 "
                "다시 입력하세요:", norm, stdin_, out):
            print("주소가 같지 않아 만들지 않았습니다", file=err)
            return EXIT_FAILED
        user = _create_admin(st, args.email, out, err)
        if user is None:
            return EXIT_FAILED
    if user is None:
        print("그 이메일의 계정이 없습니다" + (" (만들려면 --create)" if cmd == "promote" else ""), file=err)
        return EXIT_FAILED
    if cmd == "promote":
        if user.status != "active":
            print("활성(이메일을 확인한) 계정만 관리자로 만들 수 있습니다", file=err)
            return EXIT_FAILED
        changed = st.set_user_role(user.id, "admin", source="cli", action="admin.cli.promote")
        print("관리자로 만들었습니다" if changed else "이미 관리자입니다", file=out)
        return EXIT_OK
    if cmd == "demote":
        changed = st.set_user_role(user.id, "user", source=None, action="admin.cli.demote")
        print("관리자 권한을 해제했습니다" if changed else "관리자가 아닙니다", file=out)
        return EXIT_OK
    if cmd == "assign-orphans":
        try:
            moved = st.assign_orphan_projects(user.id)
        except InvalidArgument:
            print("활성 관리자에게만 넘길 수 있습니다 (먼저 promote)", file=err)
            return EXIT_FAILED
        st.audit_user("admin.cli.assign_orphans", {"projects": moved, "target": str(user.id)})
        print(f"소유자 없는 프로젝트 {moved}개를 넘겼습니다", file=out)
        return EXIT_OK
    if cmd == "disable":
        changed = st.set_user_status(user.id, "disabled", expected="active")
        if changed:
            st.audit_user("admin.cli.disable", {"target": str(user.id)})
        print("사용을 중지했습니다 (세션을 모두 끊음)" if changed else "활성 계정이 아닙니다", file=out)
        return EXIT_OK if changed else EXIT_FAILED
    return EXIT_FAILED  # pragma: no cover


def main(argv=None) -> None:  # pragma: no cover - 프로세스 진입점
    st, access, target, accounts = open_store()
    try:
        code = run(sys.argv[1:] if argv is None else argv, st=st, access=access, target=target, accounts=accounts)
    finally:
        st.close()
    raise SystemExit(code)


if __name__ == "__main__":  # pragma: no cover
    main()
