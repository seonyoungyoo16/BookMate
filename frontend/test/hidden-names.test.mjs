/** 이름이 밝혀지기 전의 장에서는 화면에 호칭만 나오는지 확인한다. `npm test` */
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";
import { createServer } from "vite";

const root = fileURLToPath(new URL("..", import.meta.url));
const read = (path) => readFileSync(new URL(path, import.meta.url), "utf8");
const BOOKS = ["white-nights", "notes-from-underground"];

let server, graph, content;
before(async () => {
  server = await createServer({ root, logLevel: "error", server: { middlewareMode: true, hmr: false }, appType: "custom" });
  graph = await server.ssrLoadModule("/src/graph.ts");
  content = await server.ssrLoadModule("/src/content.ts");
});
after(() => server.close());

/** 뒤에서 본명이 밝혀지는 인물과, 그 장 번호 */
function hidden(bookId) {
  return JSON.parse(read(`../src/data/${bookId}-graph.json`))
    .characters.filter((c) => c.names.length > 1)
    .map((c) => ({ id: c.id, early: c.names[0].label, real: c.names.at(-1).label, nameEn: c.nameEn, reveal: c.names.at(-1).from[0] }));
}
const chaptersOf = (bookId) => JSON.parse(read(`../../corpus/${bookId}/book.json`)).chapters.map((c) => c.id);

test("첫째 밤의 추천 질문과 관계도에는 호칭만 나온다", () => {
  const view = graph.graphUntil("white-nights", 1);
  const questions = content.suggestionsFor("white-nights", (id) => view.byId[id]?.name).map((s) => s.question);
  assert.ok(questions.includes("운하의 아가씨를 처음 만났을 때 어떤 마음이었나요?"));
  const shown = [...questions, ...view.people.flatMap((p) => [p.name, p.nameEn])];
  assert.doesNotMatch(shown.join("\n"), /나스텐카|Nastenka/);
  assert.equal(view.byId.nastenka.nameEn, "");
});

test("이름이 밝혀진 장부터는 본명이 나온다", () => {
  const view = graph.graphUntil("white-nights", 2);
  assert.equal(view.byId.nastenka.name, "나스텐카");
  assert.equal(view.byId.nastenka.nameEn, "Nastenka");
  const questions = content.suggestionsFor("white-nights", (id) => view.byId[id]?.name).map((s) => s.question);
  assert.ok(questions.includes("나스텐카를 처음 만났을 때 어떤 마음이었나요?"));
  assert.equal(graph.graphUntil("notes-from-underground", 17).byId.liza.nameEn, "Liza");
});

test("두 책 모두 공개 전 장의 관계도·추천 질문·원문·관계 카드에 본명이 없다", () => {
  for (const bookId of BOOKS) {
    for (const person of hidden(bookId)) {
      const real = new RegExp(`${person.real}|\\b${person.nameEn}\\b`);
      for (const chapter of chaptersOf(bookId).filter((id) => id < person.reveal)) {
        const view = graph.graphUntil(bookId, chapter);
        const shown = view.people.flatMap((p) => [p.name, p.nameEn, ...p.partners.map((x) => x.latest)]);
        shown.push(...view.relations.map((r) => r.label));
        shown.push(...content.suggestionsFor(bookId, (id) => view.byId[id]?.name).map((s) => s.question));
        assert.doesNotMatch(shown.join("\n"), real, `${bookId} ${chapter}장 화면`);
        for (const file of ["text.md", "relations.md"]) {
          const url = new URL(`../../corpus/${bookId}/ch${String(chapter).padStart(2, "0")}/${file}`, import.meta.url);
          if (existsSync(url)) assert.doesNotMatch(readFileSync(url, "utf8"), real, `${bookId} ${chapter}장 ${file}`);
        }
      }
    }
  }
});
