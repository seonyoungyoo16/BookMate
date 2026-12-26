const KEY = "bookmate.panelWidth";

/** 패널이 이보다 좁으면 근거 문장을 읽기 어렵다. */
export const MIN_PANEL = 320;
/** 왼쪽 목록(300px)과 대화가 읽힐 만큼(480px)은 남긴다. styles.css 의 열 너비와 같은 값이다. */
const KEEP_LEFT = 300 + 480;

type Store = Pick<Storage, "getItem" | "setItem" | "removeItem">;

export function maxPanelWidth(viewport: number): number {
  return Math.max(MIN_PANEL, viewport - KEEP_LEFT);
}

export function clampPanelWidth(width: number, viewport: number): number {
  return Math.round(Math.min(maxPanelWidth(viewport), Math.max(MIN_PANEL, width)));
}

/** 정해 둔 패널 너비. 없거나 읽을 수 없으면 null(기본 비율). */
export function readPanelWidth(store: () => Store = () => localStorage): number | null {
  try {
    const width = Number(store().getItem(KEY));
    return Number.isFinite(width) && width >= MIN_PANEL ? width : null;
  } catch {
    return null;
  }
}

/** null 이면 기본 너비로 되돌린다. */
export function savePanelWidth(width: number | null, store: () => Store = () => localStorage): void {
  try {
    if (width == null) store().removeItem(KEY);
    else store().setItem(KEY, String(width));
  } catch {
    // 저장소가 막혀 있으면 이번 화면에서만 유지한다.
  }
}
