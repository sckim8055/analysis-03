// 내려받은 파일(Blob)을 사용자 디스크에 저장하게 한다 (blob: 주소, 외부 링크 아님).
import type { Download } from '../api/client';

export function saveDownload({ blob, filename }: Download, doc: Document = document): void {
  const url = URL.createObjectURL(blob);
  try {
    const a = doc.createElement('a');
    a.href = url;
    a.download = filename;
    a.rel = 'noopener';
    doc.body.appendChild(a);
    a.click();
    a.remove();
  } finally {
    URL.revokeObjectURL(url);
  }
}
