"""대화 API 테스트. SQLite 메모리 DB 와 가짜 검색·LLM 어댑터로 pytest 가 실행한다."""
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base, get_db
from app.domains.chat import router as chat_router
from app.domains.chat import service
from app.domains.chat.ports import ExternalServiceError
from app.main import app

BOOK = {
    "id": "white-nights",
    "title": "백야",
    "chapters": [{"id": 1, "title": "첫째 밤"}, {"id": 2, "title": "둘째 밤"}, {"id": 3, "title": "셋째 밤"}],
    "characters": [{"id": "dreamer", "name": "몽상가"}],
}


class FakeSearch:
    def __init__(self):
        self.calls = []
        self.fail = False

    def search(self, queries, book_id, chapters, deep, weights=None):
        if self.fail:
            raise ExternalServiceError("검색 실패")
        self.calls.append((queries[-1], book_id, chapters))
        return {
            "mode": "retrieve",
            "results": [
                {"chapter": 1, "excerpt": "[WN-01-004] I met her. " + "x" * 2000, "score": 0.9, "foundBy": ["q"]},
                {"chapter": 3, "excerpt": "[WN-03-001] spoiler", "score": 0.8, "foundBy": ["q"]},
                {"chapter": None, "excerpt": "no chapter", "score": 0, "foundBy": []},
            ],
            "trace": [{"step": "retrieve", "detail": "2 hits", "ms": 12}],
        }


class FakeLlm:
    def __init__(self):
        self.calls = []

    def complete(self, messages, json_mode=False, temperature=0.0, schema=None):
        self.calls.append(messages)
        if not json_mode:
            return "dreamer meets Nastenka"
        return json.dumps(
            {"reply": "그날 밤 나는 그녀를 만났지요.", "interpretation": "AI 해석: 첫 만남의 설렘.", "evidenceIds": ["WN-01-004"], "status": "answered"}
        )


@pytest.fixture
def ctx():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    TestSession = sessionmaker(bind=engine, expire_on_commit=False)

    def override_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    search, llm = FakeSearch(), FakeLlm()
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[chat_router.get_books] = lambda: [BOOK]
    app.dependency_overrides[chat_router.get_search] = lambda: search
    app.dependency_overrides[chat_router.get_llm] = lambda: llm
    yield TestClient(app), search, llm
    app.dependency_overrides.clear()


def ask(client, chapters, **extra):
    body = {"bookId": "white-nights", "characterId": "dreamer", "chapters": chapters, "question": "그녀를 어떻게 만났나요?", **extra}
    return client.post("/api/chat", json=body)


def test_empty_or_unknown_chapters_return_400(ctx):
    client, search, _ = ctx
    assert ask(client, []).status_code == 400
    assert ask(client, [1, 9]).status_code == 400
    assert search.calls == []


def test_chat_filters_evidence_and_persists_two_messages(ctx):
    client, search, llm = ctx
    response = ask(client, [2, 1])
    assert response.status_code == 200
    data = response.json()

    assert set(data) == {"sessionId", "reply", "interpretation", "evidence", "trace", "status", "citedIds"}
    assert data["status"] == "answered"
    assert data["citedIds"] == ["WN-01-004"]
    assert search.calls == [("I meets Nastenka", "white-nights", [1, 2])]
    assert [step["step"] for step in data["trace"]] == ["qwen", "query", "query", "retrieve", "answer", "cite"]
    assert data["trace"][1] == {"step": "query", "detail": "영어 검색어: I meets Nastenka"}  # 서술자는 원문처럼 I 로 쓴다

    assert [item["chapter"] for item in data["evidence"]] == [1]  # 3장·장 없음은 걸러진다
    evidence = data["evidence"][0]
    assert evidence["chapterTitle"] == "첫째 밤"
    assert evidence["paragraphIds"] == ["WN-01-004"]
    assert len(evidence["excerpt"]) == 1500
    assert "spoiler" not in llm.calls[-1][-1]["content"]

    messages = client.get(f"/api/sessions/{data['sessionId']}/messages").json()["messages"]
    assert [message["role"] for message in messages] == ["user", "character"]
    assert messages[1]["evidence"] == data["evidence"]
    assert messages[1]["status"] == "answered"


def test_session_is_kept_for_same_chapters_and_replaced_when_they_change(ctx):
    client, _, llm = ctx
    first = ask(client, [1, 2]).json()["sessionId"]
    same = ask(client, [2, 1], sessionId=first).json()["sessionId"]
    changed = ask(client, [1], sessionId=first).json()["sessionId"]
    unknown = ask(client, [1], sessionId="not-a-uuid").json()["sessionId"]

    assert same == first
    assert changed != first
    assert unknown not in (first, changed)
    assert len(client.get(f"/api/sessions/{first}/messages").json()["messages"]) == 4
    # 이어진 질문에만 앞선 대화가 들어가고, 장을 바꾸면 새로 시작한다 (질문마다 검색어 두 번·답변 한 번 호출)
    assert ["[지금까지 나눈 말]" in llm.calls[i][-1]["content"] for i in (2, 5, 8, 11)] == [False, True, False, False]


def test_chapter_text_is_served_only_for_selected_chapters(ctx, tmp_path, monkeypatch):
    client, _, _ = ctx
    monkeypatch.setattr(chat_router.settings, "corpus_dir", str(tmp_path))
    (tmp_path / "white-nights" / "ch02").mkdir(parents=True)
    (tmp_path / "white-nights" / "ch02" / "text.md").write_text(
        "# Second Night\n\n[WN-02-001] Hello.\n\n[WN-02-002] Again.\n", encoding="utf-8"
    )
    url = "/api/books/white-nights/chapters/2"

    assert client.get(url, params={"chapters": "1,2"}).json() == {
        "chapter": 2,
        "title": "둘째 밤",
        "paragraphs": [{"id": "WN-02-001", "text": "Hello."}, {"id": "WN-02-002", "text": "Again."}],
    }
    assert client.get(url, params={"chapters": "1"}).status_code == 403
    assert client.get("/api/books/white-nights/chapters/9", params={"chapters": "9"}).status_code == 404


@pytest.mark.parametrize(
    ("raw", "reply", "status"),
    [
        ('{"reply": "그날 밤이었지요.", "status": "answered"}', "그날 밤이었지요.", "answered"),
        ("그날 밤 그녀를 처음 봤어요.", "그날 밤 그녀를 처음 봤어요.", "answered"),  # JSON 없이 평문으로 답함
        ('{"reply": "그날 밤 그녀를', "그날 밤 그녀를", "answered"),  # 끊긴 JSON 은 온 데까지 쓴다
        ("{\n\n\t}", service.EMPTY_ANSWER_REPLY, "insufficient_evidence"),  # 빈 객체를 답으로 보여 주지 않는다
        ('{"interpretation": "해석만 있음"}', service.EMPTY_ANSWER_REPLY, "insufficient_evidence"),
        ('{"reply": "   "}', service.EMPTY_ANSWER_REPLY, "insufficient_evidence"),
        ("", service.EMPTY_ANSWER_REPLY, "insufficient_evidence"),
        ('{"status": "answered"', service.EMPTY_ANSWER_REPLY, "insufficient_evidence"),  # reply 없이 끊김
        ("[]", service.EMPTY_ANSWER_REPLY, "insufficient_evidence"),
    ],
)
def test_parse_answer_never_shows_raw_json(raw, reply, status):
    answer = service._parse_answer(raw)
    assert answer["reply"] == reply
    assert answer["status"] == status


class EmptyJsonLlm(FakeLlm):
    """답변 단계에서 Ollama 소형 모델처럼 빈 JSON 객체를 돌려준다."""

    def complete(self, messages, json_mode=False, temperature=0.0, schema=None):
        self.calls.append(messages)
        return "dreamer meets Nastenka" if not json_mode else "{\n\n\t}"

    def stream(self, messages, json_mode=False, temperature=0.0):
        self.calls.append(messages)
        yield from ["{", "\n\n", "\t}"]


def test_empty_json_answer_is_replaced_and_saved_as_insufficient(ctx):
    client, _, _ = ctx
    app.dependency_overrides[chat_router.get_llm] = lambda: EmptyJsonLlm()

    data = ask(client, [1]).json()
    assert data["reply"] == service.EMPTY_ANSWER_REPLY
    assert data["status"] == "insufficient_evidence"
    saved = client.get(f"/api/sessions/{data['sessionId']}/messages").json()["messages"][-1]
    assert (saved["content"], saved["status"]) == (service.EMPTY_ANSWER_REPLY, "insufficient_evidence")

    body = {"bookId": "white-nights", "characterId": "dreamer", "chapters": [1], "question": "결국 어떻게 되나요?"}
    events = [
        json.loads(line[len("data: "):])
        for line in client.post("/api/chat/stream", json=body).text.splitlines()
        if line.startswith("data: ")
    ]
    assert [event["type"] for event in events] == ["trace", "done"]  # "{" 같은 조각은 delta 로 나가지 않는다
    done = events[-1]
    assert (done["reply"], done["status"]) == (service.EMPTY_ANSWER_REPLY, "insufficient_evidence")
    assert done["replies"][0]["reply"] == service.EMPTY_ANSWER_REPLY


class SecondTryLlm(EmptyJsonLlm):
    """처음에는 빈 JSON 을 내고, reply 를 강제해 다시 부르면 답한다."""

    def __init__(self, fail=False):
        super().__init__()
        self.fail, self.schemas = fail, []

    def complete(self, messages, json_mode=False, temperature=0.0, schema=None):
        if schema is None:
            return super().complete(messages, json_mode, temperature)
        self.schemas.append(schema)
        if self.fail:
            raise ExternalServiceError("스키마를 받지 않는 서버")
        return '{"reply": "나는 잘 모르겠어요.", "status": "insufficient_evidence"}'


def _stream_events(client):
    body = {"bookId": "white-nights", "characterId": "dreamer", "chapters": [1], "question": "나를 어떻게 생각해요?"}
    lines = client.post("/api/chat/stream", json=body).text.splitlines()
    return [json.loads(line[len("data: "):]) for line in lines if line.startswith("data: ")]


def test_empty_answer_is_asked_once_more_with_reply_required(ctx):
    client, _, _ = ctx
    llm = SecondTryLlm()
    app.dependency_overrides[chat_router.get_llm] = lambda: llm

    assert ask(client, [1]).json()["reply"] == "나는 잘 모르겠어요."
    events = _stream_events(client)

    assert [event["type"] for event in events] == ["trace", "delta", "done"]
    assert events[1]["text"] == events[-1]["reply"] == "나는 잘 모르겠어요."
    assert len(llm.schemas) == 2  # 질문마다 한 번만 다시 부른다
    assert all(schema["required"] == ["reply"] for schema in llm.schemas)


def test_failed_second_try_keeps_the_ask_again_reply(ctx):
    client, _, _ = ctx
    app.dependency_overrides[chat_router.get_llm] = lambda: SecondTryLlm(fail=True)

    assert ask(client, [1]).json()["reply"] == service.EMPTY_ANSWER_REPLY
    events = _stream_events(client)
    assert [event["type"] for event in events] == ["trace", "done"]
    assert events[-1]["reply"] == service.EMPTY_ANSWER_REPLY


def _evidence(*excerpts):
    return [
        service.Evidence(chapter=1, chapter_title="첫째 밤", excerpt=text, paragraph_ids=service._paragraph_ids(text))
        for text in excerpts
    ]


@pytest.mark.parametrize(
    ("status", "cited", "expected_status", "expected_ids"),
    [
        ("answered", ["WN-01-004"], "answered", ["WN-01-004"]),
        ("answered", ["[wn-01-004]", "WN-01-004"], "answered", ["WN-01-004"]),  # 표기를 맞추고 중복은 하나로
        ("answered", ["WN-01-004", "WN-03-001", "WN-99-999"], "answered", ["WN-01-004"]),  # 찾지 않은 번호는 버린다
        ("answered", ["WN-03-001"], "insufficient_evidence", []),  # 확인된 인용이 없으면 근거 부족
        ("answered", [], "insufficient_evidence", []),
        ("answered", ["문단 4", ""], "insufficient_evidence", []),  # 번호 꼴이 아니면 버린다
        ("answered", ["WN-REL-01-002"], "answered", ["WN-REL-01-002"]),  # 관계 카드 번호도 찾은 근거면 인정
        ("out_of_scope", [], "out_of_scope", []),  # 모른다는 답은 인용이 없어도 그대로
        ("insufficient_evidence", ["WN-01-004"], "insufficient_evidence", ["WN-01-004"]),
    ],
)
def test_check_citations_keeps_only_ids_from_found_evidence(status, cited, expected_status, expected_ids):
    evidence = _evidence(
        "[WN-01-004] I met her.",
        "[WN-REL-01-002] (Dreamer -> old man) exchanges warm interest. Evidence: WN-01-001.",
    )
    answer = service._check_citations({"reply": "답", "interpretation": "", "status": status, "cited": cited}, evidence)
    assert (answer["status"], answer["cited_ids"]) == (expected_status, expected_ids)
    assert answer["cite"]["step"] == "cite"


def test_check_citations_without_evidence_marks_answer_unverified():
    answer = service._check_citations({"reply": "답", "interpretation": "", "status": "answered", "cited": ["WN-01-004"]}, [])
    assert answer["status"] == "insufficient_evidence"
    assert answer["cited_ids"] == []
    assert "근거에 없는 번호 1개 제외" in answer["cite"]["detail"]


class CitingLlm(FakeLlm):
    """찾은 근거 번호 하나, 고르지 않은 3장 번호 하나, 지어낸 번호 하나를 함께 인용한다."""

    def __init__(self, cited):
        super().__init__()
        self.cited = cited

    def _answer(self):
        return json.dumps({"reply": "그날 밤 그녀를 만났지요.", "interpretation": "", "evidenceIds": self.cited, "status": "answered"})

    def complete(self, messages, json_mode=False, temperature=0.0, schema=None):
        self.calls.append(messages)
        return "dreamer meets Nastenka" if not json_mode else self._answer()

    def stream(self, messages, json_mode=False, temperature=0.0):
        self.calls.append(messages)
        yield self._answer()


def test_chat_drops_citations_outside_found_evidence_and_saves_cite_step(ctx):
    client, _, _ = ctx
    app.dependency_overrides[chat_router.get_llm] = lambda: CitingLlm(["WN-01-004", "WN-03-001", "WN-99-999"])

    data = ask(client, [1, 2]).json()
    assert data["status"] == "answered"
    assert data["citedIds"] == ["WN-01-004"]
    cite = data["trace"][-1]
    assert cite["step"] == "cite"
    assert cite["citedIds"] == ["WN-01-004"]
    assert "근거에 없는 번호 2개 제외" in cite["detail"]
    saved = client.get(f"/api/sessions/{data['sessionId']}/messages").json()["messages"][-1]
    assert saved["trace"][-1] == cite
    assert saved["status"] == "answered"

    body = {"bookId": "white-nights", "characterId": "dreamer", "chapters": [1], "question": "그녀를 어떻게 만났나요?"}
    events = [
        json.loads(line[len("data: "):])
        for line in client.post("/api/chat/stream", json=body).text.splitlines()
        if line.startswith("data: ")
    ]
    done = events[-1]
    assert done["type"] == "done"
    assert done["citedIds"] == ["WN-01-004"]
    assert done["replies"][0]["citedIds"] == ["WN-01-004"]


def test_chat_answer_without_verified_citation_is_saved_as_insufficient(ctx):
    client, _, _ = ctx
    app.dependency_overrides[chat_router.get_llm] = lambda: CitingLlm(["WN-03-001"])  # 고르지 않은 장 번호만 인용

    data = ask(client, [1, 2]).json()
    assert data["status"] == "insufficient_evidence"
    assert data["citedIds"] == []
    saved = client.get(f"/api/sessions/{data['sessionId']}/messages").json()["messages"][-1]
    assert saved["status"] == "insufficient_evidence"


def test_past_talk_is_text_before_the_new_question(ctx):
    """지난 답을 assistant 메시지로 넘기면 모델이 그대로 베껴서, 새 질문 앞에 글로 넣는다."""
    client, _, llm = ctx
    session = ask(client, [1], question="왜 혼자 걸었나요?").json()["sessionId"]
    first = llm.calls[-1]
    ask(client, [1], sessionId=session, question="그럼 외롭지 않았나요?")
    second = llm.calls[-1]

    assert "[지금까지 나눈 말]" not in first[-1]["content"]
    assert [message["role"] for message in first] == [message["role"] for message in second] == ["system", "user"]
    assert second[-1]["content"].endswith(
        "[지금까지 나눈 말]\n독자: 왜 혼자 걸었나요?\n당신: 그날 밤 나는 그녀를 만났지요.\n\n[독자의 질문]\n그럼 외롭지 않았나요?"
    )


def test_group_past_talk_keeps_who_said_it(ctx):
    client, _, llm = ctx
    book = {**BOOK, "characters": [*BOOK["characters"], {"id": "nastenka", "name": "나스텐카"}]}
    app.dependency_overrides[chat_router.get_books] = lambda: [book]
    group = {"characterId": None, "characterIds": ["dreamer", "nastenka"]}
    session = ask(client, [1], question="둘은 어떻게 만났나요?", **group).json()["sessionId"]
    ask(client, [1], sessionId=session, question="다시 만날 건가요?", **group)

    said = "그날 밤 나는 그녀를 만났지요."
    dreamer, nastenka = llm.calls[-2], llm.calls[-1]
    system = nastenka[0]["content"]
    assert system.index("[단체 대화]") < system.index("[출력 형식]")  # 형식 안내가 뒤로 묻히면 빈 답이 는다
    for messages in (dreamer, nastenka):
        assert [message["role"] for message in messages] == ["system", "user"]
        assert f"[지금까지 나눈 말]\n독자: 둘은 어떻게 만났나요?\n몽상가: {said}\n나스텐카: {said}\n\n[독자의 질문]" in messages[-1]["content"]
    assert nastenka[-1]["content"].endswith(f"[방금 다른 인물들이 한 말]\n몽상가: {said}")


def test_long_past_talk_keeps_only_recent_lines_within_the_limit():
    """지난 말이 길어져도 문맥 한도를 넘지 않게, 최근 말부터 정해진 길이만 담는다."""
    history = [
        service.Message(role="user" if i % 2 == 0 else "character", content=f"{i}번째 말 " + "가" * 400, trace=[])
        for i in range(24)
    ]
    for group, limit in ((False, service.MAX_PAST_CHARS), (True, service.MAX_PAST_CHARS_GROUP)):
        header, *lines = service._past_talk(history, group).split("\n")
        assert header == "[지금까지 나눈 말]"
        assert 0 < sum(map(len, lines)) <= limit
        assert lines[-1].startswith("당신: 23번째 말") and lines[-1].endswith("…")
        assert [int(line.split("번째")[0].split(": ")[1]) for line in lines] == list(range(24 - len(lines), 24))
    assert service._past_talk([], False) == ""
