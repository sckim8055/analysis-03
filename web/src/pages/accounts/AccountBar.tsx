// F10: 계정 모드의 위쪽 막대 — 이름(또는 이메일)과 사용자 메뉴 (내 계정, 관리자(관리자만), 로그아웃).
// 메뉴는 단추로 열고(Enter·Space·아래 화살표), 화살표로 옮기고, Esc 로 닫으며 단추로 초점을 돌려준다.
import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react';
import { Link } from 'react-router-dom';
import { accountsApi } from '../../api/accounts';
import type { Me } from '../../api/types-accounts';
import { ko } from '../../i18n/ko';
import { markSigningOut, signedOut } from './session';

export function AccountBar({ me }: { me: Me }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const menuId = useId();
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLUListElement>(null);
  const N = ko.accounts.nav;

  const items = (): HTMLElement[] => [
    ...(menu.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') ?? []),
  ];

  useEffect(() => {
    if (open) items()[0]?.focus();
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (!menu.current?.contains(e.target as Node) && !button.current?.contains(e.target as Node))
        setOpen(false);
    };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, [open]);

  function closeMenu() {
    setOpen(false);
    button.current?.focus();
  }

  function onMenuKey(e: KeyboardEvent<HTMLUListElement>) {
    const list = items();
    const i = list.indexOf(document.activeElement as HTMLElement);
    if (e.key === 'Escape') {
      e.preventDefault();
      closeMenu();
    } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const n = list.length;
      list[(i + (e.key === 'ArrowDown' ? 1 : n - 1) + n) % n]?.focus();
    } else if (e.key === 'Home' || e.key === 'End') {
      e.preventDefault();
      (e.key === 'Home' ? list[0] : list[list.length - 1])?.focus();
    } else if (e.key === 'Tab') {
      setOpen(false);
    }
  }

  async function logout() {
    setOpen(false);
    markSigningOut(qc, 'logged_out');
    try {
      await accountsApi.logout();
    } catch {
      // 이미 끝난 세션(401)이어도 화면은 로그아웃 상태로 간다
    }
    signedOut(qc, 'logged_out'); // 로그인 화면으로 (RequireLogin)
  }

  const name = me.display_name ?? me.email;
  return (
    <header className="account-bar">
      <Link to="/" className="account-bar-brand">
        {ko.accounts.brand}
      </Link>
      <Link to="/" className="account-bar-link">
        {N.projects}
      </Link>
      <div className="account-menu">
        <button
          ref={button}
          type="button"
          className="btn btn-ghost account-menu-button"
          aria-haspopup="menu"
          aria-expanded={open}
          aria-controls={menuId}
          onClick={() => setOpen((o) => !o)}
          onKeyDown={(e) => {
            if (e.key === 'ArrowDown') {
              e.preventDefault();
              setOpen(true);
            }
          }}
        >
          <span className="account-menu-name">{name}</span>
          {me.role === 'admin' ? <span className="badge badge-info">{N.adminBadge}</span> : null}
        </button>
        {open ? (
          <ul
            ref={menu}
            id={menuId}
            role="menu"
            aria-label={N.label}
            className="account-menu-list"
            onKeyDown={onMenuKey}
          >
            <li role="none" className="account-menu-email">
              {me.email}
            </li>
            <li role="none">
              <Link role="menuitem" tabIndex={-1} to="/account" onClick={() => setOpen(false)}>
                {N.account}
              </Link>
            </li>
            {me.role === 'admin' ? (
              <li role="none">
                <Link role="menuitem" tabIndex={-1} to="/admin" onClick={() => setOpen(false)}>
                  {N.admin}
                </Link>
              </li>
            ) : null}
            <li role="none">
              <button role="menuitem" tabIndex={-1} type="button" onClick={() => void logout()}>
                {N.logout}
              </button>
            </li>
          </ul>
        ) : null}
      </div>
    </header>
  );
}
