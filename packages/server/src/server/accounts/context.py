"""요청마다의 로그인 정보 (T-50). 계정 모드의 SecurityMiddleware 가 세션을 찾아 ``set_principal`` 로 넣고, 같은 요청의
의존성·처리기(스레드 풀 포함 — starlette 가 contextvars 를 복사함)가 ``principal()`` 로 읽는다."""

from __future__ import annotations

import contextvars
from dataclasses import dataclass, field

from store.models import Session, User


@dataclass(frozen=True)
class Principal:
    session: Session
    user: User = field(repr=False)
    client_ip: str | None = field(default=None, repr=False)


_current: contextvars.ContextVar[Principal | None] = contextvars.ContextVar("analysis03_principal", default=None)
_client_ip: contextvars.ContextVar[str | None] = contextvars.ContextVar("analysis03_client_ip", default=None)


def set_principal(p: Principal | None) -> contextvars.Token:
    return _current.set(p)


def reset_principal(token: contextvars.Token) -> None:
    _current.reset(token)


def principal() -> Principal | None:
    return _current.get()


def set_client_ip(ip: str | None) -> contextvars.Token:
    return _client_ip.set(ip)


def reset_client_ip(token: contextvars.Token) -> None:
    _client_ip.reset(token)


def client_ip() -> str | None:
    return _client_ip.get()
