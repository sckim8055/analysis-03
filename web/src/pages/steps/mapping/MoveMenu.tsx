import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react';
import { ko } from '../../../i18n/ko';
import { formatCount } from '../../../lib/counts';

export interface MoveTarget {
  id: string;
  label: string;
}

/**
 * 끌어 놓기 대신 쓰는 키보드 경로: 문항을 고른 뒤 "이동" 메뉴에서 옮길 곳을 고른다.
 * 메뉴 안에서 ↑↓ 로 움직이고 Enter·Space 로 고르며, Esc 로 닫으면 메뉴 단추로 포커스가 돌아간다.
 */
export function MoveMenu({
  count,
  targets,
  onMove,
}: {
  count: number;
  targets: MoveTarget[];
  onMove: (targetId: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const menuId = useId();
  const buttonRef = useRef<HTMLButtonElement>(null);
  const itemRefs = useRef<(HTMLButtonElement | null)[]>([]);

  useEffect(() => {
    if (open) itemRefs.current[active]?.focus();
  }, [open, active]);

  function close() {
    setOpen(false);
    buttonRef.current?.focus();
  }

  function onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActive((a) => (a + 1) % targets.length);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActive((a) => (a - 1 + targets.length) % targets.length);
    } else if (e.key === 'Home') {
      e.preventDefault();
      setActive(0);
    } else if (e.key === 'End') {
      e.preventDefault();
      setActive(targets.length - 1);
    } else if (e.key === 'Escape') {
      e.preventDefault();
      close();
    } else if (e.key === 'Tab') {
      setOpen(false);
    }
  }

  return (
    <div className="move-menu">
      <button
        type="button"
        className="btn btn-secondary"
        ref={buttonRef}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        disabled={count === 0 || targets.length === 0}
        onClick={() => {
          setActive(0);
          setOpen((o) => !o);
        }}
      >
        {ko.mapping.moveButton(formatCount(count))}
      </button>
      {open ? (
        <div
          id={menuId}
          role="menu"
          aria-label={ko.mapping.moveMenuLabel}
          className="move-menu-list"
          onKeyDown={onKeyDown}
        >
          {targets.map((t, i) => (
            <button
              key={t.id}
              type="button"
              role="menuitem"
              tabIndex={i === active ? 0 : -1}
              ref={(el) => {
                itemRefs.current[i] = el;
              }}
              onClick={() => {
                onMove(t.id);
                close();
              }}
            >
              {t.label}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
