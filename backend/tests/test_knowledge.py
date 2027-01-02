"""문단별 "아는 인물" 표 테스트: 자료 검증, 인물별 거르기, 잘린 발췌, 대화 API 연결."""
import json
from pathlib import Path

import pytest

from app.domains.chat import router as chat_router
from app.domains.chat import service
from app.domains.chat.adapters.knowledge import KNOWLEDGE_FILES, CombinedPerspectives, load_knowledge
from app.domains.chat.adapters.ontology import PARAGRAPH, OntologyError, load_perspectives
from app.main import app
from tests.test_chat import ask, ctx  # noqa: F401  (ctx 는 fixture)

CORPUS = Path(__file__).resolve().parents[2] / "corpus"
BOOKS = [json.loads((CORPUS / name / "book.json").read_text(encoding="utf-8")) for name in ("white-nights", "notes-from-underground")]
TEXT = {
    pid: text
    for path in sorted(CORPUS.glob("*/ch*/text.md"))
    for pid, text in PARAGRAPH.findall(path.read_text(encoding="utf-8"))
}
PREFIX = {"white-nights": "WN", "notes-from-underground": "NU"}
WHITE_NIGHTS, UNDERGROUND = KNOWLEDGE_FILES
TITLE = "files/sets/white-nights/s-1-2/ch02.md.md > White Nights - Second Night (chapter 2)\n"
CONFESSION = "My heart beat so violently that my head ached"  # 106: 떠나기 전날 밤


@pytest.fixture(scope="module")
def knowledge():
    return CombinedPerspectives([load_knowledge(str(CORPUS), file) for file in KNOWLEDGE_FILES])


def who_knows(knowledge, number, chapter=2, book="white-nights"):
    pid = f"{PREFIX[book]}-{chapter:02d}-{number:03d}"
    people = next(item["characters"] for item in BOOKS if item["id"] == book)
    found = {person["id"]: knowledge.context(book, person["id"], [chapter], {}) for person in people}
    return {who for who, item in found.items() if item is None or pid not in item.unseen_paragraph_ids}


# ---- 자료 ----


@pytest.mark.parametrize(
    ("number", "expected"),
    [
        (7, {"dreamer", "nastenka"}),  # 벤치에서 나눈 대화
        (66, {"dreamer", "nastenka", "grandmother", "fekla"}),  # 핀과 페클라
        (76, {"dreamer", "nastenka", "grandmother", "new-lodger", "fekla"}),  # 페클라가 전한 책
        (92, {"dreamer", "nastenka", "new-lodger"}),  # 둘이 극장에 가자는 말은 할머니 몰래 했다
        (101, {"dreamer", "nastenka", "grandmother", "new-lodger"}),  # 셋이 간 오페라
        (106, {"dreamer", "nastenka", "new-lodger"}),  # 떠나기 전날 밤
        (134, {"dreamer", "nastenka"}),  # 편지
        (146, {"dreamer"}),  # 혼자 남은 몽상가
    ],
)
def test_who_knows_each_event(knowledge, number, expected):
    assert who_knows(knowledge, number) == expected


@pytest.mark.parametrize(
    ("chapter", "number", "expected"),
    [
        (3, 11, {"dreamer", "nastenka"}),  # 셋째 밤의 벤치
        (3, 14, {"dreamer"}),  # 말하지 않은 슬픔
        (4, 30, {"dreamer", "nastenka"}),  # 고백
        (4, 60, {"dreamer", "nastenka"}),  # 할머니 말이 인용되지만 할머니 몰래 세운 계획이다
        (4, 89, {"dreamer", "nastenka"}),  # 귓속말
        (4, 91, {"dreamer", "nastenka", "new-lodger"}),  # 다시 만난 거리
        (5, 2, {"dreamer", "matrona"}),  # 편지를 전한 마트로나
        (5, 13, {"dreamer", "nastenka"}),  # 편지 내용
        (5, 23, {"dreamer"}),
    ],
)
def test_who_knows_the_later_nights(knowledge, chapter, number, expected):
    assert who_knows(knowledge, number, chapter) == expected


@pytest.mark.parametrize(
    ("chapter", "number", "expected"),
    [
        (1, 1, {"underground-man"}),
        (14, 4, {"underground-man", "simonov"}),  # 즈베르코프가 없는 자리의 송별회 의논
        (15, 11, {"underground-man", "zverkov"}),  # 시모노프가 자리를 비운 사이
        (15, 59, {"underground-man", "simonov", "zverkov"}),  # 건배사
        (15, 95, {"underground-man", "simonov"}),  # 6루블을 빌린 일
        (16, 10, {"underground-man"}),  # 썰매에서 한 결심
        (17, 7, {"underground-man", "liza"}),
        (17, 61, {"underground-man"}),  # 지어낸 이야기였다는 속마음
        (19, 5, {"underground-man", "simonov"}),  # 사과 편지
        (19, 6, {"underground-man"}),  # 편지에 거짓말을 썼다는 속마음
        (19, 45, {"underground-man", "apollon", "liza"}),  # 리자가 온 순간
        (20, 9, {"underground-man", "apollon"}),  # 리자에게 들리지 않은 부탁
        (20, 14, {"underground-man", "liza"}),  # 아폴론이 나간 사이에 한 말
        (21, 8, {"underground-man"}),  # 돈을 쥐여 준 속셈
    ],
)
def test_who_knows_in_notes_from_underground(knowledge, chapter, number, expected):
    assert who_knows(knowledge, number, chapter, "notes-from-underground") == expected


@pytest.mark.parametrize("book", BOOKS, ids=lambda book: book["id"])
def test_every_chapter_is_covered_and_the_narrator_knows_everything(knowledge, book):
    """모든 장을 다루며, 두 책 모두 화자는 자기가 쓴 글을 다 안다."""
    for chapter in book["chapters"]:
        knowing = [
            who_knows(knowledge, int(pid[-3:]), chapter["id"], book["id"])
            for pid in TEXT
            if pid.startswith(f"{PREFIX[book['id']]}-{chapter['id']:02d}-")
        ]
        assert knowing and all(book["characters"][0]["id"] in who for who in knowing)


def test_telling_it_later_does_not_open_the_earlier_scene(knowledge):
    """리자는 20장에서 모욕당한 일을 듣는다. 그 말은 들은 문단에만 있고, 15장의 송별회는 여전히 모른다."""
    liza = knowledge.context("notes-from-underground", "liza", [15, 20], {})
    assert "NU-20-027" not in liza.unseen_paragraph_ids
    assert {pid for pid in TEXT if pid.startswith("NU-15-")} <= liza.unseen_paragraph_ids


def test_first_night_is_unknown_to_everyone_else(knowledge):
    assert who_knows(knowledge, 43, chapter=1) == {"dreamer", "nastenka"}


def test_feelings_never_said_aloud_are_flagged(knowledge):
    shown = {"WN-02-106": TEXT["WN-02-106"], "WN-02-110": TEXT["WN-02-110"]}
    lodger = knowledge.context("white-nights", "new-lodger", [2], shown)
    assert lodger.private_paragraph_ids == ("WN-02-106",)  # 그 자리에 있었지만 적힌 마음은 듣지 못했다
    assert knowledge.context("white-nights", "dreamer", [2], shown) is None  # 몽상가는 이야기로 다 들었다


@pytest.mark.parametrize(("book", "chapters"), [("other-book", [1, 2]), ("white-nights", [6])])
def test_other_books_and_chapters_are_left_alone(knowledge, book, chapters):
    assert knowledge.context(book, "grandmother", chapters, {}) is None


def test_books_do_not_mix(knowledge):
    for book in PREFIX:
        unseen = knowledge.context(book, "nobody", list(range(1, 22)), {}).unseen_paragraph_ids
        assert unseen == {pid for pid in TEXT if pid.startswith(PREFIX[book])}


@pytest.mark.parametrize(
    "change",
    [
        lambda rows: rows.pop(),  # 빠진 문단
        lambda rows: rows.append(dict(rows[0])),  # 겹친 문단
        lambda rows: rows[0].update(knows=["nobody"]),  # 없는 인물
        lambda rows: rows[0].update(knows=[]),
        lambda rows: rows[0].update(feelingsHiddenFrom=["fekla"]),  # 모르는 인물에게 속마음만 가림
    ],
)
def test_broken_table_is_rejected(tmp_path, change):
    data = json.loads(WHITE_NIGHTS.read_text(encoding="utf-8"))
    change(data["chapters"][1]["rows"])
    broken = tmp_path / "broken.json"
    broken.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(OntologyError):
        load_knowledge(str(CORPUS), broken)


def test_changed_source_is_rejected(tmp_path):
    data = json.loads(WHITE_NIGHTS.read_text(encoding="utf-8"))
    data["chapters"][1]["sourceBlob"] = "0" * 40
    changed = tmp_path / "changed.json"
    changed.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(OntologyError, match="달라졌습니다"):
        load_knowledge(str(CORPUS), changed)


# ---- 문단 번호 없이 잘린 발췌 ----


def test_fragment_is_traced_to_its_paragraph(knowledge):
    body = TEXT["WN-02-046"]
    assert knowledge.locate("white-nights", 2, body[5000:8000]) == "WN-02-046"
    assert knowledge.locate("white-nights", 2, "\n" + TEXT["WN-02-106"][300:]) == "WN-02-106"
    assert knowledge.locate("white-nights", 1, body[5000:8000]) is None  # 다른 장
    assert knowledge.locate("white-nights", 2, "Nastenka") is None  # 여러 문단에 나오는 말
    assert knowledge.locate("white-nights", 2, "") is None


def evidence(excerpt):
    return [service.Evidence(chapter=2, chapter_title="둘째 밤", excerpt=excerpt, paragraph_ids=[])]


def test_hidden_fragment_is_removed_and_title_kept():
    body = TITLE + TEXT["WN-02-106"][300:] + "\n\n[WN-02-101] By all means let us go."
    cleaned, dropped = service._without_unseen(evidence(body), frozenset({"WN-02-106"}), {0: "WN-02-106"})
    assert dropped == 1 and CONFESSION not in cleaned[0].excerpt
    assert cleaned[0].excerpt.startswith(TITLE.strip()) and "[WN-02-101] By all means" in cleaned[0].excerpt
    assert service._without_unseen(evidence(body), frozenset({"WN-02-106"}), {})[0][0].excerpt == body  # 어느 문단인지 모르면 둔다


def test_neighbouring_hidden_paragraphs_leave_one_notice():
    body = "\n\n".join(f"[WN-02-{number:03d}] text" for number in (1, 2, 3, 101, 5))
    cleaned, dropped = service._without_unseen(evidence(body), frozenset(f"WN-02-00{n}" for n in (1, 2, 3, 5)), {})
    assert dropped == 4 and cleaned[0].excerpt.count(service.UNSEEN_PASSAGE) == 2


# ---- 대화 API 연결 ----


class Search:
    def __init__(self, excerpts, chapter=2):
        self.excerpts, self.chapter = excerpts, chapter

    def search(self, queries, book_id, chapters, deep, weights=None):
        return {"results": [{"chapter": self.chapter, "excerpt": text, "score": 1, "foundBy": []} for text in self.excerpts], "trace": []}


@pytest.fixture
def api(ctx, knowledge):  # noqa: F811
    client, _, llm = ctx

    def setup(*excerpts, port=None, chapter=2):
        app.dependency_overrides[chat_router.get_books] = lambda: BOOKS
        app.dependency_overrides[chat_router.get_search] = lambda: Search(excerpts, chapter)
        both = CombinedPerspectives([load_perspectives(str(CORPUS)), knowledge])
        app.dependency_overrides[chat_router.get_perspectives] = lambda: port or both
        return client, llm

    return setup


def prompt(llm, index=-1):
    return "\n".join(message["content"] for message in llm.calls[index])


def test_group_chat_hides_the_secret_night_only_from_those_who_were_not_there(api):
    client, llm = api(TITLE + TEXT["WN-02-106"][300:], f"[WN-02-101] {TEXT['WN-02-101']}")
    data = ask(client, [1, 2], characterId=None, characterIds=["grandmother", "new-lodger", "fekla"]).json()
    grandmother, lodger, fekla = (prompt(llm, index) for index in (-3, -2, -1))
    assert CONFESSION not in grandmother and "By all means let us go" in grandmother
    assert CONFESSION in lodger and "By all means let us go" in lodger
    assert CONFESSION not in fekla and "By all means let us go" not in fekla
    assert "당신의 입장]" not in grandmother  # 온톨로지에 없는 인물이라 관점 정리는 붙지 않는다
    step = next(item for item in data["trace"] if item["step"] == "perspective")
    assert step["detail"] == "그 인물이 모르는 일이라 뺀 대목: 할머니 1개, 페클라(하녀) 2개"
    assert CONFESSION in data["evidence"][0]["excerpt"]  # 화면에 보이는 근거는 그대로


def test_relation_card_alone_is_filtered_too(api):
    card = "[WN-REL-02-009] (lodger -> Nastenka) promises to marry Nastenka. Evidence: WN-02-110."
    client, llm = api(card)
    ask(client, [2], characterId="grandmother")
    assert "promises to marry" not in prompt(llm)
    ask(client, [2], characterId="new-lodger")
    assert "promises to marry" in prompt(llm)


def test_relation_card_mixing_a_secret_is_removed(api):
    """아는 문단(005·007)과 모르는 속마음(008)을 한 문장으로 요약한 카드는 통째로 뺀다. 아는 문단의 원문은 남는다."""
    card = "[NU-REL-21-003] (Underground Man -> Liza) thrusts money into her hand from spite. Evidence: NU-21-005, NU-21-007, NU-21-008."
    client, llm = api(f"{card}\n\n[NU-21-007] {TEXT['NU-21-007']}", chapter=21)
    ask(client, list(range(1, 22)), bookId="notes-from-underground", characterId="liza")
    assert "from spite" not in prompt(llm) and TEXT["NU-21-007"][:40] in prompt(llm)
    ask(client, list(range(1, 22)), bookId="notes-from-underground", characterId="underground-man")
    assert "from spite" in prompt(llm)


def test_notes_from_underground_hides_the_dinner_from_the_servant(api):
    client, llm = api(f"[NU-15-059] {TEXT['NU-15-059']}", chapter=15)
    ask(client, list(range(1, 16)), bookId="notes-from-underground", characterId=None, characterIds=["zverkov", "apollon"])
    zverkov, apollon = prompt(llm, -2), prompt(llm, -1)
    assert "I hate ribaldry" in zverkov and "I hate ribaldry" not in apollon
    assert service.UNSEEN_PASSAGE in apollon


def test_first_night_ontology_still_applies_with_the_second_night(api):
    client, llm = api(f"[WN-02-106] {TEXT['WN-02-106']}")
    ask(client, [1, 2], characterId="nastenka")
    assert CONFESSION in prompt(llm)


def test_lodger_is_told_which_feelings_he_never_heard(api):
    client, llm = api(f"[WN-02-106] {TEXT['WN-02-106']}")
    ask(client, [2], characterId="new-lodger")
    assert "[WN-02-106]에 적힌 다른 인물의 생각과 느낌은 당신이 듣지 못한 것" in prompt(llm)


def test_one_broken_source_does_not_disable_the_other(monkeypatch):
    chat_router._load_perspectives.cache_clear()
    monkeypatch.setattr(chat_router.settings, "ontology_enabled", True)
    monkeypatch.setattr(chat_router.settings, "corpus_dir", str(CORPUS))

    def broken(corpus_dir):
        raise OntologyError("boom")

    monkeypatch.setattr(chat_router, "load_perspectives", broken)
    port = chat_router.get_perspectives()
    assert port.context("white-nights", "grandmother", [2], {}) is not None
    chat_router._load_perspectives.cache_clear()


def test_one_broken_table_does_not_disable_the_other_book(monkeypatch, tmp_path):
    chat_router._load_perspectives.cache_clear()
    monkeypatch.setattr(chat_router.settings, "ontology_enabled", True)
    monkeypatch.setattr(chat_router.settings, "corpus_dir", str(CORPUS))
    monkeypatch.setattr(chat_router, "KNOWLEDGE_FILES", (tmp_path / "missing.json", UNDERGROUND))
    port = chat_router.get_perspectives()
    assert port.context("white-nights", "matrona", [3], {}) is None
    assert port.context("notes-from-underground", "apollon", [15], {}) is not None
    chat_router._load_perspectives.cache_clear()
