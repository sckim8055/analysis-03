// F10 계정 모드 연기 시험 (`ANALYSIS03_E2E_MODE=accounts npm run e2e:local`; CI 에서 돌리지 않음).
// 실제 계정 모드 서버(MAIL_BACKEND=log)와 워커에 붙어 화면으로: 가입 → 확인(서버 로그의 링크; 앱의 시작 흐름으로 주소에서
// 지움; T-52: 가입은 비밀번호 없이, 확인 뒤 "비밀번호를 만들까요?" 에서 만듦; T-53: 가입은 이메일만, 확인 화면은 가린 주소를
// 보여 주고 약관에 동의해 [가입 확인] 을 눌러야 보냄) → 비밀번호 로그인 → 로그아웃 → 이메일 코드 로그인 → 프로젝트 만들기 → 1 → 9단계 → 두 번째 사용자는 첫 사용자의
// 프로젝트를 보지 못함(목록·주소 모두) → 계정 삭제. 이메일은 *@example.org, 자료는 합성 자료만.
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { App } from '../src/App';
import { accountsApi } from '../src/api/accounts';
import { boot } from '../src/api/boot';
import { ApiError, api } from '../src/api/client';
import { ko } from '../src/i18n/ko';
import { useJar } from './cookies';
import { MID, openNewProject, projectIds, runSteps1to9 } from './flowSteps';
import { markMail, nextMail } from './mail';

const RUN = process.env.ANALYSIS03_E2E_MODE === 'accounts';
const STAMP = `${Date.now()}`;
const USER_A = `e2e-a-${STAMP}@example.org`;
const USER_B = `e2e-b-${STAMP}@example.org`;
const PASSWORD = 'synthetic e2e passphrase 2026';
const NAME = `e2e 계정 모드 합성 ${new Date().toISOString()}`;
const L = ko.accounts.login;
const NEW_PROJECTS = '2'; // T-52: 확인한 지 24시간이 안 된 새 계정의 프로젝트 한도

afterEach(cleanup);

function input(label: string) {
  return screen.getByLabelText(label, { selector: 'input' });
}

async function signUpAndVerify(email: string): Promise<void> {
  markMail();
  render(<App initialPath="/signup" />);
  await screen.findByRole('heading', { name: ko.accounts.signup.title }, MID);
  fireEvent.change(input(ko.accounts.fields.email), { target: { value: email } });
  fireEvent.click(screen.getByRole('button', { name: ko.accounts.signup.submit }));
  await screen.findByRole('heading', { name: ko.accounts.signup.checkTitle }, MID);
  const token = await nextMail('verify');
  cleanup();
  // 메일의 링크를 연 것처럼: 주소 조각에 두고 앱의 시작 흐름으로 (곧바로 /verify 로 바뀌고 토큰은 주소에서 사라짐)
  window.history.replaceState(null, '', `/#/verify?token=${token}`);
  await boot();
  expect(window.location.hash).toBe('');
  expect(window.location.pathname).toBe('/verify');
  expect(window.location.href).not.toContain(token);
  render(<App initialPath="/verify" />);
  // T-53: 열기만 해서는 보내지 않는다 — 가린 주소를 보고, 약관에 동의하고 [가입 확인]
  const masked = `${email.slice(0, 2)}***@example.org`;
  await screen.findByText(masked, undefined, MID);
  fireEvent.click(screen.getByLabelText(ko.accounts.signup.agree));
  // T-54 (N9): 로그인하지 않았으면 링크를 받은 주소 전체를 입력
  fireEvent.change(input(ko.accounts.verify.emailLabel), { target: { value: email } });
  fireEvent.click(screen.getByRole('button', { name: ko.accounts.verify.confirm }));
  // T-52: 처음 확인한 뒤 한 번 — 메일 코드 없이 첫 비밀번호 만들기
  await screen.findByRole('heading', { name: ko.accounts.firstPassword.title }, MID);
  fireEvent.change(input(ko.accounts.fields.newPassword), { target: { value: PASSWORD } });
  fireEvent.change(input(ko.accounts.fields.confirmPassword), { target: { value: PASSWORD } });
  fireEvent.click(screen.getByRole('button', { name: ko.accounts.firstPassword.submit }));
  await screen.findByText(ko.accounts.projectsUsage('0', NEW_PROJECTS), undefined, MID);
}

async function logoutViaMenu(): Promise<void> {
  fireEvent.click(await screen.findByRole('button', { name: /e2e-[ab]-/ }));
  fireEvent.click(
    within(await screen.findByRole('menu')).getByRole('menuitem', { name: ko.accounts.nav.logout }),
  );
  await screen.findByText(L.loggedOut, undefined, MID);
}

describe.runIf(RUN)('계정 모드 연기 시험', () => {
  it('가입 → 확인 → 비밀번호 로그인 → 로그아웃 → 코드 로그인 → 1 → 9단계 → 다른 사용자 격리 → 계정 삭제', async () => {
    useJar('A');
    await signUpAndVerify(USER_A);
    await logoutViaMenu();

    // 비밀번호 로그인
    fireEvent.change(input(ko.accounts.fields.email), { target: { value: USER_A } });
    fireEvent.change(input(ko.accounts.fields.password), { target: { value: PASSWORD } });
    fireEvent.click(screen.getByRole('button', { name: L.submit }));
    await screen.findByText(ko.accounts.projectsUsage('0', NEW_PROJECTS), undefined, MID);
    await logoutViaMenu();

    // 이메일 코드 로그인
    fireEvent.click(screen.getByRole('tab', { name: L.tabCode }));
    fireEvent.change(input(ko.accounts.fields.email), { target: { value: USER_A } });
    markMail();
    fireEvent.click(screen.getByRole('button', { name: L.sendCode }));
    await screen.findByText(L.codeSent, undefined, MID);
    fireEvent.change(input(ko.accounts.fields.code), { target: { value: await nextMail('code') } });
    await screen.findByText(ko.accounts.projectsUsage('0', NEW_PROJECTS), undefined, MID);

    // 프로젝트 → 1 → 9단계 (지금과 같은 흐름)
    await openNewProject(NAME);
    const pid = projectIds[projectIds.length - 1]!;
    await runSteps1to9();
    cleanup();

    // 두 번째 사용자: 첫 사용자의 프로젝트가 목록에도, 주소로도 보이지 않는다
    useJar('B');
    await signUpAndVerify(USER_B);
    expect(screen.queryByText(NAME)).toBeNull();
    expect((await api.listProjects()).projects).toEqual([]);
    const other = await api.getProject(pid).catch((e: unknown) => e);
    expect(other).toBeInstanceOf(ApiError);
    expect((other as ApiError).status).toBe(404);
    expect((other as ApiError).code).toBe('not_found');
    await accountsApi.deleteMe({ password: PASSWORD }); // 정리
    cleanup();

    // 첫 사용자: 계정 삭제 (이메일 입력 + 비밀번호) → 로그인 화면
    useJar('A');
    render(<App initialPath="/account" />);
    const del = await screen.findByRole('region', { name: ko.accounts.account.deleteTitle }, MID);
    fireEvent.change(within(del).getByLabelText(ko.accounts.account.deleteTypeLabel), {
      target: { value: USER_A },
    });
    fireEvent.change(within(del).getByLabelText(ko.accounts.fields.currentPassword), {
      target: { value: PASSWORD },
    });
    fireEvent.click(within(del).getByRole('button', { name: ko.accounts.account.deleteButton }));
    await screen.findByText(L.deleted, undefined, MID);
    const gone = await accountsApi.me().catch((e: unknown) => e);
    expect((gone as ApiError).code).toBe('login_required');
  });
});
