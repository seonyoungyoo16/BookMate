// 오른쪽 패널을 접은 상태를 기억하고, 저장소가 막혀 있어도 화면이 멈추지 않는지 확인한다.
import assert from "node:assert/strict";
import test from "node:test";
import { readPanelFolded, savePanelFolded } from "../src/panelFold.ts";

function memoryStore() {
  const map = new Map();
  return {
    getItem: (key) => map.get(key) ?? null,
    setItem: (key, value) => void map.set(key, value),
    removeItem: (key) => void map.delete(key),
  };
}

test("처음에는 펼쳐져 있고, 접거나 펼친 상태를 기억한다", () => {
  const store = memoryStore();
  assert.equal(readPanelFolded(() => store), false);
  savePanelFolded(true, () => store);
  assert.equal(readPanelFolded(() => store), true);
  savePanelFolded(false, () => store);
  assert.equal(readPanelFolded(() => store), false);
});

test("저장소를 쓸 수 없으면 펼친 상태로 두고 오류를 내지 않는다", () => {
  const blocked = () => {
    throw new Error("SecurityError");
  };
  assert.equal(readPanelFolded(blocked), false);
  assert.doesNotThrow(() => savePanelFolded(true, blocked));
});
