import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useState, useSyncExternalStore } from 'react';
import { BrowserRouter, MemoryRouter, Route, Routes } from 'react-router-dom';
import { ApiError } from './api/client';
import { getSessionPhase, subscribeSession } from './api/token';
import { ToastProvider } from './components/Toast';
import { ProjectListPage } from './pages/ProjectListPage';
import { TokenPage } from './pages/TokenPage';
import { WorkspaceLayout } from './pages/WorkspaceLayout';
import { workspaceChildRoutes } from './routes';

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
  if (phase !== 'ready') return <TokenPage kind={phase} />;
  if (unauthorized) return <TokenPage kind="invalid" />;
  const routes = <AppRoutes />;
  return (
    <QueryClientProvider client={client}>
      <ToastProvider>
        {initialPath !== undefined ? (
          <MemoryRouter initialEntries={[initialPath]}>{routes}</MemoryRouter>
        ) : (
          <BrowserRouter>{routes}</BrowserRouter>
        )}
      </ToastProvider>
    </QueryClientProvider>
  );
}
