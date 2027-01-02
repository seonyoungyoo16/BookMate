/**
 * 시작 색인과 "새 책 색인"이 겹치지 않는지, 빠른 검색이 범위를 지키며 순위를 합치는지 확인한다. 검색 엔진은 가짜로 바꿔 끼운다.
 * /corpus 가 있는 autorag 이미지 안에서만 돌린다 (저장소 루트, PowerShell):
 * docker run --rm --network none -v "${PWD}/autorag:/src:ro" bookmate-autorag sh -c "cp /src/server.ts /src/server.test.ts /app/ && bun test ./server.test.ts"
 */
import { expect, mock, test } from "bun:test";

let active = 0;
let calls = 0;
const releases: (() => void)[] = [];

interface Options {
	scope: string;
	topK: number;
}
const asked: { query: string; options: Options }[] = [];
/** 검색어마다 엔진이 돌려줄 글. 색인에는 같은 장이 묶음마다 복사돼 있다. */
let answers: Record<string, { chapter: string; text: string; set?: string }[]> = {};

class FakeAgent {
	async retrieve(query: string, options: Options) {
		asked.push({ query, options });
		return (answers[query] ?? []).map((hit) => ({
			source: `${hit.set ?? options.scope}/${hit.chapter}.md`,
			content: hit.text,
		}));
	}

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

const search = async (body: Record<string, unknown>) => {
	const response = await fetch("http://localhost:8787/search", {
		method: "POST",
		body: JSON.stringify({ bookId: "white-nights", chapters: [1, 2], ...body }),
	});
	return (await response.json()) as { results: { chapter: number; excerpt: string }[] };
};
const many = (name: string, count: number) => Array.from({ length: count }, (_, i) => ({ chapter: "ch01", text: `${name}${i + 1}` }));

test("복사본에 밀리지 않게 깊이 뽑고, 한 검색어에서 20개까지만 쓴다", async () => {
	answers = { q: many("글", 30) };
	asked.length = 0;
	const { results } = await search({ queries: ["q"] });
	const config = JSON.parse(await Bun.file(`${process.env.AUTORAG_HOME ?? "/workspace/home"}/config.json`).text());
	// 엔진이 실제로 뽑는 수: min(topK × 5, minSyncScopedQueryTopK)
	expect(Math.min(asked[0].options.topK * 5, config.limits.minSyncScopedQueryTopK)).toBeGreaterThanOrEqual(50_000);
	expect(asked[0].options.scope).toEndWith("/white-nights/s-1-2");
	expect(results.map((hit) => hit.excerpt)).toEqual(["글1", "글2", "글3", "글4", "글5", "글6"]);
});

test("한 검색어의 1등이, 두 검색어에서 어중간하게 겹친 글에 밀리지 않는다", async () => {
	const shared = many("겹침", 8);
	answers = { a: [...many("가", 10), ...shared], b: [{ chapter: "ch02", text: "정답" }, ...many("나", 9), ...shared] };
	const { results } = await search({ queries: ["a", "b"] });
	expect(results.slice(0, 2).map((hit) => hit.excerpt).sort()).toEqual(["가1", "정답"]);
});

test("비중이 큰 검색어의 순위를 먼저 따른다", async () => {
	answers = { a: many("가", 3), b: many("나", 3) };
	const { results } = await search({ queries: ["a", "b"], weights: [1, 2] });
	expect(results[0].excerpt).toBe("나1");
});

test("고르지 않은 장과 다른 묶음의 글은 순위가 높아도 버린다", async () => {
	answers = {
		q: [
			{ chapter: "ch03", text: "3장" },
			{ chapter: "ch02", text: "다른 묶음", set: "/workspace/sets/white-nights/s-1-2-3" },
			{ chapter: "ch02", text: "2장" },
			{ chapter: "rel-ch01", text: "관계 카드" },
		],
	};
	const { results } = await search({ queries: ["q"] });
	expect(results.map((hit) => hit.excerpt)).toEqual(["2장", "관계 카드"]);
});
