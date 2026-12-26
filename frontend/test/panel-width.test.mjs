// 오른쪽 패널 너비가 읽을 수 있는 범위를 벗어나지 않고, 정한 너비를 기억하는지 확인한다.
import assert from "node:assert/strict";
import test from "node:test";
import { clampPanelWidth, maxPanelWidth, MIN_PANEL, readPanelWidth, savePanelWidth } from "../src/panelWidth.ts";

function memoryStore(initial) {
  const map = new Map(initial == null ? [] : [["bookmate.panelWidth", initial]]);
  return {
    getItem: (key) => map.get(key) ?? null,
    setItem: (key, value) => void map.set(key, value),
    removeItem: (key) => void map.delete(key),
  };
}

test("너무 좁거나 대화를 가릴 만큼 넓어지지 않는다", () => {
  assert.equal(clampPanelWidth(100, 1920), MIN_PANEL);
  assert.equal(clampPanelWidth(700.4, 1920), 700);
  assert.equal(clampPanelWidth(5000, 1920), 1140);
  assert.equal(clampPanelWidth(5000, 1280), 500);
  assert.equal(maxPanelWidth(800), MIN_PANEL);
});

test("정한 너비를 기억하고, 되돌리면 기본 너비가 된다", () => {
  const store = memoryStore();
  assert.equal(readPanelWidth(() => store), null);
  savePanelWidth(560, () => store);
  assert.equal(readPanelWidth(() => store), 560);
  savePanelWidth(null, () => store);
  assert.equal(readPanelWidth(() => store), null);
});

test("잘못된 값이나 막힌 저장소는 기본 너비로 본다", () => {
  for (const bad of ["", "abc", "-50", "10", "Infinity"]) assert.equal(readPanelWidth(() => memoryStore(bad)), null, bad);
  const blocked = () => {
    throw new Error("SecurityError");
  };
  assert.equal(readPanelWidth(blocked), null);
  assert.doesNotThrow(() => savePanelWidth(560, blocked));
});
