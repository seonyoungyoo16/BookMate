import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { clampPanelWidth, maxPanelWidth, MIN_PANEL } from "../panelWidth";

const KEY_STEP = 24;

interface Props {
  /** 끄는 동안 계속 불린다. null 이면 기본 너비 */
  onResize: (width: number | null) => void;
  /** 놓거나 키를 눌러 너비가 정해졌을 때 불린다 */
  onCommit: (width: number | null) => void;
}

/** 대화와 오른쪽 패널 사이의 경계. 끌거나 방향키로 패널 너비를 바꾸고 두 번 누르면 기본 너비로 돌아간다. */
export default function PanelResizer({ onResize, onCommit }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const last = useRef<number | null>(null);
  const [dragging, setDragging] = useState(false);
  const [now, setNow] = useState(MIN_PANEL);

  // 화면 낭독기에 알릴 실제 너비. 창 크기가 바뀌어도 맞게 유지한다.
  useEffect(() => {
    const panel = ref.current?.nextElementSibling;
    if (!panel) return;
    const observer = new ResizeObserver(() => setNow(Math.round(panel.getBoundingClientRect().width)));
    observer.observe(panel);
    return () => observer.disconnect();
  }, []);

  function start(e: PointerEvent<HTMLDivElement>) {
    if (e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    last.current = null;
    setDragging(true);
  }

  function move(e: PointerEvent<HTMLDivElement>) {
    if (!dragging) return;
    last.current = clampPanelWidth(window.innerWidth - e.clientX, window.innerWidth);
    onResize(last.current);
  }

  function end() {
    if (!dragging) return;
    setDragging(false);
    if (last.current != null) onCommit(last.current);
  }

  function onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    const next =
      e.key === "ArrowLeft" ? now + KEY_STEP
      : e.key === "ArrowRight" ? now - KEY_STEP
      : e.key === "Home" ? MIN_PANEL
      : e.key === "End" ? maxPanelWidth(window.innerWidth)
      : null;
    if (next == null) return;
    e.preventDefault();
    onCommit(clampPanelWidth(next, window.innerWidth));
  }

  return (
    <div
      ref={ref}
      className={`panel-resizer${dragging ? " is-dragging" : ""}`}
      role="separator"
      aria-orientation="vertical"
      aria-label="패널 너비 조절"
      aria-valuemin={MIN_PANEL}
      aria-valuemax={maxPanelWidth(window.innerWidth)}
      aria-valuenow={now}
      tabIndex={0}
      title="끌어서 너비 조절 · 두 번 누르면 기본 너비"
      onPointerDown={start}
      onPointerMove={move}
      onPointerUp={end}
      onPointerCancel={end}
      onDoubleClick={() => onCommit(null)}
      onKeyDown={onKeyDown}
    />
  );
}
