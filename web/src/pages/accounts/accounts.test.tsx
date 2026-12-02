// F10: 계정 모드 화면 (로그인·가입·메일 링크·위 막대·내 계정·관리자·401·한도) — 기록한 f10_* 응답으로.
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { setAccountLinkForTests } from '../../api/boot';
import type { Me } from '../../api/types-accounts';
import { errorMessage, ko, retryMinutes } from '../../i18n/ko';
import { fx10 } from '../../test/fixtures-f10';
import { meOf, useAccounts } from '../../test/handlers-accounts';
import { renderAccounts } from '../../test/render-accounts';

const L = ko.accounts.login;
const ADMIN = meOf(fx10.meAdmin);
const USER = meOf(fx10.meUser);
const CODE_ONLY = meOf(fx10.meCodeOnly);
const LINK = 'AbCdEfGhIjKlMnOpQrStUvWxYz0123456789-_AbCd';

function type(label: string | RegExp, value: string) {
  fireEvent.change(screen.getByLabelText(label, { selector: 'input' }), { target: { value } });
}

describe('로그인', () => {
  it('로그인하지 않고 /account 를 열면 로그인 화면 → 비밀번호 로그인 → 가려던 /account 로', async () => {
    const mock = useAccounts();
    renderAccounts('/account');
    await screen.findByRole('heading', { name: L.title });
    type(ko.accounts.fields.email, 'admin@example.org');
    type(ko.accounts.fields.password, 'synthetic passphrase for tests 1');
    fireEvent.click(screen.getByRole('button', { name: L.submit }));
    await screen.findByRole('heading', { name: ko.accounts.account.title });
    expect(mock.last('POST', '/auth/login')).toMatchObject({
      body: { email: 'admin@example.org', password: 'synthetic passphrase for tests 1' },
      credentials: 'same-origin',
    });
  });

  it('틀린 비밀번호 → 문구, 물러서기 429 → "n분 뒤 다시 시도" (서버 retry_after)', async () => {
    useAccounts({ login: [fx10.loginInvalid, fx10.loginThrottled] });
    renderAccounts('/login');
    await screen.findByRole('heading', { name: L.title });
    type(ko.accounts.fields.email, 'throttle@example.org');
    type(ko.accounts.fields.password, 'wrong password 123');
    fireEvent.click(screen.getByRole('button', { name: L.submit }));
    expect((await screen.findByRole('alert')).textContent).toContain(ko.accounts.errors.invalid_credentials);
    type(ko.accounts.fields.password, 'wrong password 123');
    fireEvent.click(screen.getByRole('button', { name: L.submit }));
    await waitFor(() =>
      expect(screen.getByRole('alert').textContent).toContain(
        `${ko.accounts.errors.too_many_attempts} ${ko.accounts.retryIn('1')}`,
      ),
    );
    // T-53: 서버가 알려 준 다른 방법 — 이메일 코드로 로그인 (탭 바꿈) / 비밀번호 재설정
    expect(screen.getByText(L.alternatives.title)).toBeTruthy();
    expect(screen.getByRole('link', { name: L.alternatives.password_reset }).getAttribute('href')).toContain(
      '/forgot',
    );
    fireEvent.click(screen.getByRole('button', { name: L.alternatives.code_login }));
    expect(screen.getByRole('tab', { name: L.tabCode }).getAttribute('aria-selected')).toBe('true');
  });

  it('중지된 계정도 틀린 비밀번호와 같은 문구 (T-52: 비밀번호가 맞았는지 알리지 않음)', async () => {
    useAccounts({ login: fx10.loginDisabled });
    renderAccounts('/login');
    await screen.findByRole('heading', { name: L.title });
    type(ko.accounts.fields.email, 'user-two@example.org');
    type(ko.accounts.fields.password, 'synthetic passphrase for tests 1');
    fireEvent.click(screen.getByRole('button', { name: L.submit }));
    expect(fx10.loginDisabled.status).toBe(401);
    expect((await screen.findByRole('alert')).textContent).toContain(ko.accounts.errors.invalid_credentials);
  });

  it('탭은 화살표 키로 옮기고, 코드 탭: 코드 보내기 → 붙여 넣은 6자리로 바로 로그인', async () => {
    const mock = useAccounts();
    renderAccounts('/login');
    const pw = await screen.findByRole('tab', { name: L.tabPassword });
    expect(pw.getAttribute('aria-selected')).toBe('true');
    fireEvent.keyDown(pw, { key: 'ArrowRight' });
    const codeTab = screen.getByRole('tab', { name: L.tabCode });
    expect(codeTab.getAttribute('aria-selected')).toBe('true');
    expect(document.activeElement).toBe(codeTab);
    type(ko.accounts.fields.email, 'admin@example.org');
    fireEvent.click(screen.getByRole('button', { name: L.sendCode }));
    await screen.findByText(L.codeSent);
    expect(screen.getByRole('button', { name: L.resendIn('60') })).toHaveProperty('disabled', true);
    const input = screen.getByLabelText(ko.accounts.fields.code);
    fireEvent.paste(input, { clipboardData: { getData: () => ' 123-456 ' } });
    await screen.findByText(/프로젝트 \d+ \/ 한도 \d+/);
    expect(mock.last('POST', '/auth/code/request')!.body).toEqual({ email: 'admin@example.org' });
    expect(mock.last('POST', '/auth/code/login')!.body).toEqual({
      email: 'admin@example.org',
      code: '123456',
    });
    expect(mock.count('POST', '/auth/code/login')).toBe(1);
  });

  it('틀린 코드 → 문구, 인증 요청이 너무 많으면 "n분 뒤" (서버 retry_after), 코드 요청 한도는 같은 202', async () => {
    useAccounts({ codeLogin: fx10.codeInvalid });
    renderAccounts('/login');
    fireEvent.click(await screen.findByRole('tab', { name: L.tabCode }));
    type(ko.accounts.fields.email, 'admin@example.org');
    fireEvent.click(screen.getByRole('button', { name: L.sendCode }));
    const input = await screen.findByLabelText(ko.accounts.fields.code);
    fireEvent.change(input, { target: { value: '000000' } });
    expect((await screen.findByRole('alert')).textContent).toContain(ko.accounts.errors.invalid_code);
    const detail = fx10.codeTooMany.body.error.detail as { retry_after: number };
    expect(errorMessage('too_many_requests', detail)).toBe(
      `${ko.accounts.errors.too_many_requests} ${ko.accounts.retryIn(retryMinutes(detail.retry_after)!)}`,
    );
    // T-52: (주소, 클라이언트)별 코드 요청 한도를 넘어도 같은 202 — 앞서 보낸 코드는 그대로 쓸 수 있음
    expect(fx10.codeRequestOverLimit).toEqual(fx10.codeRequested);
    // T-52: 서버가 바쁨 (인증 경로 동시 처리 한도) → 재시도 초
    const busy = fx10.authBusy.body.error as { code: string; detail: { retry_after: number } };
    expect(busy.code).toBe('busy');
    expect(errorMessage('busy', busy.detail)).toBe(ko.accounts.limits.busy(String(busy.detail.retry_after)));
  });
});

describe('가입', () => {
  it('이메일만 받음 (비밀번호·표시 이름·동의 칸 없음; T-53), 약관 안내(글자 그대로), 보낸 뒤 언제나 같은 화면', async () => {
    const mock = useAccounts();
    renderAccounts('/signup');
    await screen.findByRole('heading', { name: ko.accounts.signup.title });
    expect(screen.getByText(ko.accounts.signup.noPasswordHint)).toBeTruthy();
    expect(screen.getByText(ko.accounts.signup.termsNotice)).toBeTruthy();
    expect(document.querySelector('input[type="password"]')).toBeNull();
    expect(document.querySelector('input[type="checkbox"]')).toBeNull();
    expect(screen.queryByLabelText(ko.accounts.signup.displayNameOptional)).toBeNull();
    const submit = screen.getByRole('button', { name: ko.accounts.signup.submit });
    expect(submit).toHaveProperty('disabled', true);
    type(ko.accounts.fields.email, 'new-user@example.org');
    fireEvent.click(screen.getByRole('button', { name: ko.accounts.signup.viewTerms }));
    const dialog = await screen.findByRole('dialog', { name: ko.accounts.signup.termsTitle });
    const legal = fx10.legal.body as { terms: string; privacy: string };
    await waitFor(() => expect(dialog.querySelectorAll('pre')[0]!.textContent).toBe(legal.terms));
    expect(dialog.querySelectorAll('pre')[1]!.textContent).toBe(legal.privacy);
    fireEvent.keyDown(dialog, { key: 'Escape' });
    fireEvent.click(submit);
    await screen.findByRole('heading', { name: ko.accounts.signup.checkTitle });
    expect(mock.last('POST', '/auth/signup')!.body).toEqual({ email: 'new-user@example.org' });
    fireEvent.click(screen.getByRole('button', { name: ko.accounts.signup.resend }));
    await screen.findByText(ko.accounts.signup.resent);
    expect(mock.last('POST', '/auth/resend-verification')!.body).toEqual({ email: 'new-user@example.org' });
  });

  it('T-54: 오늘 가입 메일 예산을 다 썼으면 정직하게 알리고 보내지 않음', async () => {
    const mock = useAccounts({ config: fx10.configMailOut });
    renderAccounts('/signup');
    await screen.findByText(ko.accounts.signup.mailUnavailable);
    type(ko.accounts.fields.email, 'new-user@example.org');
    expect(screen.getByRole('button', { name: ko.accounts.signup.submit })).toHaveProperty('disabled', true);
    expect(mock.count('POST', '/auth/signup')).toBe(0);
  });

  it('T-54: 초대 전용 서버 — 초대 링크가 없으면 안내, 있으면 초대 토큰을 함께 보냄', async () => {
    const mock = useAccounts({ config: fx10.configInvite });
    const first = renderAccounts('/signup');
    await screen.findByRole('heading', { name: ko.accounts.signup.inviteOnlyTitle });
    first.unmount();
    setAccountLinkForTests({ kind: 'signup', token: 'synthetic-invite-token-1' });
    renderAccounts('/signup');
    await screen.findByText(ko.accounts.signup.inviteActive);
    type(ko.accounts.fields.email, 'student@example.org');
    fireEvent.click(screen.getByRole('button', { name: ko.accounts.signup.submit }));
    await screen.findByRole('heading', { name: ko.accounts.signup.checkTitle });
    expect(mock.last('POST', '/auth/signup')!.body).toEqual({
      email: 'student@example.org',
      invite: 'synthetic-invite-token-1',
    });
    expect(errorMessage(fx10.signupInviteRequired.body.error.code, {})).toBe(
      ko.accounts.errors.invite_required,
    );
  });

  it('가입이 닫혀 있으면 닫힘 화면', async () => {
    useAccounts({ config: fx10.configClosed });
    renderAccounts('/signup');
    await screen.findByRole('heading', { name: ko.accounts.signup.closedTitle });
  });

  it('비밀번호 규칙 오류, 가입 정원·비밀번호·약관 필드 거절', async () => {
    expect(fx10.signupTermsRejected.status).toBe(422); // T-53: 약관 동의는 확인 화면에서만
    expect(errorMessage('password_too_short', fx10.passwordFirstTooShort.body.error.detail)).toBe(
      ko.accounts.errors.password_too_short,
    );
    expect(fx10.passwordFirstTooCommon.body.error.code).toBe('password_too_common');
    expect(fx10.signupPasswordRejected.status).toBe(422); // T-52: 가입은 비밀번호를 받지 않음
    expect(errorMessage(fx10.signupFull.body.error.code, fx10.signupFull.body.error.detail)).toBe(
      ko.accounts.errors.signup_full,
    );
  });
});

describe('메일 링크', () => {
  it('확인 링크: 자동으로 보내지 않음 — 가린 주소 + 비밀번호(필수, T-55) + 동의 + [가입 확인] (StrictMode)', async () => {
    const mock = useAccounts();
    setAccountLinkForTests({ kind: 'verify', token: LINK });
    renderAccounts('/verify');
    const peek = fx10.verifyPeek.body as { email_masked: string; terms_version: string };
    await screen.findByText(peek.email_masked);
    expect(screen.getByText(ko.accounts.verify.confirmFor, { exact: false })).toBeTruthy();
    expect(mock.count('POST', '/auth/verify/peek')).toBeGreaterThanOrEqual(1);
    expect(mock.count('POST', '/auth/verify')).toBe(0); // 열기만 해서는 보내지 않음 (T-53)
    const confirm = screen.getByRole('button', { name: ko.accounts.verify.confirm });
    expect(confirm).toHaveProperty('disabled', true); // 동의해야
    type(ko.accounts.signup.displayNameOptional, '  합성 사용자 ');
    fireEvent.click(screen.getByLabelText(ko.accounts.signup.agree));
    expect(confirm).toHaveProperty('disabled', true); // T-54 (N9): 주소 전체도 입력해야
    type(ko.accounts.verify.emailLabel, ' syn-user@example.org ');
    expect(confirm).toHaveProperty('disabled', true); // T-55 (F3a): 비밀번호도 정해야
    type(ko.accounts.fields.newPassword, 'synthetic passphrase for tests 1');
    type(ko.accounts.fields.confirmPassword, 'synthetic passphrase for tests 2');
    expect(confirm).toHaveProperty('disabled', true); // 두 칸이 같아야
    expect(screen.getByText(ko.accounts.passwordMismatch)).toBeTruthy();
    type(ko.accounts.fields.confirmPassword, 'synthetic passphrase for tests 1');
    expect(confirm).toHaveProperty('disabled', false);
    confirm.focus(); // 키보드로도
    fireEvent.click(confirm);
    await screen.findByText(/프로젝트 \d+ \/ 한도 \d+/);
    expect(mock.count('POST', '/auth/verify')).toBe(1);
    expect(mock.last('POST', '/auth/verify')!.body).toEqual({
      token: LINK,
      accept_terms: true,
      terms_version: peek.terms_version,
      display_name: '합성 사용자',
      email: 'syn-user@example.org',
      password: 'synthetic passphrase for tests 1',
    });
    expect(mock.count('POST', '/auth/password/change')).toBe(0); // 예전의 "첫 비밀번호 만들기" 단계 없음
  });

  async function confirmVerify() {
    await screen.findByRole('button', { name: ko.accounts.verify.confirm });
    fireEvent.click(screen.getByLabelText(ko.accounts.signup.agree));
    type(ko.accounts.verify.emailLabel, 'syn-user@example.org');
    type(ko.accounts.fields.newPassword, 'synthetic passphrase for tests 1');
    type(ko.accounts.fields.confirmPassword, 'synthetic passphrase for tests 1');
    fireEvent.click(screen.getByRole('button', { name: ko.accounts.verify.confirm }));
  }

  it('확인 화면의 비밀번호 규칙 오류는 그 화면에 남는다 (서버 422 — 링크는 쓰지 않음)', async () => {
    useAccounts({ verify: fx10.passwordFirstTooShort });
    setAccountLinkForTests({ kind: 'verify', token: LINK });
    renderAccounts('/verify');
    await confirmVerify();
    await screen.findByText(ko.accounts.errors.password_too_short!);
    expect(screen.getByRole('button', { name: ko.accounts.verify.confirm })).toBeTruthy();
  });

  it('다른 계정으로 로그인된 채 남의 확인 링크: 경고 + 확인 막힘, 로그아웃하면 계속 (T-53)', async () => {
    const mock = useAccounts({
      me: meOf(fx10.meAdmin),
      verifyPeek: fx10.verifyPeekOther,
      verify: fx10.verifySignedInAsOther,
    });
    setAccountLinkForTests({ kind: 'verify', token: LINK });
    renderAccounts('/verify');
    const other = fx10.verifyPeekOther.body as { email_masked: string };
    await screen.findByText(other.email_masked);
    expect(screen.getByText(ko.accounts.link.signedInAsOther)).toBeTruthy();
    fireEvent.click(screen.getByLabelText(ko.accounts.signup.agree));
    expect(screen.getByRole('button', { name: ko.accounts.verify.confirm })).toHaveProperty('disabled', true);
    expect(mock.count('POST', '/auth/verify')).toBe(0);
    fireEvent.click(screen.getByRole('button', { name: ko.accounts.link.logoutFirst }));
    await waitFor(() => expect(mock.count('POST', '/auth/logout')).toBe(1));
    expect(errorMessage('signed_in_as_other', {})).toBe(ko.accounts.errors.signed_in_as_other);
  });

  it('T-54: 주소 전체가 다르면 서버 문구', async () => {
    useAccounts({ verify: fx10.verifyEmailMismatch });
    setAccountLinkForTests({ kind: 'verify', token: LINK });
    renderAccounts('/verify');
    await confirmVerify();
    expect((await screen.findByRole('alert')).textContent).toContain(ko.accounts.errors.email_mismatch);
    expect(errorMessage(fx10.verifyEmailRequired.body.error.code, {})).toBe(
      ko.accounts.errors.email_required,
    );
  });

  it('약관이 바뀌었으면 다시 동의', async () => {
    useAccounts({ verify: fx10.verifyTermsOutdated });
    setAccountLinkForTests({ kind: 'verify', token: LINK });
    renderAccounts('/verify');
    await confirmVerify();
    expect((await screen.findByRole('alert')).textContent).toContain(ko.accounts.errors.terms_outdated);
    expect((screen.getByLabelText(ko.accounts.signup.agree) as HTMLInputElement).checked).toBe(false);
  });

  it('이미 쓴·만료된 링크 (미리 보기에서), 링크 없음', async () => {
    const mock = useAccounts({ verifyPeek: fx10.verifyPeekInvalid });
    setAccountLinkForTests({ kind: 'verify', token: LINK });
    const first = renderAccounts('/verify');
    await screen.findByText(ko.accounts.verify.invalid);
    expect(mock.count('POST', '/auth/verify')).toBe(0);
    first.unmount();
    renderAccounts('/verify');
    await screen.findByText(ko.accounts.verify.noToken);
  });

  it('재설정: 두 비밀번호가 같아야 하고, 정하면 로그인 / 쓴 링크면 다시 요청 안내', async () => {
    const mock = useAccounts();
    setAccountLinkForTests({ kind: 'reset', token: LINK });
    renderAccounts('/reset');
    await screen.findByRole('heading', { name: ko.accounts.reset.title });
    await screen.findByText((fx10.resetPeek.body as { email_masked: string }).email_masked); // T-53: 가린 주소
    type(ko.accounts.reset.emailLabel, 'syn-user@example.org');
    type(ko.accounts.fields.newPassword, 'another synthetic passphrase 22');
    type(ko.accounts.fields.confirmPassword, 'different');
    expect(screen.getByText(ko.accounts.passwordMismatch)).toBeTruthy();
    type(ko.accounts.fields.confirmPassword, 'another synthetic passphrase 22');
    fireEvent.click(screen.getByRole('button', { name: ko.accounts.reset.submit }));
    await screen.findByText(/프로젝트 \d+ \/ 한도 \d+/);
    expect(mock.last('POST', '/auth/password/reset')!.body).toEqual({
      token: LINK,
      new_password: 'another synthetic passphrase 22',
      email: 'syn-user@example.org',
    });
  });

  it('재설정 링크가 이미 쓰였으면 안내, 재설정 요청은 언제나 같은 화면', async () => {
    useAccounts({ reset: fx10.resetInvalid });
    setAccountLinkForTests({ kind: 'reset', token: LINK });
    const r = renderAccounts('/reset');
    await screen.findByRole('heading', { name: ko.accounts.reset.title });
    await screen.findByLabelText(ko.accounts.fields.newPassword);
    type(ko.accounts.reset.emailLabel, 'syn-user@example.org');
    type(ko.accounts.fields.newPassword, 'another synthetic passphrase 22');
    type(ko.accounts.fields.confirmPassword, 'another synthetic passphrase 22');
    fireEvent.click(screen.getByRole('button', { name: ko.accounts.reset.submit }));
    await screen.findByText(ko.accounts.reset.invalid);
    r.unmount();
    renderAccounts('/forgot');
    type(
      await screen.findByLabelText(ko.accounts.fields.email).then(() => ko.accounts.fields.email),
      'nobody@example.org',
    );
    fireEvent.click(screen.getByRole('button', { name: ko.accounts.forgot.submit }));
    await screen.findByRole('heading', { name: ko.accounts.forgot.sentTitle });
  });

  it('인증 메일 몫이 바닥나면 (서버 auth_mail_available) 재설정·코드 화면이 정직하게 알린다 (T-55)', async () => {
    // T-55 서버의 공개 설정 필드 auth_mail_available 만 바꾼 설정 (그 밖은 기록한 설정 그대로)
    const base = fx10.config.body as Record<string, unknown>;
    useAccounts({
      config: { ...fx10.config, body: { ...base, auth_mail_available: { known: true, anonymous: false } } },
    });
    const r = renderAccounts('/forgot');
    expect((await screen.findByRole('status')).textContent).toBe(ko.accounts.authMail.anonymousOut);
    r.unmount();
    useAccounts({
      config: { ...fx10.config, body: { ...base, auth_mail_available: { known: false, anonymous: false } } },
    });
    renderAccounts('/forgot');
    expect((await screen.findByRole('status')).textContent).toBe(ko.accounts.authMail.allOut);
  });

  it('받는 주소 상한이면 (202 mail_limited) 코드·재설정 화면이 최근 메일의 재설정 링크를 안내 (T-56 N2)', async () => {
    // T-56 서버의 202 에 더해진 필드 mail_limited 만 바꾼 응답 (그 밖은 기록한 202 그대로)
    const limited = (rec: typeof fx10.codeRequested) => ({
      ...rec,
      body: { ...(rec.body as Record<string, unknown>), mail_limited: true },
    });
    useAccounts({ codeRequest: limited(fx10.codeRequested), resetRequest: limited(fx10.resetRequested) });
    const r = renderAccounts('/login');
    fireEvent.click(await screen.findByRole('tab', { name: L.tabCode }));
    type(ko.accounts.fields.email, 'victim@example.org');
    fireEvent.click(screen.getByRole('button', { name: L.sendCode }));
    expect((await screen.findByText(ko.accounts.authMail.recipientLimited)).getAttribute('role')).toBe(
      'status',
    );
    expect(screen.queryByText(L.codeSent)).toBeNull();
    r.unmount();
    renderAccounts('/forgot');
    type(
      await screen.findByLabelText(ko.accounts.fields.email).then(() => ko.accounts.fields.email),
      'victim@example.org',
    );
    fireEvent.click(screen.getByRole('button', { name: ko.accounts.forgot.submit }));
    await screen.findByRole('heading', { name: ko.accounts.forgot.sentTitle });
    expect(screen.getByText(ko.accounts.authMail.recipientLimited)).toBeTruthy();
    expect(screen.queryByText(ko.accounts.forgot.sentBody)).toBeNull();
  });
});

describe('위 막대·내 계정', () => {
  it('사용자 메뉴: 키보드로 열고 닫음, 관리자만 "관리자", 로그아웃 → 로그인 화면', async () => {
    const mock = useAccounts({ me: ADMIN });
    renderAccounts('/');
    const button = await screen.findByRole('button', { name: new RegExp(ADMIN.display_name!) });
    fireEvent.keyDown(button, { key: 'ArrowDown' });
    const menu = await screen.findByRole('menu');
    expect(within(menu).getByText(ADMIN.email)).toBeTruthy();
    const items = within(menu).getAllByRole('menuitem');
    expect(items.map((i) => i.textContent)).toEqual([
      ko.accounts.nav.account,
      ko.accounts.nav.admin,
      ko.accounts.nav.logout,
    ]);
    await waitFor(() => expect(document.activeElement).toBe(items[0]));
    fireEvent.keyDown(menu, { key: 'ArrowUp' });
    expect(document.activeElement).toBe(items[2]);
    fireEvent.keyDown(menu, { key: 'Escape' });
    expect(screen.queryByRole('menu')).toBeNull();
    expect(document.activeElement).toBe(button);
    fireEvent.click(button);
    fireEvent.click(
      within(await screen.findByRole('menu')).getByRole('menuitem', { name: ko.accounts.nav.logout }),
    );
    await screen.findByText(L.loggedOut);
    expect(mock.count('POST', '/auth/logout')).toBe(1);
  });

  it('일반 사용자 메뉴에는 관리자가 없다', async () => {
    useAccounts({ me: USER });
    renderAccounts('/');
    fireEvent.click(await screen.findByRole('button', { name: new RegExp(USER.email) }));
    expect(within(await screen.findByRole('menu')).queryByText(ko.accounts.nav.admin)).toBeNull();
  });

  it('내 계정: 사용량(서버 수), 표시 이름, 틀린 지금 비밀번호, 계정 삭제(이메일 입력 + 비밀번호)', async () => {
    const mock = useAccounts({ me: meOf(fx10.meWithProject), passwordChange: fx10.passwordChangeInvalid });
    renderAccounts('/account');
    await screen.findByRole('heading', { name: ko.accounts.account.title });
    const usage = screen.getByRole('region', { name: ko.accounts.account.usageTitle });
    const row = within(usage).getByRole('row', { name: new RegExp(ko.accounts.account.usageRows.projects!) });
    expect(
      within(row)
        .getAllByRole('cell')
        .map((c) => c.textContent),
    ).toEqual(['1', '2']); // T-52: 새 계정(확인 24시간 안)의 프로젝트 한도
    expect(within(usage).getByRole('row', { name: /대기 중인 분석 작업/ }).textContent).toContain('40');

    type(ko.accounts.fields.displayName, '새 이름');
    fireEvent.click(screen.getByRole('button', { name: ko.accounts.account.saveName }));
    await waitFor(() => expect(mock.last('PATCH', '/auth/me')?.body).toEqual({ display_name: '새 이름' }));

    const pwSection = screen.getByRole('region', { name: ko.accounts.account.passwordTitle });
    // 비밀번호가 있는 계정: 지금 비밀번호로만 (서버가 코드를 받지 않음)
    expect(within(pwSection).queryByRole('button', { name: ko.accounts.admin.useCode })).toBeNull();
    fireEvent.change(within(pwSection).getByLabelText(ko.accounts.fields.currentPassword), {
      target: { value: 'not my password 1' },
    });
    fireEvent.change(within(pwSection).getByLabelText(ko.accounts.fields.newPassword), {
      target: { value: 'another synthetic passphrase 22' },
    });
    fireEvent.change(within(pwSection).getByLabelText(ko.accounts.fields.confirmPassword), {
      target: { value: 'another synthetic passphrase 22' },
    });
    fireEvent.click(within(pwSection).getByRole('button', { name: ko.accounts.account.changePassword }));
    expect((await within(pwSection).findByRole('alert')).textContent).toContain(
      ko.accounts.errors.invalid_credentials,
    );

    const del = screen.getByRole('region', { name: ko.accounts.account.deleteTitle });
    const remove = within(del).getByRole('button', { name: ko.accounts.account.deleteButton });
    expect(remove).toHaveProperty('disabled', true);
    fireEvent.change(within(del).getByLabelText(ko.accounts.account.deleteTypeLabel), {
      target: { value: 'admin@example.org' },
    });
    expect(remove).toHaveProperty('disabled', true); // 본인 확인도 필요
    fireEvent.change(within(del).getByLabelText(ko.accounts.fields.currentPassword), {
      target: { value: 'synthetic passphrase for tests 1' },
    });
    fireEvent.click(remove);
    await screen.findByText(L.deleted);
    expect(mock.last('DELETE', '/auth/me')!.body).toEqual({ password: 'synthetic passphrase for tests 1' });
  });

  it('코드 전용 계정: 비밀번호를 만들려면 이메일 코드부터', async () => {
    const mock = useAccounts({ me: CODE_ONLY });
    renderAccounts('/account');
    const section = await screen.findByRole('region', { name: ko.accounts.account.passwordCreateTitle });
    expect(within(section).getByText(ko.accounts.account.codeOnly)).toBeTruthy();
    expect(within(section).queryByLabelText(ko.accounts.fields.currentPassword)).toBeNull();
    fireEvent.click(within(section).getByRole('button', { name: ko.accounts.account.requestCode }));
    await within(section).findByText(ko.accounts.account.codeRequested);
    expect(mock.last('POST', '/auth/code/request')!.body).toEqual({ email: CODE_ONLY.email });
  });

  it('모든 기기에서 로그아웃 → 로그인 화면', async () => {
    const mock = useAccounts({ me: USER });
    renderAccounts('/account');
    fireEvent.click(await screen.findByRole('button', { name: ko.accounts.account.logoutAll }));
    await screen.findByText(L.loggedOut);
    expect(mock.count('POST', '/auth/logout-all')).toBe(1);
  });
});

describe('관리자', () => {
  it('본인 확인을 요구하면 재인증 → 사용자·사이트 사용량·가입 스위치·보안 기록', async () => {
    const mock = useAccounts({ me: ADMIN, reauthRequired: true });
    renderAccounts('/admin');
    await screen.findByRole('heading', { name: ko.accounts.admin.reauthTitle });
    type(ko.accounts.fields.currentPassword, 'another synthetic passphrase 22');
    fireEvent.click(screen.getByRole('button', { name: ko.accounts.admin.reauthSubmit }));
    const users = await screen.findByRole('region', { name: ko.accounts.admin.usersTitle });
    expect(mock.last('POST', '/auth/reauth')!.body).toEqual({ password: 'another synthetic passphrase 22' });
    expect(within(users).getByText('admin@example.org')).toBeTruthy();
    expect(within(users).getByText('user-two@example.org')).toBeTruthy();
    const site = screen.getByRole('region', { name: ko.accounts.admin.siteTitle });
    // T-54 (N5): 기본 예산 가입 30 · 인증 60 (메일 서비스 하루 한도 100 안)
    expect(within(site).getByRole('row', { name: /오늘 가입·확인 메일/ }).textContent).toContain('30');
    expect(within(site).getByRole('row', { name: /오늘 로그인 코드·재설정 메일/ }).textContent).toContain(
      '60',
    );
    // T-54 (N8): 초대 링크 — 목록 (서버 값 그대로)
    const invites = await screen.findByRole('region', { name: ko.accounts.admin.inviteTitle });
    await within(invites).findByText('합성 수업');
    await screen.findByRole('region', { name: ko.accounts.admin.auditTitle });
    expect(screen.getAllByText('auth.reauth').length).toBeGreaterThan(0);

    const sw = await screen.findByRole('switch', { name: ko.accounts.admin.signupOpen });
    expect((sw as HTMLInputElement).checked).toBe(true);
    fireEvent.click(sw);
    await screen.findByText(ko.accounts.admin.signupClosedNow);
    expect(mock.last('PUT', '/admin/settings')!.body).toEqual({ signup_open: false });

    type(ko.accounts.admin.filter, 'two');
    expect(within(users).queryByText('admin@example.org')).toBeNull();
    expect(within(users).getByText('user-two@example.org')).toBeTruthy();
  });

  it('자기 계정 중지는 서버가 거절 (문구)', async () => {
    useAccounts({ me: ADMIN, adminDisable: fx10.adminDisableSelf });
    renderAccounts('/admin');
    const users = await screen.findByRole('region', { name: ko.accounts.admin.usersTitle });
    const row = await within(users).findByRole('row', { name: /admin@example\.org/ });
    fireEvent.click(within(row).getByRole('button', { name: ko.accounts.admin.disable }));
    expect((await within(users).findByRole('alert')).textContent).toContain(
      ko.accounts.errors.cannot_disable_self,
    );
  });

  it('한도 바꾸기: 비운 칸은 보내지 않는다', async () => {
    const mock = useAccounts({ me: ADMIN });
    renderAccounts('/admin');
    const users = await screen.findByRole('region', { name: ko.accounts.admin.usersTitle });
    const row = await within(users).findByRole('row', { name: /user-two@example\.org/ });
    fireEvent.click(within(row).getByRole('button', { name: ko.accounts.admin.quotas }));
    const dialog = await screen.findByRole('dialog');
    fireEvent.change(within(dialog).getByLabelText(ko.accounts.admin.quotaNames.projects!), {
      target: { value: '1' },
    });
    fireEvent.change(within(dialog).getByLabelText(ko.accounts.admin.quotaNames.bootstrap!), {
      target: { value: '-3' },
    });
    expect(within(dialog).getByText(ko.accounts.admin.quotaInvalid)).toBeTruthy();
    fireEvent.change(within(dialog).getByLabelText(ko.accounts.admin.quotaNames.bootstrap!), {
      target: { value: '' },
    });
    fireEvent.click(within(dialog).getByRole('button', { name: ko.common.save }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(mock.last('PUT', `/admin/users/${USER.id}/quotas`)!.body).toEqual({ overrides: { projects: 1 } });
  });

  it('관리자가 아니면 막힘 문구', async () => {
    useAccounts({ me: USER });
    renderAccounts('/admin');
    await screen.findByText(ko.accounts.admin.forbidden);
  });
});

describe('401 과 한도', () => {
  it('어디서든 401 login_required 가 오면 로그인 화면 (안내) → 다시 로그인하면 그 주소로', async () => {
    const mock = useAccounts({ me: ADMIN, projects: fx10.projectsAnonymous });
    renderAccounts('/');
    await screen.findByText(L.sessionEnded);
    mock.setMe(null);
    type(ko.accounts.fields.email, 'admin@example.org');
    type(ko.accounts.fields.password, 'synthetic passphrase for tests 1');
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: L.submit }));
    });
    await waitFor(() => expect(mock.count('POST', '/auth/login')).toBe(1));
  });

  it('프로젝트 수 한도 → 한도 값이 든 문구; 다른 한도도 detail 의 값으로', async () => {
    useAccounts({ me: meOf(fx10.meWithProject), createProject: fx10.projectQuota });
    renderAccounts('/');
    await screen.findByText(ko.accounts.projectsUsage('1', '2'));
    fireEvent.change(screen.getByLabelText(ko.projects.newName), { target: { value: '새 프로젝트' } });
    fireEvent.click(screen.getByRole('button', { name: ko.projects.createButton }));
    expect((await screen.findByRole('alert')).textContent).toContain(ko.accounts.limits.project_quota('1'));
    expect(errorMessage('payload_too_large', fx10.uploadTooLarge.body.error.detail)).toBe(
      ko.accounts.limits.payload_too_large('64 B'),
    );
    // 서버 시험(tests/test_f10_job_quota.py)과 같은 detail 꼴
    expect(errorMessage('job_quota', { limit: 300, queued: 290, requested: 15 })).toBe(
      ko.accounts.limits.job_quota('300', '290', '15'),
    );
    expect(errorMessage('export_quota', { limit: 60 })).toBe(ko.accounts.limits.export_quota('60'));
    expect(errorMessage('bootstrap_quota', { limit: 10000, boot: 20000, analysis_id: 'a' })).toBe(
      ko.accounts.limits.bootstrap_quota('10,000', '20,000'),
    );
    expect(errorMessage('storage_quota', { limit_bytes: 1048576, used_bytes: 0 })).toBe(
      ko.accounts.limits.storage_quota('1 MB', '0 B'),
    );
    // T-52: 업로드 읽기 대기 한도, 무거운 요청의 바쁨·시간 한도, launch·local 의 프록시 머리글 거절
    expect(errorMessage('job_quota', { limit: 3, queued: 3, requested: 1, kind: 'ingest' })).toBe(
      ko.accounts.limits.job_quota_ingest('3'),
    );
    expect(errorMessage('busy', { retry_after: 5 })).toBe(ko.accounts.limits.busy('5'));
    expect(errorMessage('heavy_timeout', { timeout_s: 20 })).toBe(ko.accounts.errors.heavy_timeout);
    const proxied = fx10.proxiedRequest.body.error as { code: string; detail: unknown };
    expect(fx10.proxiedRequest.status).toBe(403);
    expect(errorMessage(proxied.code, proxied.detail)).toBe(ko.accounts.errors.proxied_request);
  });
});

// 메모: Me 형식이 기록한 응답과 맞는지 (형식 검사기용 쓰임)
export const _typed: Me[] = [ADMIN, USER, CODE_ONLY];

describe('Turnstile', () => {
  const SRC = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';
  const scripts = () => [...document.head.querySelectorAll('script')].map((s) => s.getAttribute('src'));

  it('사이트 키가 없으면 스크립트를 불러오지 않는다', async () => {
    useAccounts();
    renderAccounts('/signup');
    await screen.findByRole('heading', { name: ko.accounts.signup.title });
    expect(scripts()).not.toContain(SRC);
    expect(screen.queryByRole('group', { name: ko.accounts.turnstile.label })).toBeNull();
  });

  it('사이트 키가 있으면 그 출처의 스크립트 하나만 불러오고, 확인 값을 받아야 가입 단추가 켜진다', async () => {
    const mock = useAccounts({ config: fx10.configTurnstile });
    renderAccounts('/signup');
    await screen.findByRole('group', { name: ko.accounts.turnstile.label });
    await waitFor(() => expect(scripts().filter((s) => s === SRC)).toHaveLength(1));
    type(ko.accounts.fields.email, 'new-user@example.org');
    const submit = screen.getByRole('button', { name: ko.accounts.signup.submit });
    expect(submit).toHaveProperty('disabled', true);
    // 스크립트가 불러와진 것처럼: 위젯이 확인 값을 준다
    let callback: ((t: string) => void) | undefined;
    window.turnstile = {
      render: (_el, opts) => {
        callback = opts.callback as (t: string) => void;
        return 'w1';
      },
      remove: () => undefined,
    };
    const el = document.head.querySelector(`script[src="${SRC}"]`) as HTMLScriptElement;
    act(() => el.onload?.(new Event('load')));
    await waitFor(() => expect(callback).toBeDefined());
    act(() => callback!('synthetic-turnstile-response'));
    await waitFor(() => expect(submit).toHaveProperty('disabled', false));
    fireEvent.click(submit);
    await screen.findByRole('heading', { name: ko.accounts.signup.checkTitle });
    expect(mock.last('POST', '/auth/signup')!.body).toMatchObject({
      turnstile: 'synthetic-turnstile-response',
    });
    delete window.turnstile;
  });
});
