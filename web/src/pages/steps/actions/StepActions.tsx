// F11 (3): 모든 단계 화면의 같은 "단계 이동" 막대 (내용 영역 위에 붙어 스크롤해도 보임).
// - 왼쪽: 단계 제목 + 저장하지 않은 변경 표시. 오른쪽: ← 이전, 저장(명시적 저장이 있는 단계만; 바뀐 것이 없으면 꺼짐),
//   다음 단계 →(바뀐 것이 있으면 먼저 저장하고 이동; 다음 단계가 잠겼거나 이 단계가 막으면 이유 풍선과 함께 꺼짐).
// - 단계 화면은 useStepActions({dirty, save, …}) 로 지금 상태와 저장 함수만 알린다 (아래쪽 단추와 같은 처리 함수 —
//   논리를 두 벌 두지 않음). 저장 함수는 성공하면 true.
// - 단축키: Ctrl(⌘)+S 저장, Alt+→ / Alt+← 다음·이전 단계 (글자 입력 중에는 화살표를 쓰지 않음, 대화상자가 열려 있으면 안 씀).
// - 저장하지 않은 변경이 있는 채로 이 작업 공간의 다른 주소(왼쪽 단계 목록·이전 단추 등)로 가면 한 번 묻는다:
//   저장하고 이동 / 버리고 이동 / 취소.
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { Button } from '../../../components/Button';
import { Dialog } from '../../../components/Dialog';
import { useToast } from '../../../components/Toast';
import { ko } from '../../../i18n/ko';
import { STEP_COUNT } from '../../../lib/steps';
import { stepPath } from '../../../routes';
import { useWorkspace } from '../../../state/WorkspaceContext';
import { isTypingTarget } from '../model/util';
import './stepActions.css';

const t = ko.f11.actions;

export interface StepActionSpec {
  /** 저장하지 않은 변경이 있는지 */
  dirty: boolean;
  /** 명시적 저장이 있는 단계의 저장 (아래쪽 저장 단추와 같은 함수). 성공하면 true. */
  save?: () => Promise<boolean>;
  /** 저장 중 */
  saving?: boolean;
  /** 저장할 수 없는 이유 (있으면 저장 단추가 꺼지고, 다음 단계로 가기 전 저장도 하지 않음) */
  saveBlocked?: string | null;
  /** 이 단계의 요구 사항 때문에 다음 단계로 갈 수 없는 이유 */
  nextBlocked?: string | null;
}

interface Shown {
  dirty: boolean;
  hasSave: boolean;
  saving: boolean;
  saveBlocked: string | null;
  nextBlocked: string | null;
}

const NONE: Shown = { dirty: false, hasSave: false, saving: false, saveBlocked: null, nextBlocked: null };

interface Controller {
  shown: Shown;
  /** 지금 단계 저장 (저장할 것이 없으면 true) */
  save: () => Promise<boolean>;
  /** 바뀐 것이 있으면 묻고 이동 */
  requestLeave: (to: string) => void;
  /** 바뀐 것이 있으면 저장한 뒤 이동 (저장 실패면 머묾) */
  saveAndGo: (to: string) => Promise<void>;
  leaveOpen: boolean;
}

interface Registry {
  /** 최신 상태·저장 함수 (렌더 중에 덮어씀: 단축키·이동이 늘 최신 저장 함수를 부르게) */
  current: (owner: object, spec: StepActionSpec) => void;
  /** 막대에 보일 값 (효과에서) */
  publish: (owner: object, spec: StepActionSpec) => void;
  /** 화면이 사라질 때 (그 화면이 마지막으로 알린 것일 때만 지움 — 다음 화면이 먼저 알렸을 수 있음) */
  clear: (owner: object) => void;
}

const RegisterCtx = createContext<Registry | null>(null);
const ControllerCtx = createContext<Controller | null>(null);

function sameShown(a: Shown, b: Shown): boolean {
  return (
    a.dirty === b.dirty &&
    a.hasSave === b.hasSave &&
    a.saving === b.saving &&
    a.saveBlocked === b.saveBlocked &&
    a.nextBlocked === b.nextBlocked
  );
}

/** 단계 화면이 지금 상태를 막대에 알린다 (렌더마다 최신 값; 화면이 사라지면 지움). */
export function useStepActions(spec: StepActionSpec): void {
  const reg = useContext(RegisterCtx);
  const [owner] = useState(() => ({}));
  reg?.current(owner, spec);
  useEffect(() => {
    reg?.publish(owner, spec);
  });
  useEffect(() => () => reg?.clear(owner), [reg, owner]);
}

/** 작업 공간 하나에 하나: 단계 화면의 상태, 떠날 때 묻는 대화상자, 작업 공간 안 링크 가로채기. */
export function StepActionsProvider({ children }: { children: ReactNode }) {
  const navigate = useNavigate();
  const location = useLocation();
  const toast = useToast();
  const spec = useRef<StepActionSpec | null>(null);
  const [shown, setShown] = useState<Shown>(NONE);
  const [leaveTo, setLeaveTo] = useState<string | null>(null);
  const [leaving, setLeaving] = useState(false);

  const owner = useRef<object | null>(null);
  const registry = useMemo<Registry>(() => {
    const show = (s: StepActionSpec | null) => {
      const next: Shown =
        s === null
          ? NONE
          : {
              dirty: s.dirty,
              hasSave: s.save !== undefined,
              saving: s.saving ?? false,
              saveBlocked: s.saveBlocked ?? null,
              nextBlocked: s.nextBlocked ?? null,
            };
      setShown((prev) => (sameShown(prev, next) ? prev : next));
    };
    return {
      current: (who, s) => {
        owner.current = who;
        spec.current = s;
      },
      publish: (who, s) => {
        if (owner.current === who) show(s);
      },
      clear: (who) => {
        if (owner.current !== who) return;
        owner.current = null;
        spec.current = null;
        show(null);
      },
    };
  }, []);

  const save = useCallback(async () => {
    const s = spec.current;
    if (!s?.save || !s.dirty) return true;
    if (s.saveBlocked) return false;
    try {
      return await s.save();
    } catch {
      return false;
    }
  }, []);

  const saveAndGo = useCallback(
    async (to: string) => {
      if (spec.current?.dirty && spec.current.save) {
        const ok = await save();
        if (!ok) {
          toast.show(t.saveFailed, 'danger');
          return;
        }
      }
      navigate(to);
    },
    [navigate, save, toast],
  );

  const requestLeave = useCallback(
    (to: string) => {
      if (spec.current?.dirty) setLeaveTo(to);
      else navigate(to);
    },
    [navigate],
  );

  // 작업 공간 안의 링크(왼쪽 단계 목록 등)를 누를 때: 바뀐 것이 있으면 이동을 멈추고 묻는다
  const here = location.pathname;
  useEffect(() => {
    function onClick(e: MouseEvent) {
      if (!spec.current?.dirty || e.defaultPrevented || e.button !== 0) return;
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const a = e.target instanceof Element ? e.target.closest('a[href]') : null;
      if (!(a instanceof HTMLAnchorElement) || a.target === '_blank' || a.hasAttribute('download')) return;
      if (!a.closest('.workspace')) return;
      const href = a.getAttribute('href') ?? '';
      if (!href.startsWith('/') || href === here) return;
      e.preventDefault();
      e.stopPropagation();
      setLeaveTo(href);
    }
    document.addEventListener('click', onClick, true);
    return () => document.removeEventListener('click', onClick, true);
  }, [here]);

  const controller = useMemo<Controller>(
    () => ({ shown, save, requestLeave, saveAndGo, leaveOpen: leaveTo !== null }),
    [shown, save, requestLeave, saveAndGo, leaveTo],
  );

  async function leaveWithSave() {
    if (leaveTo === null) return;
    setLeaving(true);
    const ok = await save();
    setLeaving(false);
    const to = leaveTo;
    setLeaveTo(null);
    if (ok) navigate(to);
    else toast.show(t.saveFailed, 'danger');
  }

  function leaveWithoutSave() {
    if (leaveTo === null) return;
    const to = leaveTo;
    setLeaveTo(null);
    spec.current = null; // 버린 변경 — 이동하는 동안 다시 묻지 않음
    navigate(to);
  }

  return (
    <RegisterCtx.Provider value={registry}>
      <ControllerCtx.Provider value={controller}>
        {children}
        <Dialog
          open={leaveTo !== null}
          title={t.leaveTitle}
          onClose={() => setLeaveTo(null)}
          footer={
            <>
              {shown.hasSave && !shown.saveBlocked ? (
                <Button variant="primary" busy={leaving} onClick={() => void leaveWithSave()}>
                  {t.saveAndGo}
                </Button>
              ) : null}
              <Button variant="danger" disabled={leaving} onClick={leaveWithoutSave}>
                {t.discardAndGo}
              </Button>
              <Button disabled={leaving} onClick={() => setLeaveTo(null)}>
                {t.cancel}
              </Button>
            </>
          }
        >
          <p>{t.leaveBody}</p>
          {shown.saveBlocked ? <p className="muted">{shown.saveBlocked}</p> : null}
        </Dialog>
      </ControllerCtx.Provider>
    </RegisterCtx.Provider>
  );
}

/** 꺼진 단추 + 이유 풍선 (꺼진 단추도 키보드로 닿아 이유를 읽을 수 있게 aria-disabled). */
function ReasonButton({
  label,
  reason,
  variant,
  onClick,
  testId,
  shortcut,
}: {
  shortcut: string;
  label: string;
  reason: string | null;
  variant: 'primary' | 'secondary';
  onClick: () => void;
  testId: string;
}) {
  const id = useId();
  if (reason === null) {
    return (
      <Button variant={variant} onClick={onClick} data-testid={testId} aria-keyshortcuts={shortcut}>
        {label}
      </Button>
    );
  }
  return (
    <span className="sab-tip-wrap">
      <Button
        variant={variant}
        aria-disabled="true"
        aria-describedby={id}
        className="is-disabled"
        data-testid={testId}
        aria-keyshortcuts={shortcut}
        onClick={(e) => e.preventDefault()}
      >
        {label}
      </Button>
      <span role="tooltip" id={id} className="sab-tip">
        {reason}
      </span>
    </span>
  );
}

/** 단계 화면 위의 막대 (StepGate 가 그림). */
export function StepActionBar({ n }: { n: number }) {
  const ctl = useContext(ControllerCtx);
  const { project, steps } = useWorkspace();
  const name = ko.steps.names[n - 1] ?? '';
  const shown = ctl?.shown ?? NONE;
  const nextState = steps[n];
  const nextReason =
    n >= STEP_COUNT ? t.last : nextState?.locked ? t.nextLocked(ko.steps.names[n] ?? '') : shown.nextBlocked;
  const prevTo = n > 1 ? stepPath(project.id, n - 1) : null;
  const nextTo = n < STEP_COUNT ? stepPath(project.id, n + 1) : null;

  const goNext = useCallback(() => {
    if (!ctl || nextTo === null || nextReason !== null) return;
    void ctl.saveAndGo(nextTo);
  }, [ctl, nextTo, nextReason]);
  const goPrev = useCallback(() => {
    if (!ctl || prevTo === null) return;
    ctl.requestLeave(prevTo);
  }, [ctl, prevTo]);
  const doSave = useCallback(() => {
    if (!ctl) return;
    void ctl.save();
  }, [ctl]);

  // 단축키: 창에 한 번만 달고, 최신 상태는 ref 로 읽는다 (상태가 바뀔 때마다 다시 달지 않음)
  const latest = useRef({ shown, leaveOpen: ctl?.leaveOpen ?? false, doSave, goNext, goPrev });
  latest.current = { shown, leaveOpen: ctl?.leaveOpen ?? false, doSave, goNext, goPrev };
  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      const cur = latest.current;
      if (cur.leaveOpen || document.querySelector('.dialog-overlay')) return;
      if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === 's') {
        e.preventDefault(); // 브라우저의 "페이지 저장" 대신
        const sh = cur.shown;
        if (sh.hasSave && sh.dirty && !sh.saveBlocked && !sh.saving) cur.doSave();
        return;
      }
      if (!e.altKey || e.ctrlKey || e.metaKey || isTypingTarget(e.target)) return;
      if (e.key === 'ArrowRight') {
        e.preventDefault();
        cur.goNext();
      } else if (e.key === 'ArrowLeft') {
        e.preventDefault();
        cur.goPrev();
      }
    }
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  if (!ctl) return null;
  return (
    <div className="step-action-bar" role="region" aria-label={t.bar} data-testid="step-action-bar">
      <div className="sab-left">
        <strong className="sab-title">{t.title(String(n), name)}</strong>
        {shown.dirty ? (
          <span className="sab-dirty" role="status" data-testid="sab-dirty">
            <span aria-hidden="true">● </span>
            {t.unsaved}
          </span>
        ) : null}
        <span className="visually-hidden">{t.shortcuts}</span>
      </div>
      <div className="sab-right">
        {prevTo !== null ? (
          <Button onClick={goPrev} aria-keyshortcuts="Alt+ArrowLeft">
            {t.prev}
          </Button>
        ) : null}
        {shown.hasSave ? (
          <Button
            onClick={doSave}
            busy={shown.saving}
            disabled={!shown.dirty || shown.saveBlocked !== null}
            title={shown.saveBlocked ?? (shown.dirty ? undefined : t.saveNothing)}
            aria-keyshortcuts="Control+S"
          >
            {t.save}
          </Button>
        ) : null}
        {nextTo !== null ? (
          <ReasonButton
            label={t.next}
            reason={nextReason}
            variant="primary"
            onClick={goNext}
            testId="sab-next"
            shortcut="Alt+ArrowRight"
          />
        ) : null}
      </div>
    </div>
  );
}
