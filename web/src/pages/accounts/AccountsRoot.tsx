// F10: 계정 모드의 화면 뿌리. 접속 방식을 정하는 중(booting)·서버에 닿지 못함(boot_failed)·계정 모드 앱.
// 계정 모드 앱: 로그인하지 않았으면 로그인·가입·확인·재설정 화면만, 로그인했으면 위 막대 + 프로젝트·작업 공간(지금 화면
// 그대로)·내 계정·관리자. 어디서든 401 login_required 가 오면 로그인 화면으로 (가려던 주소는 메모리에만).
import { QueryClient, QueryClientProvider, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState, type ReactNode } from 'react';
import { BrowserRouter, MemoryRouter, Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom';
import { getBootError, onLoginRequired, type AccessMode } from '../../api/access';
import { ApiError } from '../../api/client';
import { retryBoot } from '../../api/boot';
import { useProjects } from '../../api/hooks';
import { Button } from '../../components/Button';
import { ErrorNotice } from '../../components/ErrorNotice';
import { ToastProvider } from '../../components/Toast';
import { ko } from '../../i18n/ko';
import { formatCount } from '../../lib/counts';
import { workspaceChildRoutes } from '../../routes';
import { ProjectListPage } from '../ProjectListPage';
import { WorkspaceLayout } from '../WorkspaceLayout';
import { RetryNotice } from '../../components/RetryNotice';
import { AccountBar } from './AccountBar';
import { AccountPage } from './AccountPage';
import { AdminPage } from './AdminPage';
import { ForgotPage, ResetPage, VerifyPage } from './LinkPages';
import { LoginPage } from './LoginPage';
import {
  clearIntended,
  everSignedIn,
  peekIntended,
  rememberIntended,
  signedOut,
  signedOutNotice,
  useMe,
} from './session';
import { SignupPage } from './SignupPage';
import './accounts.css';

export function makeAccountsQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: (failures, err) => !(err instanceof ApiError && err.status > 0) && failures < 1,
        refetchOnWindowFocus: false,
      },
    },
  });
}

/** 401 login_required 가 오면 로그인 상태를 지운다 (RequireLogin 이 로그인 화면으로 보냄). */
function LoginRequiredListener() {
  const qc = useQueryClient();
  useEffect(() => onLoginRequired(() => signedOut(qc)), [qc]);
  return null;
}

function Loading() {
  return <p className="muted page">{ko.common.loading}</p>;
}

/** 로그인한 사용자만. 아니면 가려던 주소를 기억하고 로그인 화면으로. */
function RequireLogin() {
  const me = useMe();
  const location = useLocation();
  const qc = useQueryClient();
  const signedInNow = me.data !== undefined && me.data !== null;
  useEffect(() => {
    if (signedInNow) clearIntended(); // 로그인한 화면에 왔으면 기억한 주소는 다 씀
  }, [signedInNow]);
  if (me.isLoading) return <Loading />;
  if (me.error) {
    return (
      <main className="page">
        <ErrorNotice error={me.error} />
      </main>
    );
  }
  if (!me.data) {
    // 스스로 로그아웃·계정 삭제면 그 안내, 아니면 (세션 만료 등) 가려던 주소를 기억하고 "로그인이 끝났습니다"
    const own = signedOutNotice(qc);
    if (own === undefined) rememberIntended(location.pathname + location.search);
    const notice = own ?? (everSignedIn() ? 'expired' : undefined);
    return <Navigate to="/login" replace state={{ notice }} />;
  }
  return (
    <>
      <AccountBar me={me.data} />
      <RetryNotice />
      <Outlet />
    </>
  );
}

/** 로그인 전 화면 (로그인했으면 프로젝트 목록으로). */
function PublicOnly({ children }: { children: ReactNode }) {
  const me = useMe();
  if (me.isLoading) return <Loading />;
  if (me.data) return <Navigate to={peekIntended()} replace />;
  return <>{children}</>;
}

/** 프로젝트 목록 위의 "프로젝트 n / 한도 m" (서버 GET /auth/me 의 수). 목록이 바뀌면 다시 읽는다. */
function ProjectUsage() {
  const me = useMe();
  const projects = useProjects();
  const { refetch } = me;
  useEffect(() => {
    if (projects.dataUpdatedAt > 0) void refetch();
  }, [projects.dataUpdatedAt, refetch]);
  if (!me.data) return null;
  return (
    <div className="page account-usage-strip" role="status">
      {ko.accounts.projectsUsage(formatCount(me.data.usage.projects), formatCount(me.data.quotas.projects))}
    </div>
  );
}

export function AccountsRoutes() {
  return (
    <Routes>
      <Route
        path="/login"
        element={
          <PublicOnly>
            <LoginPage />
          </PublicOnly>
        }
      />
      <Route
        path="/signup"
        element={
          <PublicOnly>
            <SignupPage />
          </PublicOnly>
        }
      />
      <Route
        path="/forgot"
        element={
          <PublicOnly>
            <ForgotPage />
          </PublicOnly>
        }
      />
      <Route path="/verify" element={<VerifyPage />} />
      <Route path="/reset" element={<ResetPage />} />
      <Route element={<RequireLogin />}>
        <Route path="/account" element={<AccountPage />} />
        <Route path="/admin" element={<AdminPage />} />
        <Route
          path="/"
          element={
            <>
              <ProjectUsage />
              <ProjectListPage />
            </>
          }
        />
        <Route path="/projects/:projectId" element={<WorkspaceLayout />}>
          {workspaceChildRoutes()}
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

export interface AccountsAppProps {
  initialPath?: string;
  queryClient?: QueryClient;
}

export function AccountsApp({ initialPath, queryClient }: AccountsAppProps) {
  const [client] = useState(() => queryClient ?? makeAccountsQueryClient());
  const routes = <AccountsRoutes />;
  return (
    <QueryClientProvider client={client}>
      <ToastProvider>
        <LoginRequiredListener />
        {initialPath !== undefined ? (
          <MemoryRouter initialEntries={[initialPath]}>{routes}</MemoryRouter>
        ) : (
          <BrowserRouter>{routes}</BrowserRouter>
        )}
      </ToastProvider>
    </QueryClientProvider>
  );
}

export function AccountsRoot({ access, initialPath }: { access: AccessMode; initialPath?: string }) {
  if (access === 'booting') {
    return (
      <main className="token-page" aria-busy="true">
        <h1>{ko.accounts.boot.pendingTitle}</h1>
        <p role="status">{ko.accounts.boot.pendingBody}</p>
      </main>
    );
  }
  if (access === 'boot_failed') {
    return (
      <main className="token-page">
        <h1>{ko.accounts.boot.failedTitle}</h1>
        <p>{ko.accounts.boot.failedBody}</p>
        {getBootError() instanceof ApiError ? <ErrorNotice error={getBootError()} /> : null}
        <Button variant="primary" onClick={() => void retryBoot()}>
          {ko.common.retry}
        </Button>
      </main>
    );
  }
  return <AccountsApp initialPath={initialPath} />;
}
