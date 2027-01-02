"""인물 관점 온톨로지 테스트: 표준 검증, 어댑터 범위 거르기, 대화 API 연결과 되돌아가기."""
import json
import sys
from pathlib import Path

import pytest
from rdflib import RDF, Graph, Literal, Namespace, URIRef

from app.domains.chat import router as chat_router
from app.domains.chat import service
from app.domains.chat.adapters import ontology
from app.main import app
from tests.test_chat import BOOK, FakeLlm, ask, ctx  # noqa: F401  (ctx 는 fixture)

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "corpus"
TOOLS = ROOT / "backend" / "ontology" / "white_nights_ch01"
sys.path.insert(0, str(TOOLS))

import validate_and_query  # noqa: E402
import validate_standard  # noqa: E402

BM = Namespace(ontology.BASE)
WN = "https://example.org/bookmate/data/white-nights/ch01/"
TEXT = dict(ontology.PARAGRAPH.findall((CORPUS / "white-nights" / "ch01" / "text.md").read_text(encoding="utf-8")))


@pytest.fixture(scope="module")
def perspectives():
    return ontology.load_perspectives(str(CORPUS))


def passages(*numbers):
    return {f"WN-01-{number:03d}": TEXT[f"WN-01-{number:03d}"] for number in numbers}


def claims(context):
    return {item.claim for item in context.perspectives} if context else set()


# ---- 표준 검증 ----


def test_standard_validation_passes():
    result = validate_standard.run()  # RDFLib 파싱, SHACL, OWL-RL, SPARQL
    assert result["closure_triples"] > result["asserted_triples"] > 0
    assert validate_and_query.validate()["source_snapshot_blob_matches"] is True
    assert validate_and_query.tests() == 10


@pytest.mark.parametrize(
    "break_graph",
    [
        lambda g: g.remove((URIRef(WN + "A30"), BM.supportedBy, None)),  # 근거 없는 진술
        lambda g: g.add((URIRef(WN + "A36"), BM.contextAllowedFor, URIRef(WN + "dreamer"))),  # 분석자 해석을 인물에게 공개
        lambda g: g.add((URIRef(WN + "A30"), BM.hasStance, BM.Uncertain)),  # 입장이 둘
        lambda g: g.set((URIRef(WN + "A30"), BM.availableFromParagraph, Literal(99))),  # 없는 문단
        lambda g: g.add((URIRef(WN + "A30"), BM.supportedBy, URIRef(WN + "C12"))),  # 근거가 아닌 것을 근거로 연결
    ],
)
def test_broken_graph_is_rejected(tmp_path, break_graph):
    graph = Graph().parse(ontology.OWL_FILE, format="xml")
    break_graph(graph)
    broken = tmp_path / "broken.owl"
    graph.serialize(broken, format="xml")
    with pytest.raises(ontology.OntologyError):
        ontology.load_perspectives(str(CORPUS), owl_file=broken)


def test_unreadable_file_or_changed_source_is_rejected(tmp_path):
    garbage = tmp_path / "garbage.owl"
    garbage.write_text("not xml", encoding="utf-8")
    with pytest.raises(ontology.OntologyError):
        ontology.load_perspectives(str(CORPUS), owl_file=garbage)
    with pytest.raises(ontology.OntologyError):
        ontology.load_perspectives(str(CORPUS), owl_file=tmp_path / "missing.owl")

    chapter = tmp_path / "white-nights" / "ch01"
    chapter.mkdir(parents=True)
    (chapter / "text.md").write_text("[WN-01-001] changed\n", encoding="utf-8")
    with pytest.raises(ontology.OntologyError, match="달라졌습니다"):
        ontology.load_perspectives(str(tmp_path))


def test_corpus_with_windows_line_endings_is_accepted(tmp_path):
    chapter = tmp_path / "white-nights" / "ch01"
    chapter.mkdir(parents=True)
    source = (CORPUS / "white-nights" / "ch01" / "text.md").read_bytes().replace(b"\r\n", b"\n")
    (chapter / "text.md").write_bytes(source.replace(b"\n", b"\r\n"))
    loaded = ontology.load_perspectives(str(tmp_path))
    assert loaded.context("white-nights", "nastenka", [1], passages(43, 45)) is not None


# ---- 어댑터: 장·인물·근거 거르기 ----


def test_adapter_matches_reference_query_for_every_cutoff(perspectives):
    """설계자가 준 context() 와 같은 관점을 고르는지, 모든 시점과 여러 근거 묶음에서 비교한다."""
    everything = passages(*range(1, 58))
    windows = [everything] + [passages(*range(start, min(start + 8, 58))) for start in range(1, 58, 4)]
    for who in ("dreamer", "nastenka"):
        for cutoff in range(1, 58):
            for shown in windows:
                expected = {row["claim"] for row in validate_and_query.context(who, [1], cutoff, set(shown))}
                assert claims(perspectives.context("white-nights", who, [1], shown, cutoff)) == expected


def test_only_two_paragraphs_give_only_their_claims(perspectives):
    found = perspectives.context("white-nights", "nastenka", [1], passages(43, 45))
    assert [item.paragraph_ids for item in found.perspectives] == [("WN-01-043",), ("WN-01-043", "WN-01-045")]
    assert found.private_paragraph_ids == ()


def test_trust_changes_between_paragraph_19_and_57(perspectives):
    shown = passages(*range(1, 58))
    trust = "아가씨는 몽상가를 믿을 수 있다고 판단한다."

    def stance(cutoff):
        found = perspectives.context("white-nights", "nastenka", [1], shown, cutoff)
        return [(item.stance, item.revised) for item in found.perspectives if item.claim == trust]

    assert stance(19) == [("Uncertain", False)]
    assert stance(48) == [("Uncertain", False)]  # 049 를 읽기 전에는 바뀐 마음을 내보내지 않는다
    assert stance(57) == [("Supports", True)]


@pytest.mark.parametrize(
    ("book", "who", "chapters"),
    [
        ("white-nights", "nastenka", [2]),  # 1장을 고르지 않음
        ("white-nights", "nastenka", [2, 3]),
        ("notes-from-underground", "dreamer", [1]),  # 다른 작품
        ("white-nights", "grandmother", [1, 2]),  # 온톨로지에 없는 인물
        ("white-nights", "old-man-fontanka", [1]),  # 관점을 공개할 대상이 아님
    ],
)
def test_out_of_scope_requests_get_nothing(perspectives, book, who, chapters):
    assert perspectives.context(book, who, chapters, passages(*range(1, 58))) is None


def test_private_feelings_of_the_other_character_are_flagged_not_sent(perspectives):
    shown = passages(10, 14, 57)
    girl = perspectives.context("white-nights", "nastenka", [1], shown)
    assert girl.private_paragraph_ids == ("WN-01-010",)  # 010 은 자기도 있던 자리, 014 는 함께 겪은 일
    assert girl.unseen_paragraph_ids == {f"WN-01-{number:03d}" for number in (1, 2, 3, 4, 5, 7, 57)}
    assert claims(girl) == {"아가씨가 팔을 잡을 때 떨고 있었다고 몽상가는 서술한다."}
    dreamer = perspectives.context("white-nights", "dreamer", [1], shown)
    assert dreamer.private_paragraph_ids == () and dreamer.unseen_paragraph_ids == frozenset()


def test_farewell_spoken_aloud_is_not_treated_as_private(perspectives):
    girl = perspectives.context("white-nights", "nastenka", [1], passages(55, 56, 57))
    assert girl.private_paragraph_ids == ()
    assert not girl.unseen_paragraph_ids & {"WN-01-055", "WN-01-056"}


def test_passage_must_match_the_original_text(perspectives):
    ok = perspectives.context("white-nights", "nastenka", [1], passages(43))
    assert len(ok.perspectives) == 1
    assert perspectives.context("white-nights", "nastenka", [1], {"WN-01-043": "I promise to marry you."}) is None
    assert perspectives.context("white-nights", "nastenka", [1], {"WN-01-043": ""}) is None
    assert perspectives.context("white-nights", "nastenka", [1], {"WN-01-043": TEXT["WN-01-043"][:50]}) is None
    assert perspectives.context("white-nights", "nastenka", [1], {"WN-01-043": TEXT["WN-01-043"][:300]}) is not None


def test_relation_card_about_an_unseen_event_is_removed_too():
    card = "[WN-REL-01-011] (Dreamer -> self) walks about all night. Evidence: WN-01-057."
    shared = "[WN-REL-01-010] (girl -> Dreamer) agrees to meet him. Evidence: WN-01-043, WN-01-045."
    evidence = [service.Evidence(chapter=1, chapter_title="첫째 밤", excerpt=f"제목\n{shared}\n\n{card}", paragraph_ids=[])]
    text = service._without_unseen(evidence, frozenset({"WN-01-057"}), {})[0][0].excerpt
    assert "walks about" not in text and shared in text
    assert "walks about" in evidence[0].excerpt  # 원래 근거는 바꾸지 않는다


def test_relation_card_numbers_do_not_count_as_original_text():
    evidence = [
        service.Evidence(
            chapter=1,
            chapter_title="첫째 밤",
            excerpt="[WN-REL-01-010] (girl -> Dreamer) agrees to meet. Evidence: WN-01-043, WN-01-045.",
            paragraph_ids=["WN-01-043", "WN-01-045"],
        ),
        service.Evidence(chapter=1, chapter_title="첫째 밤", excerpt="머리말\n[WN-01-044] A compact!", paragraph_ids=["WN-01-044"]),
        service.Evidence(chapter=1, chapter_title="첫째 밤", excerpt="[WN-02-001] other chapter", paragraph_ids=["WN-02-001"]),
    ]
    assert service._original_passages(evidence) == {"WN-01-044": "A compact!"}


# ---- 대화 API 연결 ----

BOOKS = [json.loads((CORPUS / name / "book.json").read_text(encoding="utf-8")) for name in ("white-nights", "notes-from-underground")]


class OriginalSearch:
    """원문 문단을 그대로 돌려주는 가짜 검색."""

    def __init__(self, *numbers, chapter=1):
        self.numbers, self.chapter = numbers, chapter

    def search(self, queries, book_id, chapters, deep, weights=None):
        body = "\n\n".join(f"[{pid}] {text}" for pid, text in passages(*self.numbers).items())
        return {"results": [{"chapter": self.chapter, "excerpt": body, "score": 1, "foundBy": []}], "trace": []}


@pytest.fixture
def api(ctx, perspectives):  # noqa: F811
    client, _, llm = ctx

    def setup(*numbers, port=perspectives):
        app.dependency_overrides[chat_router.get_books] = lambda: BOOKS
        app.dependency_overrides[chat_router.get_search] = lambda: OriginalSearch(*numbers)
        app.dependency_overrides[chat_router.get_perspectives] = lambda: port
        return client, llm

    return setup


def prompt(llm, index=-1):
    return "\n".join(message["content"] for message in llm.calls[index])


def test_prompt_gets_the_speakers_own_view_and_trace_step(api):
    client, llm = api(43, 57)
    data = ask(client, [1], characterId="nastenka", question="왜 내일 다시 만나고 싶어?").json()
    text = prompt(llm)
    assert "[첫째 밤, 당신의 입장]" in text
    assert "당신이 말하고 느낀 것:\n- 당신은 다음 날 같은 장소에 갈 자기 용무가 있으며" in text
    assert "밤새 걷는다" not in text and "I walked about all night" not in text  # 몽상가 혼자만의 일은 본문도 빼고 준다
    assert service.UNSEEN_PASSAGE in text
    assert "I walked about all night" in data["evidence"][0]["excerpt"]  # 화면에 보이는 근거는 그대로
    assert [step["step"] for step in data["trace"]] == ["qwen", "query", "query", "perspective", "answer", "cite"]
    saved = client.get(f"/api/sessions/{data['sessionId']}/messages").json()["messages"][-1]
    assert "perspective" in [step["step"] for step in saved["trace"]]


def test_prompt_never_contains_internal_ids_real_name_or_analysis(api):
    client, llm = api(*range(38, 52))
    data = ask(client, [1], characterId="nastenka", question="비밀이 뭐야?").json()
    step = next(item for item in data["trace"] if item["step"] == "perspective")
    note = llm.calls[-1][-1]["content"].split("[첫째 밤, 당신의 입장]")[1].split("[독자의 질문]")[0]
    assert note.count("\n- ") > 1
    text = note + json.dumps(step, ensure_ascii=False)
    assert "나스텐카" not in prompt(llm)
    for secret in ("example.org", "nastenka", "나스텐카", "Nastenka", "dreamer", "A30", "C12", "해석.", "말벗과 조언의 가능성"):
        assert secret not in text


def test_revealed_name_is_used_once_the_reader_reached_it(api):
    client, llm = api(43, 45)
    ask(client, [1, 2], characterId="dreamer")
    assert "나스텐카에게 들은 말(당신의 말이 아님)" in prompt(llm)
    ask(client, [1], characterId="dreamer")
    assert "운하의 아가씨에게 들은 말(당신의 말이 아님)" in prompt(llm)


def test_group_chat_keeps_each_speakers_view_apart(api):
    client, llm = api(10, 57)
    ask(client, [1], characterId=None, characterIds=["dreamer", "nastenka"])
    dreamer, girl = prompt(llm, -2), prompt(llm, -1)
    assert "밤새 걷는다" in dreamer and "I walked about all night" in dreamer and "듣지 못한 것입니다" not in dreamer
    assert "밤새 걷는다" not in girl and "I walked about all night" not in girl and "[WN-01-010]에 적힌" in girl


@pytest.mark.parametrize(
    ("claim", "alias", "expected"),
    [
        ("아가씨는 몽상가를 믿는다.", "아가씨", "당신은 몽상가를 믿는다."),
        ("아가씨는 몽상가를 믿는다.", "몽상가", "아가씨는 당신을 믿는다."),
        ("몽상가가 말하고 몽상가의 말에 답한다.", "몽상가", "당신이 말하고 당신의 말에 답한다."),
        ("아가씨는 웃는다.", "", "아가씨는 웃는다."),
    ],
)
def test_own_name_in_a_claim_becomes_second_person(claim, alias, expected):
    assert service._to_second_person(claim, alias) == expected


class BrokenPort:
    def context(self, *args):
        raise RuntimeError("boom")


@pytest.mark.parametrize(
    ("use_port", "body"),
    [
        ("off", {"chapters": [1]}),  # 옵션 끔(기본)
        ("broken", {"chapters": [1]}),  # 조회 실패
        ("on", {"chapters": [2]}),  # 1장을 고르지 않음
        ("on", {"chapters": [1], "ragEnabled": False}),  # 검색 끔
        ("on", {"chapters": [1], "bookId": "notes-from-underground", "characterId": "underground-man"}),  # 다른 작품
    ],
)
def test_falls_back_to_exactly_the_original_prompt(api, perspectives, use_port, body):
    port = {"off": None, "broken": BrokenPort(), "on": perspectives}[use_port]
    request = {"characterId": "nastenka", **body}
    chapters = request.pop("chapters")
    prompts, traces = [], []
    for current in (None, port):
        client, llm = api(43, 45, port=current)
        response = ask(client, chapters, **request)
        assert response.status_code == 200, response.text
        prompts.append(llm.calls[-1])
        traces.append([step["step"] for step in response.json()["trace"]])
    assert prompts[0] == prompts[1]
    assert traces[0] == traces[1]
    assert "당신의 입장]" not in json.dumps(prompts[1], ensure_ascii=False)


def test_option_is_off_by_default_and_bad_ontology_disables_itself(monkeypatch, tmp_path):
    assert type(chat_router.settings).model_fields["ontology_enabled"].default is False
    monkeypatch.setattr(chat_router.settings, "ontology_enabled", False)
    assert chat_router.get_perspectives() is None
    chat_router._load_perspectives.cache_clear()
    monkeypatch.setattr(chat_router.settings, "ontology_enabled", True)
    monkeypatch.setattr(chat_router.settings, "corpus_dir", str(tmp_path))  # 원문이 없는 폴더
    assert chat_router.get_perspectives() is None
    monkeypatch.setattr(chat_router.settings, "corpus_dir", str(CORPUS))
    first = chat_router.get_perspectives()
    assert first is not None and chat_router.get_perspectives() is first  # 요청마다 다시 읽지 않는다
    chat_router._load_perspectives.cache_clear()


def test_stream_uses_the_same_view(api):
    client, _ = api(43, 45)

    class StreamLlm(FakeLlm):
        def stream(self, messages, json_mode=False, temperature=0.0):
            self.calls.append(messages)
            yield json.dumps({"reply": "제 볼일이 있어요.", "evidenceIds": ["WN-01-043", "WN-02-001"], "status": "answered"})

    llm = StreamLlm()
    app.dependency_overrides[chat_router.get_llm] = lambda: llm
    body = {"bookId": "white-nights", "characterId": "nastenka", "chapters": [1], "question": "내일 와요?"}
    events = [json.loads(line[6:]) for line in client.post("/api/chat/stream", json=body).text.splitlines() if line.startswith("data: ")]
    assert "[첫째 밤, 당신의 입장]" in prompt(llm)
    assert events[-1]["type"] == "done" and events[-1]["citedIds"] == ["WN-01-043"]  # 인용 확인은 그대로
