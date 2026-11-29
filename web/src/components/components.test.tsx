import { act, fireEvent, render, screen } from '@testing-library/react';
import { useState } from 'react';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import { Badge } from './Badge';
import { Button } from './Button';
import { Dialog } from './Dialog';
import { Field } from './Field';
import { FileDrop } from './FileDrop';
import { ProgressBar } from './ProgressBar';
import { Stepper } from './Stepper';
import { ToastProvider, useToast } from './Toast';

describe('Button', () => {
  it('기본 type 은 button, busy 면 비활성', () => {
    const onClick = vi.fn();
    render(
      <>
        <Button onClick={onClick}>가</Button>
        <Button busy>나</Button>
      </>,
    );
    const a = screen.getByRole('button', { name: '가' });
    expect(a.getAttribute('type')).toBe('button');
    fireEvent.click(a);
    expect(onClick).toHaveBeenCalledTimes(1);
    const b = screen.getByRole('button', { name: '나' });
    expect(b).toHaveProperty('disabled', true);
    expect(b.getAttribute('aria-busy')).toBe('true');
  });
});

describe('Badge', () => {
  it('글자와 색 구분 클래스', () => {
    render(<Badge tone="warn">재실행 필요</Badge>);
    expect(screen.getByText('재실행 필요').className).toContain('badge-warn');
  });
});

describe('Field', () => {
  it('라벨·도움말·오류를 입력과 잇는다', () => {
    render(
      <Field label="이름" hint="도움" error="잘못">
        {(c) => <input {...c} />}
      </Field>,
    );
    const input = screen.getByLabelText('이름');
    expect(input.getAttribute('aria-invalid')).toBe('true');
    const ids = (input.getAttribute('aria-describedby') ?? '').split(' ');
    expect(ids.map((id) => document.getElementById(id)?.textContent)).toEqual(['도움', '잘못']);
    expect(screen.getByRole('alert').textContent).toBe('잘못');
  });
});

function DialogHarness() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button onClick={() => setOpen(true)}>열기</button>
      <Dialog open={open} title="제목" onClose={() => setOpen(false)}>
        <input aria-label="첫째" />
        <button>마지막</button>
      </Dialog>
    </>
  );
}

describe('Dialog', () => {
  it('열면 안쪽에 포커스, ESC 로 닫고 연 단추로 포커스를 돌려준다', () => {
    render(<DialogHarness />);
    const opener = screen.getByText('열기');
    opener.focus();
    fireEvent.click(opener);
    const dialog = screen.getByRole('dialog', { name: '제목' });
    expect(dialog.getAttribute('aria-modal')).toBe('true');
    expect(dialog.contains(document.activeElement)).toBe(true);
    fireEvent.keyDown(dialog, { key: 'Escape' });
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(document.activeElement).toBe(opener);
  });

  it('Tab 으로 포커스가 대화상자 밖으로 나가지 않는다', () => {
    render(<DialogHarness />);
    fireEvent.click(screen.getByText('열기'));
    const dialog = screen.getByRole('dialog');
    const last = screen.getByText('마지막');
    last.focus();
    fireEvent.keyDown(dialog, { key: 'Tab' });
    expect(document.activeElement).toBe(screen.getByLabelText('닫기'));
    fireEvent.keyDown(dialog, { key: 'Tab', shiftKey: true });
    expect(document.activeElement).toBe(last);
  });
});

function ToastHarness() {
  const toast = useToast();
  return (
    <>
      <button onClick={() => toast.show('저장함', 'ok')}>좋음</button>
      <button onClick={() => toast.show('실패함', 'danger')}>나쁨</button>
    </>
  );
}

describe('Toast', () => {
  it('알림을 보여 주고 시간이 지나면 사라진다, 닫기 단추', () => {
    vi.useFakeTimers();
    try {
      render(
        <ToastProvider durationMs={1000}>
          <ToastHarness />
        </ToastProvider>,
      );
      fireEvent.click(screen.getByText('좋음'));
      expect(screen.getByRole('status').textContent).toContain('저장함');
      fireEvent.click(screen.getByText('나쁨'));
      expect(screen.getByRole('alert').textContent).toContain('실패함');
      fireEvent.click(screen.getAllByLabelText('닫기')[1]!);
      expect(screen.queryByRole('alert')).toBeNull();
      act(() => vi.advanceTimersByTime(1100));
      expect(screen.queryByRole('status')).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });
});

describe('Stepper', () => {
  it('상태 배지를 보여 주고 잠긴 단계는 링크가 아니다', () => {
    render(
      <MemoryRouter initialEntries={['/a']}>
        <Stepper
          label="단계"
          items={[
            { n: 1, title: '업로드', to: '/a', status: 'done', locked: false },
            { n: 2, title: '클린징', to: '/b', status: 'stale', locked: false },
            { n: 3, title: '표본', to: '/c', status: 'not_started', locked: true },
          ]}
        />
      </MemoryRouter>,
    );
    const nav = screen.getByRole('navigation', { name: '단계' });
    const links = nav.querySelectorAll('a');
    expect(links).toHaveLength(2);
    expect(links[0]!.className).toContain('is-active');
    expect(screen.getByText('완료')).toBeTruthy();
    expect(screen.getByText('재실행 필요')).toBeTruthy();
    expect(screen.getByText('잠김').closest('[aria-disabled="true"]')).not.toBeNull();
  });
});

describe('FileDrop', () => {
  it('Enter 로 파일 고르기 창을 연다', () => {
    render(<FileDrop accept={['csv']} onFile={() => undefined} />);
    const zone = screen.getByRole('button', { name: '파일 고르기' });
    const input = screen.getByTestId('filedrop-input') as HTMLInputElement;
    const click = vi.spyOn(input, 'click');
    fireEvent.keyDown(zone, { key: 'Enter' });
    fireEvent.keyDown(zone, { key: ' ' });
    expect(click).toHaveBeenCalledTimes(2);
  });

  it('받는 형식이면 onFile, 아니면 onReject', () => {
    const onFile = vi.fn();
    const onReject = vi.fn();
    render(<FileDrop accept={['csv', 'sav']} onFile={onFile} onReject={onReject} />);
    const input = screen.getByTestId('filedrop-input');
    fireEvent.change(input, { target: { files: [new File(['x'], '<b>a</b>.SAV')] } });
    expect(onFile).toHaveBeenCalledTimes(1);
    // 파일 이름은 글자로만 (태그로 해석하지 않음)
    expect(screen.getByText('고른 파일: <b>a</b>.SAV')).toBeTruthy();
    expect(document.querySelector('b')).toBeNull();
    const zone = screen.getByRole('button', { name: '파일 고르기' });
    fireEvent.drop(zone, { dataTransfer: { files: [new File(['x'], 'a.txt')] } });
    expect(onReject).toHaveBeenCalledWith('받을 수 없는 파일 형식입니다 (.xlsx, .csv, .sav 만).');
    expect(onFile).toHaveBeenCalledTimes(1);
  });

  it('비활성이면 키보드로 열리지 않는다', () => {
    render(<FileDrop accept={['csv']} onFile={() => undefined} disabled />);
    const zone = screen.getByRole('button', { name: '파일 고르기' });
    expect(zone.getAttribute('tabindex')).toBe('-1');
    const input = screen.getByTestId('filedrop-input') as HTMLInputElement;
    const click = vi.spyOn(input, 'click');
    fireEvent.keyDown(zone, { key: 'Enter' });
    expect(click).not.toHaveBeenCalled();
  });
});

describe('ProgressBar', () => {
  it('progressbar 역할과 값', () => {
    render(<ProgressBar value={33} label="전체 진행" text="3 / 9" />);
    const bar = screen.getByRole('progressbar', { name: '전체 진행' });
    expect(bar.getAttribute('aria-valuenow')).toBe('33');
    expect(bar.getAttribute('aria-valuetext')).toBe('3 / 9');
  });
});
