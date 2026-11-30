// 비동기 업로드 고정 응답 (T-43; 파일 이름 upload_*). record-fixtures.mjs 가 부른다. 프로젝트를 따로 만들고 지운다.
// 올리는 파일: 합성 자료 syn_a.sav, 그리고 이 스크립트가 만드는 합성 파일(값은 모두 1, 변수명 c1…)뿐이다.
//   - 202 → 상태 확인(queued…) → done (syn_a.sav, ?wait=0)
//   - 읽기 오류 (기다림 안에 끝나 422): 제어 문자가 든 변수명, DOCTYPE 이 든 xlsx, 열 1,001개
//   - 셀 예산 초과 (5 MB 넘는 파일이라 서버가 기다리지 않음 → 202 → failed too_many_cells)
//   - 취소: 큰 파일 뒤에 줄 선 업로드를 POST jobs/{id}/cancel → cancelled
import { readFile } from 'node:fs/promises';
import { crc32 } from 'node:zlib';

const SAV = new URL('../../golden/synthetic/s1/syn_a.sav', import.meta.url);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** 압축하지 않은(stored) zip 하나 (항목 이름 → 내용 문자열). */
function storedZip(entries) {
  const locals = [];
  const centrals = [];
  let offset = 0;
  for (const [name, text] of Object.entries(entries)) {
    const nameBuf = Buffer.from(name, 'utf8');
    const data = Buffer.from(text, 'utf8');
    const crc = crc32(data) >>> 0;
    const local = Buffer.alloc(30);
    local.writeUInt32LE(0x04034b50, 0);
    local.writeUInt16LE(20, 4);
    local.writeUInt32LE(crc, 14);
    local.writeUInt32LE(data.length, 18);
    local.writeUInt32LE(data.length, 22);
    local.writeUInt16LE(nameBuf.length, 26);
    locals.push(local, nameBuf, data);
    const central = Buffer.alloc(46);
    central.writeUInt32LE(0x02014b50, 0);
    central.writeUInt16LE(20, 4);
    central.writeUInt16LE(20, 6);
    central.writeUInt32LE(crc, 16);
    central.writeUInt32LE(data.length, 20);
    central.writeUInt32LE(data.length, 24);
    central.writeUInt16LE(nameBuf.length, 28);
    central.writeUInt32LE(offset, 42);
    centrals.push(central, nameBuf);
    offset += 30 + nameBuf.length + data.length;
  }
  const cd = Buffer.concat(centrals);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  const n = Object.keys(entries).length;
  end.writeUInt16LE(n, 8);
  end.writeUInt16LE(n, 10);
  end.writeUInt32LE(cd.length, 12);
  end.writeUInt32LE(offset, 16);
  return Buffer.concat([...locals, cd, end]);
}

/** 값이 모두 1 인 합성 CSV (열 이름 c1…cN). */
function onesCsv(columns, rows) {
  const header = Array.from({ length: columns }, (_, i) => `c${i + 1}`).join(',');
  const row = Array(columns).fill('1').join(',');
  return `${header}\n${Array(rows).fill(row).join('\n')}\n`;
}

function formOf(bytes, name) {
  const form = new FormData();
  form.append('file', new Blob([bytes]), name);
  return form;
}

const FINAL = ['done', 'failed', 'cancelled', 'missing'];

export async function recordUploadFixtures({ call, save, must }) {
  const project = must(await call('POST', '/projects', { name: '합성 업로드 (비동기)' }), 201, 'create');
  const P = `/projects/${project.id}`;
  try {
    // 1. 202 → 상태 확인 → done
    const sav = await readFile(SAV);
    const accepted = must(await call('POST', `${P}/uploads?wait=0`, formOf(sav, 'syn_a.sav')), 202, '202');
    await save('upload_accepted', { status: 202, body: accepted });
    const status = (id) => call('GET', `${P}/uploads/${id}`);
    let first = await status(accepted.upload.id);
    await save('upload_status_pending', first);
    if (FINAL.includes(first.body.status))
      console.warn('주의: 첫 상태 확인에서 이미 끝남 (pending 기록이 끝난 상태)');
    let rec = first;
    for (let i = 0; i < 300 && !FINAL.includes(rec.body.status); i += 1) {
      await sleep(100);
      rec = await status(accepted.upload.id);
    }
    if (rec.body.status !== 'done') throw new Error(`업로드 읽기가 끝나지 않음: ${rec.body.status}`);
    await save('upload_status_done', rec);

    // 2. 읽기 오류 (작은 파일: 서버가 기다려 422 로 답함)
    const control = '"x\ty",b\n1,2\n';
    await save(
      'upload_header_control',
      await call('POST', `${P}/uploads`, formOf(Buffer.from(control), 'ctl.csv')),
    );
    const doctype = storedZip({
      '[Content_Types].xml':
        '<?xml version="1.0"?><!DOCTYPE t [<!ENTITY a "a">]><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
    });
    await save('upload_doctype', await call('POST', `${P}/uploads`, formOf(doctype, 'doctype.xlsx')));
    await save(
      'upload_too_many_columns',
      await call('POST', `${P}/uploads`, formOf(Buffer.from(onesCsv(1001, 1)), 'wide.csv')),
    );

    // 3. 셀 예산 초과: 1,000열 × 5,001행 (약 10 MB) → 202 → failed
    const big = Buffer.from(onesCsv(1000, 5001));
    const bigAccepted = must(await call('POST', `${P}/uploads`, formOf(big, 'cells.csv')), 202, 'big 202');
    await save('upload_cells_accepted', { status: 202, body: bigAccepted });
    // 4. 취소: 큰 파일이 읽히는 동안 줄 선 업로드를 취소한다 (워커 하나가 차례로 읽음)
    const queued = must(
      await call('POST', `${P}/uploads?wait=0`, formOf(sav, 'syn_a.sav')),
      202,
      'queued 202',
    );
    await save('upload_cancel_accepted', { status: 202, body: queued });
    await save('upload_cancel_job', await call('POST', `${P}/jobs/${queued.job_id}/cancel`));
    let failed = await status(bigAccepted.upload.id);
    for (let i = 0; i < 600 && !FINAL.includes(failed.body.status); i += 1) {
      await sleep(100);
      failed = await status(bigAccepted.upload.id);
    }
    if (failed.body.status !== 'failed')
      throw new Error(`셀 예산 업로드가 실패로 끝나지 않음: ${failed.body.status}`);
    await save('upload_status_failed', failed);
    let cancelled = await status(queued.upload.id);
    for (let i = 0; i < 300 && !FINAL.includes(cancelled.body.status); i += 1) {
      await sleep(100);
      cancelled = await status(queued.upload.id);
    }
    if (cancelled.body.status !== 'cancelled') throw new Error(`취소가 되지 않음: ${cancelled.body.status}`);
    await save('upload_status_cancelled', cancelled);
  } finally {
    await call('DELETE', P);
  }
}
