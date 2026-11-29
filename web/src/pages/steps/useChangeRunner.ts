// 변경 작업 저장 도우미: 진행 중 표시·오류 상태·성공 알림을 한 곳에서.
import { useCallback, useState } from 'react';
import type { ChangeOperation, ChangesResult } from '../../api/types';
import { useToast } from '../../components/Toast';
import { useWorkspace } from '../../state/WorkspaceContext';

export function useChangeRunner() {
  const { applyChanges } = useWorkspace();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  const run = useCallback(
    async (ops: ChangeOperation[], success: string): Promise<ChangesResult | null> => {
      setBusy(true);
      setError(null);
      try {
        const res = await applyChanges(ops);
        toast.show(success, 'ok');
        return res;
      } catch (err) {
        setError(err);
        return null;
      } finally {
        setBusy(false);
      }
    },
    [applyChanges, toast],
  );

  return { run, busy, error, setError };
}
