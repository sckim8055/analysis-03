// 기록 스크립트·연기 시험이 쓰는 접속 (T-43 시작 흐름).
// - 보통 서버(개발 모드 아님): 서버가 시작할 때 출력한 주소 전체를 ANALYSIS03_LAUNCH_URL 로 준다
//   (`http://127.0.0.1:<포트>/#launch=<일회용 실행 코드>`). 브라우저와 같이 POST /api/v1/session 으로 바꾼다.
//   코드는 한 번만, 5분 안에만 쓸 수 있다 (다시 하려면 서버를 다시 시작).
// - 개발 모드 서버(ANALYSIS03_DEV=1): ANALYSIS03_TOKEN 으로 고정 토큰을 줄 수도 있다.
// 코드·토큰은 환경 변수와 메모리에만 두고 파일·로그에 쓰지 않는다.

/** 주소의 #launch= 값 (없으면 null). */
export function launchCodeOf(url) {
  const i = url.indexOf('#');
  if (i < 0) return null;
  return new URLSearchParams(url.slice(i + 1)).get('launch');
}

/** 실행 코드를 세션 토큰으로 바꾼다. 실패하면 서버 오류 코드와 함께 던진다 (코드·토큰은 메시지에 넣지 않음). */
export async function exchangeLaunchCode(apiBase, code) {
  const res = await fetch(`${apiBase}/session`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ code }),
  });
  const body = await res.json();
  if (res.status !== 200 || typeof body.token !== 'string') {
    throw new Error(`실행 코드 교환 실패: HTTP ${res.status} ${body?.error?.code ?? ''}`);
  }
  return body.token;
}

/** 환경 변수에서 토큰을 얻는다: ANALYSIS03_LAUNCH_URL (교환) → ANALYSIS03_TOKEN (개발 모드). */
export async function obtainToken(apiBase) {
  const url = process.env.ANALYSIS03_LAUNCH_URL || '';
  if (url) {
    const code = launchCodeOf(url);
    if (!code) throw new Error('ANALYSIS03_LAUNCH_URL 에 #launch= 가 없음');
    return { token: await exchangeLaunchCode(apiBase, code), code };
  }
  const token = process.env.ANALYSIS03_TOKEN || '';
  if (token) return { token, code: null };
  throw new Error('ANALYSIS03_LAUNCH_URL (서버가 출력한 주소) 또는 개발 모드의 ANALYSIS03_TOKEN 이 필요함');
}
