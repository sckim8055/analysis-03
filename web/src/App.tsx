import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { lazy, Suspense, useEffect, useState, useSyncExternalStore } from 'react';
import { BrowserRouter, MemoryRouter, Route, Routes } from 'react-router-dom';
import { getAccessMode, subscribeAccess } from './api/access';
import { ApiError } from './api/client';
import { getSessionPhase, subscribeSession } from './api/token';
import { LocalAccessBadge } from './components/LocalAccessBadge';
import { ToastProvider } from './components/Toast';
import { ProjectListPage } from './pages/ProjectListPage';
import { TokenPage } from './pages/TokenPage';
import { WorkspaceLayout } from './pages/WorkspaceLayout';
import { ko } from './i18n/ko';
import { workspaceChildRoutes } from './routes';

// F10: 계정 모드 화면은 따로 불러온다 (launch·local 방식에서는 내려받지 않음).
const AccountsRoot = lazy(() =>
  import('./pages/accounts/AccountsRoot').then((m) => ({ default: m.AccountsRoot })),
);

export function makeQueryClient(onUnauthorized: () => void): QueryClient {
  const onError = (err: unknown) => {
    if (err instanceof ApiError && err.isUnauthorized) onUnauthorized();
  };
  return new QueryClient({
    queryCache: new QueryCache({ onError }),
    mutationCache: new MutationCache({ onError }),
    defaultOptions: {
      queries: {
        retry: (failures, err) => !(err instanceof ApiError && err.status > 0) && failures < 1,
        refetchOnWindowFocus: false,
      },
    },
  });
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<ProjectListPage />} />
      <Route path="/projects/:projectId" element={<WorkspaceLayout />}>
        {workspaceChildRoutes()}
      </Route>
      <Route path="*" element={<ProjectListPage />} />
    </Routes>
  );
}

export interface AppProps {
  /** 시험용: 메모리 라우터의 첫 주소 */
  initialPath?: string;
  queryClient?: QueryClient;
}

export function App({ initialPath, queryClient }: AppProps) {
  const [unauthorized, setUnauthorized] = useState(false);
  const [client] = useState(() => queryClient ?? makeQueryClient(() => setUnauthorized(true)));
  const phase = useSyncExternalStore(subscribeSession, getSessionPhase);
  const access = useSyncExternalStore(subscribeAccess, getAccessMode);
  // F9: 다시 접속(새 세션)을 시작하면 예전 거절 상태를 지운다.
  useEffect(() => {
    if (phase !== 'ready') setUnauthorized(false);
  }, [phase]);
  // F10: 계정 모드·접속 방식을 정하는 중에는 계정 화면 쪽이 그린다 (토큰 흐름을 쓰지 않음).
  if (access !== 'legacy') {
    return (
      <Suspense fallback={<p className="muted page">{ko.common.loading}</p>}>
        <AccountsRoot access={access} initialPath={initialPath} />
      </Suspense>
    );
  }
  if (phase !== 'ready') return <TokenPage kind={phase} />;
  if (unauthorized) return <TokenPage kind="invalid" />;
  const routes = <AppRoutes />;
  return (
    <QueryClientProvider client={client}>
      <ToastProvider>
        <LocalAccessBadge />
        {initialPath !== undefined ? (
          <MemoryRouter initialEntries={[initialPath]}>{routes}</MemoryRouter>
        ) : (
          <BrowserRouter>{routes}</BrowserRouter>
        )}
      </ToastProvider>
    </QueryClientProvider>
  );
}
