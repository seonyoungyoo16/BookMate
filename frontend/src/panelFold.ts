const KEY = "bookmate.panelFolded";

type Store = Pick<Storage, "getItem" | "setItem" | "removeItem">;

/** 오른쪽 패널을 접어 두었는지. 저장소를 쓸 수 없는 브라우저에서는 펼친 상태로 시작한다. */
export function readPanelFolded(store: () => Store = () => localStorage): boolean {
  try {
    return store().getItem(KEY) === "1";
  } catch {
    return false;
  }
}

/** 다음에 열 때를 위해 접은 상태를 남긴다. 남기지 못해도 지금 접고 펴는 동작은 그대로다. */
export function savePanelFolded(folded: boolean, store: () => Store = () => localStorage): void {
  try {
    if (folded) store().setItem(KEY, "1");
    else store().removeItem(KEY);
  } catch {
    // 저장소가 막혀 있으면 이번 화면에서만 유지한다.
  }
}
