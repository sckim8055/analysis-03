// F10: 계정 모드 화면 시험용 렌더 (메모리 라우터 + 재시도 없는 질의 클라이언트).
import { render } from '@testing-library/react';
import { StrictMode } from 'react';
import { afterEach } from 'vitest';
import { setAccessModeForTests } from '../api/access';
import { setAccountLinkForTests } from '../api/boot';
import { AccountsApp, makeAccountsQueryClient } from '../pages/accounts/AccountsRoot';
import { resetAccountsSessionForTests } from '../pages/accounts/session';

afterEach(() => {
  setAccessModeForTests('legacy');
  setAccountLinkForTests(null);
  resetAccountsSessionForTests();
});

export function renderAccounts(path: string) {
  const client = makeAccountsQueryClient();
  client.setDefaultOptions({ queries: { retry: false, refetchOnWindowFocus: false } });
  return {
    client,
    ...render(
      <StrictMode>
        <AccountsApp initialPath={path} queryClient={client} />
      </StrictMode>,
    ),
  };
}
