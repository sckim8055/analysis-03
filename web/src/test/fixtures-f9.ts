// F9 (로컬 접속 방식) 시험의 고정 응답: scripts/record-fixtures-f9.mjs 가 실제 로컬 서버에서 기록한 것
// (launch 방식 서버: session_local_off / local 방식 + --with-worker 서버: session_local_denied, meta_local,
// health_with_worker; 서버·워커를 따로 띄운 배치: health_worker_seen, health_worker_off). 성공한 세션 응답(토큰)은 기록하지 않으므로 시험은 합성 토큰을 쓴다.
import type { components } from '../api/schema';
import type { Meta } from '../api/types-workspace';
import type { Recorded } from './fixtures';
import healthWithWorker from './fixtures/f9_health_with_worker.json';
import healthWorkerOff from './fixtures/f9_health_worker_off.json';
import healthWorkerSeen from './fixtures/f9_health_worker_seen.json';
import metaLocal from './fixtures/f9_meta_local.json';
import sessionLocalDenied from './fixtures/f9_session_local_denied.json';
import sessionLocalOff from './fixtures/f9_session_local_off.json';

type ErrorBody = components['schemas']['ErrorResponse'];
const r = <T>(x: unknown) => x as Recorded<T>;

export const fx9 = {
  sessionLocalOff: r<ErrorBody>(sessionLocalOff),
  sessionLocalDenied: r<ErrorBody>(sessionLocalDenied),
  metaLocal: r<Meta>(metaLocal),
  healthWithWorker: r<components['schemas']['Health']>(healthWithWorker),
  /** 서버·워커를 따로 띄운 배치: 워커 실행 중 / 워커를 끝내고 15초 넘게 지남 */
  healthWorkerSeen: r<components['schemas']['Health']>(healthWorkerSeen),
  healthWorkerOff: r<components['schemas']['Health']>(healthWorkerOff),
};
