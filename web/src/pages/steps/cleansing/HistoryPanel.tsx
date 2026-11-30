import { useState } from 'react';
import type { ChangeEntry } from '../../../api/types';
import { Button } from '../../../components/Button';
import { Dialog } from '../../../components/Dialog';
import { ErrorNotice } from '../../../components/ErrorNotice';
import { useToast } from '../../../components/Toast';
import { ko } from '../../../i18n/ko';
import { planWithout } from '../../../lib/history';
import { useWorkspace } from '../../../state/WorkspaceContext';
import { remergeOpTitle } from '../demographics/history';

/** 작업 매개변수를 한 줄 글자로 (JSON 그대로; 수를 다시 쓰지 않음). */
export function paramsText(params: Record<string, unknown>): string {
  return JSON.stringify(params);
}

/** 변경 기록. 되돌리기 = 그 작업을 뺀 나머지를 원자료에 다시 적용. */
export function HistoryPanel() {
  const { head, replayFromBase } = useWorkspace();
  const toast = useToast();
  const [target, setTarget] = useState<ChangeEntry | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const entries = head?.changes ?? [];

  async function undo() {
    if (!target) return;
    setBusy(true);
    setError(null);
    try {
      await replayFromBase(planWithout(entries, target.seq).operations);
      toast.show(ko.cleansing.undoDone, 'ok');
      setTarget(null);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel" aria-labelledby="history-title">
      <h2 id="history-title">{ko.cleansing.historyTitle}</h2>
      {entries.length === 0 ? <p className="muted">{ko.cleansing.historyEmpty}</p> : null}
      {entries.length > 0 ? (
        <ol className="history-list">
          {[...entries].reverse().map((e) => (
            <li key={e.seq}>
              <span className="history-seq">{e.seq}</span>
              <strong>{remergeOpTitle(e, entries) ?? ko.cleansing.opNames[e.op] ?? e.op}</strong>{' '}
              <code className="history-params">{paramsText(e.params)}</code>
              {e.reason ? (
                <span className="muted">
                  {' '}
                  · {ko.common.reason}: {e.reason}
                </span>
              ) : null}{' '}
              <Button
                variant="ghost"
                onClick={() => setTarget(e)}
                aria-label={ko.cleansing.historyUndoOf(String(e.seq))}
              >
                {ko.cleansing.historyUndo}
              </Button>
            </li>
          ))}
        </ol>
      ) : null}
      <Dialog open={target !== null} title={ko.cleansing.undoTitle} onClose={() => setTarget(null)}>
        <p>{ko.cleansing.undoBody}</p>
        {target ? (
          <p>
            <span className="history-seq">{target.seq}</span>{' '}
            <strong>{remergeOpTitle(target, entries) ?? ko.cleansing.opNames[target.op] ?? target.op}</strong>{' '}
            <code>{paramsText(target.params)}</code>
          </p>
        ) : null}
        <ErrorNotice error={error} />
        <div className="dialog-actions">
          <Button onClick={() => setTarget(null)}>{ko.common.cancel}</Button>
          <Button variant="danger" busy={busy} onClick={undo}>
            {ko.cleansing.historyUndo}
          </Button>
        </div>
      </Dialog>
    </section>
  );
}
