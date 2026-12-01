// F9: 로컬 접속 방식(ANALYSIS03_ACCESS=local) 서버에 붙어 있을 때 늘 보이는 작은 배지.
// 서버의 GET /meta 의 access 로만 정한다 (화면이 짐작하지 않음). 설명은 마우스를 올리거나 키보드로 초점을 주면
// 보이는 말풍선이며, 화면 읽기 프로그램에는 aria-describedby 로 늘 읽힌다.
import { useId } from 'react';
import { useMeta } from '../api/hooks';
import { ko } from '../i18n/ko';
import './localAccessBadge.css';

export function LocalAccessBadge() {
  const meta = useMeta();
  const tipId = useId();
  if (meta.data?.access !== 'local') return null;
  return (
    <div className="local-access">
      <span
        className="badge badge-warn local-access-badge"
        tabIndex={0}
        aria-describedby={tipId}
        onKeyDown={(e) => {
          if (e.key === 'Escape') e.currentTarget.blur(); // 말풍선 닫기
        }}
      >
        {ko.serviceAccess.badge}
      </span>
      <span role="tooltip" id={tipId} className="local-access-tip">
        {ko.serviceAccess.badgeTip}
      </span>
    </div>
  );
}
