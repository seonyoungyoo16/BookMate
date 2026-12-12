/**
 * 시작 색인과 "새 책 색인"이 겹치지 않는지 확인한다. 검색 엔진은 가짜로 바꿔 끼운다.
 * /corpus 가 있는 autorag 이미지 안에서만 돌린다 (저장소 루트, PowerShell):
 * docker run --rm --network none -v "${PWD}/autorag:/src:ro" bookmate-autorag sh -c "cp /src/server.ts /src/server.test.ts /app/ && bun test ./server.test.ts"
 */
import { expect, mock, test } from "bun:test";

let active = 0;
let calls = 0;
const releases: (() => void)[] = [];

class FakeAgent {
	/** 실제 MinSync처럼 색인이 도는 중에 또 시작하면 실패한다. */
	async refresh() {
		calls++;
		if (active > 0) throw new Error("another sync is in progress");
		active++;
		await new Promise<void>((resolve) => releases.push(resolve));
		active--;
	}
}

mock.module("@autorag/librarian", () => ({
	AutoRAGAgent: FakeAgent,
	buildAgentOptions: () => ({ jev: {} }),
	resolveConfig: () => ({}),
}));
mock.module("@autorag/librarian/core", () => ({ resolveAgentModel: async () => ({ model: {} }) }));

const health = async () => (await fetch("http://localhost:8787/health")).json();
const settle = () => Bun.sleep(300);

test("시작 색인 중에 새 책 색인을 눌러도 차례로 돈다", async () => {
	await import("./server.ts");
	expect((await fetch("http://localhost:8787/refresh", { method: "POST" })).status).toBe(200);
	await settle();

	// 시작 색인이 끝나기 전에는 다음 색인을 시작하지 않는다.
	expect(calls).toBe(1);
	expect(await health()).toMatchObject({ ready: false, indexError: "" });

	releases.shift()?.();
	await settle();
	expect(calls).toBe(2);

	releases.shift()?.();
	await settle();
	expect(await health()).toMatchObject({ ready: true, indexError: "" });
});
