// msw 처리기 한 벌을 만드는 도구. 기록 세트(F1·F3 / F2 / F4)는 각자 "경로 → 응답 고르기" 표만 내고,
// 여기서 (방법, 경로) 하나마다 처리기를 딱 하나 만든다. 요청은 경로의 프로젝트 id 로 그 프로젝트를 기록한
// 세트에 넘긴다 (세트끼리 겹치는 처리기가 없음; 같은 세트 안에서 같은 경로를 두 번 적으면 만들 때 오류).
// - 프로젝트 id 가 없는 경로(/meta, /templates, /projects …)는 세트 하나만 적을 수 있다.
// - 기록한 세트가 없는 프로젝트 → 서버처럼 not_found (기록한 오류 응답).
// - 세트에 기록이 없는 경로 → 501 not_recorded (시험이 기록하지 않은 요청을 보냈음이 드러나게).
import { http, HttpResponse, type HttpHandler } from 'msw';

type Resolver = Parameters<typeof http.get>[1];
type Method = 'get' | 'post' | 'put' | 'patch' | 'delete';

export interface Route {
  method: Method;
  /** API 접두어 뒤의 경로 (예: /projects/:pid/workspace) */
  path: string;
  resolver: Resolver;
}

const make =
  (method: Method) =>
  (path: string, resolver: Resolver): Route => ({ method, path, resolver });

export const route = {
  get: make('get'),
  post: make('post'),
  put: make('put'),
  patch: make('patch'),
  delete: make('delete'),
};

export interface RecordedSet {
  /** 기록 세트 이름 (오류 문구용) */
  name: string;
  /** 이 세트가 기록한 프로젝트 id */
  projects: readonly string[];
  routes: readonly Route[];
}

export const routeKey = (r: Pick<Route, 'method' | 'path'>) => `${r.method.toUpperCase()} ${r.path}`;

export function notRecorded(set: string, key: string) {
  return HttpResponse.json(
    { error: { code: 'not_recorded', message: `${set}: ${key} 기록 없음`, detail: {} } },
    { status: 501 },
  );
}

export function patternsOverlap(
  a: Pick<Route, 'method' | 'path'>,
  b: Pick<Route, 'method' | 'path'>,
): boolean {
  if (a.method !== b.method) return false;
  const sa = a.path.split('/');
  const sb = b.path.split('/');
  if (sa.length !== sb.length) return false;
  return sa.every((x, i) => x === sb[i] || x.startsWith(':') || sb[i]!.startsWith(':'));
}

export function buildHandlers(
  api: string,
  sets: readonly RecordedSet[],
  unknownProject: () => Response,
): HttpHandler[] {
  const keys = new Map<string, Pick<Route, 'method' | 'path'>>();
  const owners = new Map<string, RecordedSet>();
  for (const s of sets) {
    const seen = new Set<string>();
    for (const r of s.routes) {
      const k = routeKey(r);
      if (seen.has(k)) throw new Error(`${s.name}: 같은 경로를 두 번 적음 — ${k}`);
      seen.add(k);
      keys.set(k, r);
    }
    for (const pid of s.projects) {
      if (owners.has(pid)) throw new Error(`프로젝트 ${pid} 를 두 세트가 기록함`);
      owners.set(pid, s);
    }
  }
  // 서로 다른 경로라도 같은 주소에 맞을 수 있으면 (예: docs/:kind 와 docs/mapping) 겹침으로 본다.
  const list = [...keys.values()];
  for (let i = 0; i < list.length; i += 1) {
    for (let j = i + 1; j < list.length; j += 1) {
      if (patternsOverlap(list[i]!, list[j]!)) {
        throw new Error(`겹치는 경로 — ${routeKey(list[i]!)} / ${routeKey(list[j]!)}`);
      }
    }
  }
  const handlers: HttpHandler[] = [];
  for (const [k, { method, path }] of keys) {
    const scoped = path.includes(':pid');
    const defining = sets.filter((s) => s.routes.some((r) => routeKey(r) === k));
    if (!scoped && defining.length > 1) {
      throw new Error(`프로젝트 밖 경로를 두 세트가 적음 — ${k} (${defining.map((s) => s.name).join(', ')})`);
    }
    handlers.push(
      http[method](`${api}${path}`, (info) => {
        const set = scoped ? owners.get(String(info.params.pid)) : defining[0];
        if (set === undefined) return unknownProject();
        const r = set.routes.find((x) => routeKey(x) === k);
        return r ? r.resolver(info) : notRecorded(set.name, k);
      }),
    );
  }
  return handlers;
}
