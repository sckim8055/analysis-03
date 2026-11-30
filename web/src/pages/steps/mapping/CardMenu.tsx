// F7: 변수 카드의 "⋯" 메뉴 (키보드로 카드를 다른 열로 옮기기·삭제). ↑↓·Home·End 로 움직이고 Enter·Space 로 고르며,
// Esc 로 닫으면 메뉴 단추로 포커스가 돌아간다 (MoveMenu 와 같은 방식).
import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react';
import { ko } from '../../../i18n/ko';
import './card-menu.css';

export interface CardMenuItem {
  id: string;
  label: string;
  danger?: boolean;
}

export function CardMenu({
  label,
  items,
  onPick,
}: {
  /** 메뉴 단추의 접근성 이름 (예: "X 변수 메뉴") */
  label: string;
  items: CardMenuItem[];
  onPick: (id: string) => void;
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
      setActive((a) => (a + 1) % items.length);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActive((a) => (a - 1 + items.length) % items.length);
    } else if (e.key === 'Home') {
      e.preventDefault();
      setActive(0);
    } else if (e.key === 'End') {
      e.preventDefault();
      setActive(items.length - 1);
    } else if (e.key === 'Escape') {
      e.preventDefault();
      close();
    } else if (e.key === 'Tab') {
      setOpen(false);
    }
  }

  return (
    <div className="card-menu">
      <button
        type="button"
        className="btn btn-ghost card-menu-button"
        ref={buttonRef}
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        onClick={() => {
          setActive(0);
          setOpen((o) => !o);
        }}
      >
        {ko.mappingF7.menuGlyph}
      </button>
      {open ? (
        <div id={menuId} role="menu" aria-label={label} className="card-menu-list" onKeyDown={onKeyDown}>
          {items.map((t, i) => (
            <button
              key={t.id}
              type="button"
              role="menuitem"
              className={t.danger ? 'is-danger' : undefined}
              tabIndex={i === active ? 0 : -1}
              ref={(el) => {
                itemRefs.current[i] = el;
              }}
              onClick={() => {
                onPick(t.id);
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
