"""한국어 질문을 영어 검색어로 바꾸는 단계(queries.py)와, 그 결과가 검색까지 가는지 확인한다."""
import json
from pathlib import Path

import pytest

from app.domains.chat import router as chat_router
from app.domains.chat.queries import KEYWORD_PROMPT, english_name, resolve_people, search_queries
from app.main import app
from tests.test_chat import ask, ctx  # noqa: F401

CORPUS = Path(__file__).resolve().parents[2] / "corpus"
BOOKS = {name: json.loads((CORPUS / name / "book.json").read_text(encoding="utf-8")) for name in ("white-nights", "notes-from-underground")}


def people(book, *ids):
    return [item for item in BOOKS[book]["characters"] if item["id"] in ids]


class ScriptedLlm:
    """낱말 검색어와 번역을 정해진 대로 돌려준다."""

    model = "fake"

    def __init__(self, keywords="party words", translated="What did the underground man say to you?"):
        self.keywords, self.translated, self.calls = keywords, translated, []

    def complete(self, messages, json_mode=False, temperature=0.0, schema=None):
        self.calls.append(messages)
        if json_mode:
            return json.dumps({"reply": "답", "evidenceIds": [], "status": "answered"})
        return self.keywords if messages[0]["content"] == KEYWORD_PROMPT else self.translated


@pytest.mark.parametrize(
    "text, speaker, expected",
    [
        ("What did the underground man say to you at the party?", "zverkov", "What did I say to Zverkov at the party?"),
        ("What did that man show you at the door?", "liza", "What did that man show Liza at the door?"),
        ("Is this your letter? Why do you keep it?", "liza", "Is this Liza's letter? Why does Liza keep it?"),
        ("Who came to the underground man's house?", "simonov", "Who came to my house?"),
        ("Why don't you see a doctor? Are you ill?", "underground-man", "Why don't I see a doctor? Am I ill?"),
        ("You're angry with the Underground Man, aren't you?", "apollon", "Apollon is angry with me, aren't Apollon?"),
        ("Do you know what happened at the dinner?", "liza", "what happened at the dinner?"),
        ("Does Simonov know why the underground man cried?", "simonov", "why I cried?"),
        ("Do you know Liza?", "simonov", "Does Simonov know Liza?"),  # 사람을 아는지 묻는 말은 그대로 둔다
        ("Your youth and the young man", "liza", "Liza's youth and the young man"),
    ],
)
def test_people_are_resolved(text, speaker, expected):
    assert resolve_people(text, "underground-man", people("notes-from-underground", speaker), 20) == expected


def test_common_noun_is_not_taken_for_the_narrator():
    dreamer = people("white-nights", "dreamer")
    assert resolve_people("Why do you call yourself a dreamer?", "dreamer", dreamer, 5) == "Why do I call me a dreamer?"
    assert resolve_people("Did the Dreamer cry?", "dreamer", dreamer, 5) == "Did I cry?"


def test_group_question_names_everyone():
    speakers = people("notes-from-underground", "zverkov", "liza")
    assert resolve_people("What do you think of me?", "underground-man", speakers, 20) == "What do Zverkov and Liza think of me?"


def test_hidden_name_is_never_written():
    """16장까지 리자는 '젊은 여자'다. 번역 재료에도, 바꿔 쓴 검색어에도 이름이 나오면 안 된다."""
    liza = people("notes-from-underground", "liza")
    llm = ScriptedLlm(translated="What did the man show you?")
    queries, _ = search_queries(llm, "그 남자가 뭘 보여 줬어?", BOOKS["notes-from-underground"], liza, 16)
    assert queries[-1] == "What did the man show you?"
    sent = "\n".join(message["content"] for call in llm.calls for message in call)
    assert "젊은 여자" in sent and "Liza" not in sent and "리자" not in sent


def test_characters_from_later_chapters_are_not_mentioned():
    llm = ScriptedLlm()
    search_queries(llm, "요즘 어떠세요?", BOOKS["notes-from-underground"], people("notes-from-underground", "underground-man"), 12)
    sent = "\n".join(message["content"] for call in llm.calls for message in call)
    assert not any(name in sent for name in ("Liza", "Zverkov", "Simonov", "리자", "즈베르코프", "시모노프"))


def test_unknown_book_keeps_names_as_they_are():
    book = {"id": "other", "characters": [{"id": "captain", "name": "선장"}]}
    queries, _ = search_queries(ScriptedLlm(translated="Did the captain see you?"), "봤어요?", book, book["characters"], 1)
    assert queries[-1] == "Did the captain see Captain?"


def test_empty_model_reply_falls_back_to_the_question():
    queries, weights = search_queries(
        ScriptedLlm("", ""), "뭐라고 했어요?", BOOKS["notes-from-underground"], people("notes-from-underground", "zverkov"), 15
    )
    assert queries == ["뭐라고 했어요?", "뭐라고 했어요?"] and len(weights) == 2


def test_english_name():
    assert [english_name(item) for item in ("liza", "new-lodger")] == ["Liza", "the new lodger"]


def test_resolved_question_reaches_search_with_its_weight(ctx):  # noqa: F811
    client, _, _ = ctx
    sent = {}

    class Search:
        def search(self, queries, book_id, chapters, deep, weights=None):
            sent.update(queries=queries, chapters=chapters, weights=weights)
            return {"results": [], "trace": []}

    app.dependency_overrides[chat_router.get_books] = lambda: list(BOOKS.values())
    app.dependency_overrides[chat_router.get_search] = lambda: Search()
    app.dependency_overrides[chat_router.get_llm] = lambda: ScriptedLlm()
    data = ask(client, list(range(1, 16)), bookId="notes-from-underground", characterId="zverkov").json()
    assert sent == {"queries": ["party words", "What did I say to Zverkov?"], "chapters": list(range(1, 16)), "weights": [1.0, 2.0]}
    shown = [step["detail"] for step in data["trace"] if step["step"] == "query"]
    assert shown == ["영어 검색어: What did I say to Zverkov?", "영어 검색어: party words"]


def _prompt_for(client, character, chapters, excerpt):
    """그 인물에게 준 마지막 프롬프트의 본문."""
    llm = ScriptedLlm()

    class Search:
        def search(self, queries, book_id, chapters, deep, weights=None):
            return {"results": [{"chapter": chapters[-1], "excerpt": excerpt, "score": 1, "foundBy": []}] if excerpt else [], "trace": []}

    app.dependency_overrides[chat_router.get_books] = lambda: list(BOOKS.values())
    app.dependency_overrides[chat_router.get_search] = lambda: Search()
    app.dependency_overrides[chat_router.get_llm] = lambda: llm
    ask(client, chapters, bookId="notes-from-underground", characterId=character)
    return llm.calls[-1][-1]["content"]


def test_other_characters_are_told_who_i_is(ctx):  # noqa: F811
    client, _, _ = ctx
    toast = '[NU-15-057] "Mr. Lieutenant Zverkov," I began'
    told = _prompt_for(client, "zverkov", list(range(1, 16)), toast)
    assert "I, me, my 는 당신이 아니라 '지하생활자'입니다" in told and "당신('즈베르코프')" in told
    assert "대목에 나오지 않는 일을 물으면 지어내지 말고" in told
    assert "[대목 읽는 법]" not in _prompt_for(client, "underground-man", list(range(1, 16)), toast)  # 서술자 자신
    assert "[대목 읽는 법]" not in _prompt_for(client, "zverkov", list(range(1, 16)), "")  # 읽을 대목이 없음


def test_note_uses_the_name_known_so_far(ctx):  # noqa: F811
    client, _, _ = ctx
    told = _prompt_for(client, "liza", list(range(1, 17)), "[NU-16-025] I strode about the room")
    assert "당신('젊은 여자')" in told and "리자" not in told
