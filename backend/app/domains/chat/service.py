"""인물 대화 비즈니스 로직(범위 검증, 검색, 답변 생성, 저장). router 가 호출한다."""
import json
import logging
import re
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy.orm import Session

from app.domains.chat import crud
from app.domains.chat.models import ChatSession, Message
from app.domains.chat.ports import (
    ExternalServiceError,
    IndexPort,
    LlmPort,
    Perspective,
    PerspectiveContext,
    PerspectivePort,
    SearchPort,
)
from app.domains.chat.queries import NARRATORS, search_queries
from app.domains.chat.schemas import (
    ChapterResponse,
    ChatRequest,
    ChatResponse,
    Evidence,
    IndexStatus,
    MessageOut,
    MessagesResponse,
    Paragraph,
    RefreshResponse,
    SpeakerReply,
)

logger = logging.getLogger(__name__)

MAX_EVIDENCE = 6
MAX_EXCERPT_CHARS = 1500
HISTORY_MESSAGES = 6
# 지난 말은 질문과 한 메시지라 모델 서버가 오래된 것만 잘라 주지 않는다. 문맥 4,096토큰인 로컬 모델에도 들어가게 줄인다.
MAX_PAST_CHARS = 1200
MAX_PAST_CHARS_GROUP = 600  # 단체 대화는 규칙과 앞 인물들의 말이 더 붙는다
MAX_PAST_LINE_CHARS = 200
PARAGRAPH_ID = re.compile(r"\[([A-Z]+(?:-REL)?-\d{2}-\d{3})\]")  # 관계 카드(WN-REL-03-001)도 근거 번호로 인정
PARAGRAPH_LINE = re.compile(r"\[([A-Z]+-\d{2}-\d{3})\]\s*(.*)", re.DOTALL)
STATUSES = {"answered", "insufficient_evidence", "out_of_scope"}
# 모델이 빈 답이나 reply 없는 JSON 을 냈을 때 원문 대신 보여 줄 인물의 말
EMPTY_ANSWER_REPLY = "지금은 그 이야기를 제대로 떠올리지 못했어요. 한 번만 다시 물어봐 주세요."
# 스트리밍 중인 JSON 에서 reply 값의 시작과, 끝까지 온 이스케이프만 포함한 본문
REPLY_START = re.compile(r'"reply"\s*:\s*"')
REPLY_BODY = re.compile(r'(?:[^"\\]|\\u[0-9a-fA-F]{4}|\\[^u])*')

# 인물의 말투·성격은 book.json characters[].persona 에 둔다. 없으면 DEFAULT_PERSONA 를 쓴다.
MAX_SPEAKERS = 4
DEFAULT_PERSONA = "작품 속 인물답게, 주어진 대목에서 드러나는 성격과 말투로 말합니다."

SYSTEM_PROMPT = """당신은 도스토옙스키의 『{book_title}』 속 인물 '{character_name}'입니다.
독자와 1인칭("나")으로, 자연스러운 한국어로 대화합니다. {persona}

[기억의 범위]
- 당신의 기억은 아래에 주어지는 「{chapter_titles}」의 대목뿐입니다. 그 밖의 일은 아직 겪지 않았습니다.
- 대목에 없는 사건, 인물의 행동, 결말을 지어내거나 단정해서 말하지 마세요.
- 선택된 장 밖의 일이나 이야기의 결말을 물으면, 인물로서 "아직 모른다"고 답하세요. (status: out_of_scope)
- 대목이 질문에 답하기에 부족하면, 인물로서 잘 기억나지 않는다고 솔직히 말하세요. (status: insufficient_evidence)
- 대목은 영어 번역본이지만 답은 한국어로 합니다. 문단 번호([WN-02-013] 같은 표시)는 reply 에 쓰지 마세요.

[문체] 번역투와 AI 말투를 쓰지 않습니다 (im-not-ai 규칙 요약).
- "~에 대해", "~에 있어", "~을 통해", "~에 의해", "가지고 있다", "~되어진다"를 쓰지 말고 바로 말합니다.
- "~적", "~성" 명사를 겹쳐 쓰지 말고 동사·형용사로 풉니다. ("모순적 태도를 드러낸다" → "앞뒤가 맞지 않게 군다")
- 연결어미(-며, -고, -지만) 뒤에 쉼표를 찍지 않습니다. "단순한 X를 넘어", "주목할 만하다", "~라는 점에서" 같은 꾸밈말은 뺍니다.
- interpretation 은 짧은 평서문 한두 개로, 원문에서 일어난 일을 구체적으로 씁니다. "묘사한다", "드러낸다", "보여준다"로 끝맺지 않습니다.{group_rules}

[출력 형식] 아래 JSON 객체 하나만 출력합니다. 키는 반드시 reply 를 맨 먼저, 아래 순서대로 씁니다.
{{
  "reply": "인물의 목소리로 한 답",
  "interpretation": "한두 문장. 인물의 목소리가 아닌 AI의 해석임이 드러나게 쓴다. 없으면 빈 문자열",
  "evidenceIds": ["답의 근거로 쓴 문단 번호. 위 대목에 실제로 있는 번호만, 예: WN-02-013"],
  "status": "answered | insufficient_evidence | out_of_scope 중 하나"
}}"""

# 모델이 "{ }"처럼 빈 JSON 을 냈을 때 다시 부르며 강제하는 형식. reply 만 필수로 두어야 reply 가 맨 앞에 나온다.
ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "reply": {"type": "string", "minLength": 1},
        "interpretation": {"type": "string"},
        "evidenceIds": {"type": "array", "items": {"type": "string"}},
        "status": {"type": "string", "enum": ["answered", "insufficient_evidence", "out_of_scope"]},
    },
    "required": ["reply"],
    "additionalProperties": False,
}

# 이름이 뒤에서 밝혀지는 인물이 있으면 SYSTEM_PROMPT 뒤에 붙는다.
NAME_RULE = (
    "아직 이름이 밝혀지지 않은 인물이 있습니다: {aliases}. 답과 해석 어디에서도 이 인물의 실제 이름을 쓰거나 "
    "짐작하지 말고, 반드시 이 호칭으로만 부르세요."
)

# 여러 인물을 고르면 SYSTEM_PROMPT 의 [출력 형식] 앞에 들어간다. 형식 안내가 맨 끝이 아니면 작은 모델이 빈 JSON 을 자주 냈다.
GROUP_PROMPT = """

[단체 대화]
- 지금은 독자와 {others}이(가) 함께 있는 단체 대화입니다. 당신은 '{character_name}'로서만 말합니다.
- [지금까지 나눈 말]의 "이름: 말"은 누가 한 말인지 표시한 것입니다. reply 에는 이름표를 붙이지 마세요.
- 질문 속 "나"는 독자입니다. 독자는 책 밖에서 찾아와 방금 만난 사람이라 대목에 나오지 않습니다.
- 대목은 소설 원문이고 그 안의 "I"는 대개 다른 인물입니다. 당신이 겪은 일이 아니면 당신 일처럼 말하지 마세요.
- 방금 다른 인물이 한 말이 있으면 자연스럽게 반응하되 되풀이하지 말고, 당신만의 처지와 말투로 독자에게 답하세요.
- reply 는 2~4문장으로 짧게 하고, 선택된 장 밖의 일은 말하지 않습니다."""


# 인물의 관점 정리(온톨로지)를 근거 대목 뒤에 붙일 때 쓰는 문구
PERSPECTIVE_INTRO = (
    "위 대목에는 여러 사람의 말과 생각이 섞여 있습니다. 답은 당신({character_name})의 입장에서 하고 "
    "다른 사람이 한 말을 당신의 말이나 마음으로 바꾸지 마세요. 아래에 없는 일은 위 대목에서 확인하세요. "
    "당신의 비밀을 물으면 모른다고 하지 말고 아직 말하지 않겠다고 하되 내용은 지어내지 마세요."
)
# 서술자가 아닌 인물에게 붙인다. 없으면 작은 모델이 원문의 "I"를 자기로 읽어 남이 한 말을 자기 말로 옮긴다.
NARRATOR_NOTE = (
    "[대목 읽는 법]\n위 대목은 '{narrator}'의 글입니다. 대목의 I, me, my 는 당신이 아니라 '{narrator}'입니다. "
    "당신('{character_name}')은 대목에서 이름이나 he, she, you 로 나옵니다. "
    "대목에 나오지 않는 일을 물으면 지어내지 말고 모른다고 답하세요."
)
UNSEEN_PASSAGE = "(당신이 없는 자리에서 있었던 일이라 뺐습니다. 이 일을 물으면 모른다고 답하세요.)"
PRIVATE_RULE = "{ids}에 적힌 다른 인물의 생각과 느낌은 당신이 듣지 못한 것입니다. 당신의 기억처럼 말하지 마세요."
# 관점 문장에서 인물을 부르는 호칭. {작품: {인물 ID: 호칭}}
PERSPECTIVE_ALIASES = {"white-nights": {"dreamer": "몽상가", "nastenka": "아가씨"}}


@dataclass
class Turn:
    """질문 한 번의 준비 결과: 세션, 검색 과정·근거, 말할 인물들, 프롬프트 재료."""

    session: ChatSession
    trace: list[dict]
    evidence: list[Evidence]
    book: dict
    speakers: list[dict]
    chapter_titles: str
    history: list[Message]
    question: str
    perspectives: dict[str, PerspectiveContext] = field(default_factory=dict)  # 인물 ID → 그 인물의 관점 정리
    fragments: dict[int, str] = field(default_factory=dict)  # 번호 없이 잘린 발췌(근거 순서) → 원래 문단 번호


class InvalidChatRequest(Exception):
    """작품·인물·장 선택이 잘못됐다 (400)."""


class SessionNotFound(Exception):
    """없는 세션이다 (404)."""


class UpstreamFailure(Exception):
    """검색 서비스나 모델 호출이 실패했다 (502)."""


class ChapterNotFound(Exception):
    """없는 작품이거나 없는 장이다 (404)."""


class ChapterNotAllowed(Exception):
    """독자가 고르지 않은 장이다 (403)."""


def load_books(corpus_dir: str) -> list[dict]:
    """`{corpus_dir}/*/book.json` 을 모두 읽어 작품 목록을 돌려준다."""
    return [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(Path(corpus_dir).glob("*/book.json"))
    ]


def index_status(index: IndexPort) -> IndexStatus:
    """검색 서비스의 색인 상태를 돌려준다. 연결이 안 되면 준비 안 됨으로 답한다."""
    try:
        status = index.status()
    except ExternalServiceError as exc:
        return IndexStatus(ready=False, index_error=str(exc))
    return IndexStatus(ready=bool(status.get("ready")), index_error=status.get("indexError") or "")


def refresh_books(index: IndexPort, corpus_dir: str) -> RefreshResponse:
    """말뭉치 폴더를 다시 색인하고, 새로 읽은 작품 목록과 색인 과정을 돌려준다. 실패하면 UpstreamFailure."""
    try:
        result = index.refresh()
    except ExternalServiceError as exc:
        raise UpstreamFailure(str(exc)) from exc
    return RefreshResponse(
        ready=bool(result.get("ready")),
        books=load_books(corpus_dir),
        ms=result.get("ms") or 0,
        trace=result.get("trace") or [],
    )


def get_chapter(corpus_dir: str, books: list[dict], book_id: str, chapter_id: int, selected: list[int]) -> ChapterResponse:
    """장 원문(`{corpus_dir}/{book_id}/chNN/text.md`)을 문단 단위로 돌려준다. 고르지 않은 장은 열지 않는다."""
    book = next((item for item in books if item["id"] == book_id), None)
    chapter = next((item for item in (book or {}).get("chapters", []) if item["id"] == chapter_id), None)
    path = Path(corpus_dir) / book_id / f"ch{chapter_id:02d}" / "text.md"
    if chapter is None or not path.is_file():
        raise ChapterNotFound(f"{book_id}/{chapter_id}")
    if chapter_id not in selected:
        raise ChapterNotAllowed(chapter_id)
    blocks = re.split(r"\n\s*\n", path.read_text(encoding="utf-8"))
    matches = (PARAGRAPH_LINE.match(block.strip()) for block in blocks)
    return ChapterResponse(
        chapter=chapter_id,
        title=chapter["title"],
        paragraphs=[Paragraph(id=match[1], text=match[2].strip()) for match in matches if match],
    )


def chat(
    db: Session,
    request: ChatRequest,
    books: list[dict],
    search: SearchPort,
    llm: LlmPort,
    perspectives: PerspectivePort | None = None,
) -> ChatResponse:
    """질문 하나를 처리한다: 범위 검증 → 세션 결정 → 검색 → 답변 생성 → 저장.

    Args:
        db: DB 세션. 이 함수가 commit 한다.
        request: 대화 요청.
        books: 작품 목록(book.json 내용).
        search: 검색 포트.
        llm: LLM 포트.
        perspectives: 인물 관점 온톨로지. None 이면 검색 근거만으로 답한다.

    Returns:
        인물의 답(여럿이면 첫 인물), 해석, 근거, 검색 과정, 상태.

    Raises:
        InvalidChatRequest: 작품·인물·장 선택이 잘못됨.
        UpstreamFailure: 검색 또는 모델 호출 실패.
    """
    turn = _prepare(db, request, books, search, llm, perspectives)
    answers: list[dict] = []
    started = time.perf_counter()
    try:
        for character in turn.speakers:
            messages = _speaker_messages(turn, character, answers)
            raw = llm.complete(messages, json_mode=True, temperature=0.7)
            answers.append(_check_citations(_answer_or_retry(llm, messages, raw), turn.evidence))
    except ExternalServiceError as exc:
        db.rollback()
        raise UpstreamFailure(str(exc)) from exc
    turn.trace.append(_answer_step(llm, started))
    response, _ = _save(db, turn, answers)
    return response


def chat_stream(
    db: Session,
    request: ChatRequest,
    books: list[dict],
    search: SearchPort,
    llm: LlmPort,
    perspectives: PerspectivePort | None = None,
) -> Iterator[dict]:
    """chat() 과 같은 일을 이벤트로 흘려보낸다: trace → (여럿이면 인물마다 speaker) delta 반복 → done. 실패하면 error."""
    try:
        turn = _prepare(db, request, books, search, llm, perspectives)
        yield {"type": "trace", "trace": turn.trace, "evidence": [item.model_dump(by_alias=True) for item in turn.evidence]}
        answers: list[dict] = []
        started = time.perf_counter()
        for character in turn.speakers:
            if len(turn.speakers) > 1:
                yield {"type": "speaker", "characterId": character["id"], "name": character["name"]}
            raw, sent = "", ""
            messages = _speaker_messages(turn, character, answers)
            for piece in llm.stream(messages, json_mode=True, temperature=0.7):
                raw += piece
                reply = _partial_reply(raw)
                if len(reply) > len(sent):
                    yield {"type": "delta", "text": reply[len(sent):]}
                    sent = reply
            answer = _answer_or_retry(llm, messages, raw)
            if not sent and answer["reply"] != EMPTY_ANSWER_REPLY:  # 다시 불러 얻은 답은 한 번에 보낸다
                yield {"type": "delta", "text": answer["reply"]}
            answers.append(_check_citations(answer, turn.evidence))
        turn.trace.append(_answer_step(llm, started))
        response, replies = _save(db, turn, answers)
    except (InvalidChatRequest, UpstreamFailure, ExternalServiceError) as exc:
        db.rollback()
        yield {"type": "error", "detail": str(exc)}
        return
    except Exception:  # noqa: BLE001 - 스트림 도중 예외는 연결을 끊지 말고 오류 이벤트로 알린다
        db.rollback()
        yield {"type": "error", "detail": "답변을 저장하지 못했습니다. 다시 물어봐 주세요."}
        return
    yield {
        "type": "done",
        **response.model_dump(by_alias=True),
        "replies": [reply.model_dump(by_alias=True) for reply in replies],
    }


def get_messages(db: Session, session_id: str) -> MessagesResponse:
    """세션의 대화 기록을 시간순으로 돌려준다. 없는 세션이면 SessionNotFound."""
    session = _get_session(db, session_id)
    if session is None:
        raise SessionNotFound(session_id)
    return MessagesResponse(
        session_id=str(session.id),
        chapters=session.chapters,
        messages=[MessageOut.model_validate(message) for message in crud.list_messages(db, session.id)],
    )


def _model(llm: LlmPort) -> str:
    return getattr(llm, "model", "") or "LLM"


def _ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)


def _answer_step(llm: LlmPort, started: float) -> dict:
    """검색 로그 끝에 붙는 Qwen 답변 생성 단계. 키·주소는 넣지 않고 모델 이름과 시간만 남긴다."""
    return {"step": "answer", "detail": f"{_model(llm)} · 답변 생성", "ms": _ms(started)}


def _prepare(
    db: Session,
    request: ChatRequest,
    books: list[dict],
    search: SearchPort,
    llm: LlmPort,
    perspectives: PerspectivePort | None = None,
) -> Turn:
    """답변 생성 전 단계(범위·인물 검증 → 세션 결정 → 검색 1번)를 하고 질문 한 번의 재료를 돌려준다."""
    book = next((item for item in books if item["id"] == request.book_id), None)
    if book is None:
        raise InvalidChatRequest("없는 작품입니다")
    titles = {chapter["id"]: chapter["title"] for chapter in book["chapters"]}
    chapters = sorted(set(request.chapters))
    if not chapters:
        raise InvalidChatRequest("장을 하나 이상 선택해야 합니다")
    if any(chapter not in titles for chapter in chapters):
        raise InvalidChatRequest("작품에 없는 장이 포함되어 있습니다")
    speakers = _find_speakers(book, request.character_ids, chapters[-1])

    session = _resolve_session(db, request, ",".join(item["id"] for item in speakers), chapters)
    history = crud.list_messages(db, session.id, last=HISTORY_MESSAGES * len(speakers))

    try:
        if request.rag_enabled:
            started = time.perf_counter()
            queries, weights = search_queries(llm, request.question, book, speakers, chapters[-1])
            qwen_step = {"step": "qwen", "detail": f"{_model(llm)} · 검색어 생성", "ms": _ms(started)}
            found = search.search(queries, book["id"], chapters, request.deep, weights)
            # 화면 요약은 첫 query 단계를 보여 주므로 인물을 풀어 쓴 질문(마지막)을 먼저 적는다.
            query_steps = [{"step": "query", "detail": f"영어 검색어: {query}"} for query in reversed(queries)]
            trace = [qwen_step, *query_steps, *found.get("trace", [])]
            evidence = _build_evidence(found.get("results", []), chapters, titles)
        else:
            trace = [{"step": "rag", "detail": "off"}]
            evidence = []
    except ExternalServiceError as exc:
        db.rollback()
        raise UpstreamFailure(str(exc)) from exc
    contexts, fragments = _find_perspectives(perspectives, book["id"], speakers, chapters, evidence)
    if contexts:
        trace += _perspective_trace(speakers, contexts, fragments, evidence)
    return Turn(
        session=session,
        trace=trace,
        evidence=evidence,
        book=book,
        speakers=speakers,
        chapter_titles=", ".join(titles[chapter] for chapter in chapters),
        history=history,
        question=request.question,
        perspectives=contexts,
        fragments=fragments,
    )


def _find_perspectives(
    port: PerspectivePort | None, book_id: str, speakers: list[dict], chapters: list[int], evidence: list[Evidence]
) -> tuple[dict[str, PerspectiveContext], dict[int, str]]:
    """인물마다 관점 정리를, 번호 없이 잘린 발췌마다 원래 문단을 찾는다. 켜지 않았거나 조회가 실패하면 비운다(기존 방식)."""
    if port is None or not evidence:
        return {}, {}
    passages = _original_passages(evidence)
    try:
        found = {item["id"]: port.context(book_id, item["id"], chapters, passages) for item in speakers}
        heads = ((index, item.chapter, _split_head(item.excerpt)[1]) for index, item in enumerate(evidence))
        fragments = {index: pid for index, chapter, head in heads if head and (pid := port.locate(book_id, chapter, head))}
    except Exception as exc:  # noqa: BLE001 - 보조 정보라서 실패해도 기존 검색 근거로 답한다
        logger.warning("인물 관점 조회 실패(%s), 검색 근거만 씁니다", type(exc).__name__)
        return {}, {}
    return {character_id: context for character_id, context in found.items() if context is not None}, fragments


def _perspective_trace(
    speakers: list[dict], contexts: dict[str, PerspectiveContext], fragments: dict[int, str], evidence: list[Evidence]
) -> list[dict]:
    """검색 기록에 남길 한 줄: 인물별 관점 수와, 그 인물이 모르는 일이라 뺀 대목 수. 한 일이 없으면 빈 목록."""
    known, dropped = [], []
    for item in speakers:
        context = contexts.get(item["id"])
        if context is None:
            continue
        if context.perspectives:
            known.append(f"{item['name']} {len(context.perspectives)}개")
        count = _without_unseen(evidence, context.unseen_paragraph_ids, fragments)[1]
        if count:
            dropped.append(f"{item['name']} {count}개")
    parts = [f"인물이 직접 말하고 겪은 것 정리: {', '.join(known)}"] if known else []
    parts += [f"그 인물이 모르는 일이라 뺀 대목: {', '.join(dropped)}"] if dropped else []
    return [{"step": "perspective", "detail": " · ".join(parts)}] if parts else []


def _original_passages(evidence: list[Evidence]) -> dict[str, str]:
    """모델에게 실제로 준 발췌에서 원문 문단 번호와 본문을 꺼낸다.

    관계 카드와, 카드가 번호만 가리키는 문단은 본문이 없으니 넣지 않는다.
    """
    passages: dict[str, str] = {}
    for item in evidence:
        parts = PARAGRAPH_START.split(item.excerpt)  # [앞부분, 번호, 본문, 번호, 본문, ...]
        for pid, text in zip(parts[1::2], parts[2::2]):
            if "-REL-" not in pid and int(pid.split("-")[-2]) == item.chapter and len(text) > len(passages.get(pid, "")):
                passages[pid] = text.strip()
    return passages


def _find_speakers(book: dict, character_ids: list[str], last_chapter: int) -> list[dict]:
    """고른 인물들을 book.json 에서 찾는다. 없거나, 고른 장까지 아직 등장하지 않은 인물이면 InvalidChatRequest."""
    ids = list(dict.fromkeys(character_ids))
    if not 1 <= len(ids) <= MAX_SPEAKERS:
        raise InvalidChatRequest(f"대화 상대는 1~{MAX_SPEAKERS}명이어야 합니다")
    characters = {item["id"]: item for item in book.get("characters", [])}
    if any(character_id not in characters for character_id in ids):
        raise InvalidChatRequest("없는 인물입니다")
    speakers = [characters[character_id] for character_id in ids]
    if any(item.get("firstChapter", 1) > last_chapter for item in speakers):
        raise InvalidChatRequest("고른 장까지 아직 등장하지 않은 인물과는 대화할 수 없습니다")
    # 이름이 뒤에서야 밝혀지는 인물은 그 장 전까지 그때의 호칭으로 부른다 (예: 1장의 '운하의 아가씨').
    return [
        {**item, "name": item.get("earlyNames", {}).get(str(last_chapter), item["name"])} for item in speakers
    ]


def _speaker_messages(turn: Turn, character: dict, answers: list[dict]) -> list[dict]:
    """한 인물의 프롬프트: 페르소나(+단체 규칙), 근거, 이름표 붙은 지난 말, 질문, 이번 차례에 앞 인물들이 한 말."""
    group = len(turn.speakers) > 1
    others = ", ".join(item["name"] for item in turn.speakers if item is not character)
    group_rules = GROUP_PROMPT.format(others=others, character_name=character["name"]) if group else ""
    system = SYSTEM_PROMPT.format(
        book_title=turn.book["title"],
        character_name=character["name"],
        persona=character.get("persona") or DEFAULT_PERSONA,
        chapter_titles=turn.chapter_titles,
        group_rules=group_rules,
    )
    # 고른 장까지 이름이 나오지 않은 인물: 모델이 원작 지식으로 이름을 말하지 않게 막는다.
    last = max(turn.session.chapters or [0])
    hidden = [c["earlyNames"][str(last)] for c in turn.book.get("characters", []) if str(last) in c.get("earlyNames", {})]
    if hidden:
        system += "\n" + NAME_RULE.format(aliases=", ".join(f"'{alias}'" for alias in hidden))
    context = turn.perspectives.get(character["id"])
    evidence = turn.evidence
    if context:
        evidence, _ = _without_unseen(turn.evidence, context.unseen_paragraph_ids, turn.fragments)
    notes = [_narrator_note(turn, character), _perspective_note(turn, character), _past_talk(turn.history, group)]
    content = _question_with_passages(turn.question, evidence, "\n\n".join(note for note in notes if note))
    said = [f"{speaker['name']}: {answer['reply']}" for speaker, answer in zip(turn.speakers, answers)]
    if said:
        content += "\n\n[방금 다른 인물들이 한 말]\n" + "\n".join(said)
    return [{"role": "system", "content": system}, {"role": "user", "content": content}]


def _narrator_note(turn: Turn, character: dict) -> str:
    """1인칭 원문의 "I"가 누구인지 알려 준다. 말하는 인물이 서술자이거나, 서술자를 모르는 작품이거나, 근거가 없으면 비운다."""
    narrator = NARRATORS.get(turn.book["id"])
    name = _names_as_of(turn.book, max(turn.session.chapters or [0])).get(narrator)
    if not turn.evidence or not name or character["id"] == narrator:
        return ""
    return NARRATOR_NOTE.format(narrator=name, character_name=character["name"])


def _past_talk(history: list[Message], group: bool) -> str:
    """앞서 나눈 말을 질문 앞에 붙일 글로 옮긴다.

    assistant 메시지로 넘기면 작은 모델이 새 질문에 답하지 않고 자기 앞 답을 그대로 베끼거나 빈 JSON 을 냈다.
    """
    lines: list[str] = []
    room = MAX_PAST_CHARS_GROUP if group else MAX_PAST_CHARS
    for message in reversed(history):  # 최근 말부터 담고, 자리가 차면 오래된 말은 뺀다
        name = "독자" if message.role == "user" else (group and _speaker_name(message)) or "당신"
        text = message.content
        line = f"{name}: {text if len(text) <= MAX_PAST_LINE_CHARS else text[:MAX_PAST_LINE_CHARS].rstrip() + '…'}"
        room -= len(line)
        if room < 0:
            break
        lines.insert(0, line)
    return "\n".join(["[지금까지 나눈 말]", *lines]) if lines else ""


def _without_unseen(
    evidence: list[Evidence], unseen: frozenset[str], fragments: dict[int, str]
) -> tuple[list[Evidence], int]:
    """이 인물이 알 수 없는 문단과, 그런 문단이 근거에 섞인 관계 카드를 발췌에서 뺀 사본과 뺀 개수. 화면에 보이는 근거는 그대로다.

    관계 카드는 여러 문단을 한 문장으로 요약해 나눌 수 없으므로, 하나라도 모르면 뺀다. 아는 문단의 원문은 따로 남는다.
    """
    cleaned, dropped = [], 0
    for index, item in enumerate(evidence):
        title, head = _split_head(item.excerpt)
        pieces = [({fragments[index]} if index in fragments else set(), head)] if head else []
        parts = PARAGRAPH_START.split(item.excerpt)
        for pid, body in zip(parts[1::2], parts[2::2]):
            pieces.append((set(EVIDENCE_REF.findall(body)) if "-REL-" in pid else {pid}, f"[{pid}]{body}"))
        text, hiding = title, False
        for refs, body in pieces:
            hidden = bool(refs & unseen)
            dropped += hidden
            if not hidden:
                text += body
            elif not hiding:  # 이어진 문단을 여럿 빼도 안내는 한 번만 적는다
                text += f"{UNSEEN_PASSAGE}\n\n"
            hiding = hidden
        cleaned.append(item.model_copy(update={"excerpt": text.strip()}))
    return cleaned, dropped


def _split_head(excerpt: str) -> tuple[str, str]:
    """발췌에서 첫 문단 번호 앞부분을 제목 줄과, 번호 없이 이어지는 앞 문단의 조각으로 나눈다."""
    head = PARAGRAPH_START.split(excerpt, maxsplit=1)[0]
    title = re.match(r"(?:\s*(?:files/\S+ > |#).*(?:\n|$))*\s*", head)[0]
    return title, head[len(title):]


def _perspective_note(turn: Turn, character: dict) -> str:
    """인물의 관점 정리를 프롬프트 문단으로 쓴다. 내부 ID·URI 는 쓰지 않고, 이름은 고른 장까지의 호칭만 쓴다."""
    context = turn.perspectives.get(character["id"])
    if context is None:
        return ""
    names = _names_as_of(turn.book, max(turn.session.chapters))
    own_alias = PERSPECTIVE_ALIASES.get(turn.book["id"], {}).get(character["id"], "")
    groups: dict[str, list[str]] = {}
    for item in context.perspectives:
        ids = "".join(f"[{pid}]" for pid in item.paragraph_ids)
        line = f"- {_to_second_person(item.claim, own_alias)}{_certainty(item)} {ids}"
        groups.setdefault(_perspective_group(item, character["id"], names), []).append(line)
    title = next((item["title"] for item in turn.book["chapters"] if item["id"] == context.chapter), "")
    lines = [f"[{title}, 당신의 입장]", PERSPECTIVE_INTRO.format(character_name=character["name"])] if groups else []
    for heading in sorted(groups, key=lambda text: not text.startswith("당신")):  # 자기 말과 마음을 먼저 둔다
        lines += [f"{heading}:", *groups[heading]]
    if context.private_paragraph_ids:
        lines.append(PRIVATE_RULE.format(ids=", ".join(f"[{pid}]" for pid in context.private_paragraph_ids)))
    return "\n".join(lines)


def _perspective_group(item: Perspective, character_id: str, names: dict[str, str]) -> str:
    """진술을 묶을 제목: 내가 말하고 느낀 것인지, 상대에게 들은 말인지, 함께 겪은 일인지."""
    if item.speaker_id == character_id:
        return "당신이 말하고 느낀 것"
    if item.mode == "DirectSpeech":
        return f"{names.get(item.speaker_id, item.speaker_label)}에게 들은 말(당신의 말이 아님)"
    return "함께 겪은 일"


def _certainty(item: Perspective) -> str:
    """확신의 정도를 괄호로 붙인다. belief·revised 는 온톨로지 추론으로 얻은 분류다."""
    notes = []
    if item.belief:
        notes.append("그렇게 여길 뿐 확인된 사실은 아님")
    if item.revised:
        notes.append("처음과 달라진 마음")
    if item.stance == "Uncertain":
        notes.append("확신하지 못함")
    elif item.stance == "Rejects":
        notes.append("아니라고 여김")
    return f" ({', '.join(notes)})" if notes else ""


def _to_second_person(claim: str, alias: str) -> str:
    """관점 문장에서 말할 인물의 호칭을 "당신"으로 바꾼다. 호칭은 모두 받침이 없어 조사도 함께 바꾼다."""
    if not alias:
        return claim
    return re.sub(rf"{alias}([는가를와]?)", lambda match: "당신" + {"는": "은", "가": "이", "를": "을", "와": "과"}.get(match[1], ""), claim)


def _names_as_of(book: dict, last_chapter: int) -> dict[str, str]:
    """고른 마지막 장까지 알려진 인물 이름. 이름이 뒤에서 밝혀지는 인물은 그때의 호칭이다."""
    return {item["id"]: item.get("earlyNames", {}).get(str(last_chapter), item["name"]) for item in book.get("characters", [])}


def _speaker_name(message: Message) -> str | None:
    """저장된 인물 메시지의 trace 맨 앞 speaker 단계에서 말한 인물 이름을 꺼낸다."""
    return next((step.get("name") for step in message.trace or [] if step.get("step") == "speaker"), None)


def _save(db: Session, turn: Turn, answers: list[dict]) -> tuple[ChatResponse, list[SpeakerReply]]:
    """질문과 인물별 답을 저장(commit)하고, 첫 인물 기준 응답과 인물별 답 목록을 만든다."""
    crud.add_message(db, turn.session.id, "user", turn.question)
    evidence = [item.model_dump(by_alias=True) for item in turn.evidence]
    for character, answer in zip(turn.speakers, answers):
        # 테이블을 바꾸지 않으려고 말한 인물은 trace 맨 앞 speaker 단계로, 인용 확인은 맨 끝 cite 단계로 남긴다.
        speaker = {"step": "speaker", "characterId": character["id"], "name": character["name"]}
        crud.add_message(
            db,
            turn.session.id,
            "character",
            answer["reply"],
            interpretation=answer["interpretation"],
            evidence=evidence,
            trace=[speaker, *turn.trace, answer["cite"]],
            status=answer["status"],
        )
    db.commit()
    replies = [
        SpeakerReply(character_id=character["id"], name=character["name"], **_fields(answer))
        for character, answer in zip(turn.speakers, answers)
    ]
    first = answers[0]
    response = ChatResponse(
        session_id=str(turn.session.id), evidence=turn.evidence, trace=[*turn.trace, first["cite"]], **_fields(first)
    )
    return response, replies


def _fields(answer: dict) -> dict:
    """응답 스키마에 들어가는 답 항목만 고른다(cite 단계는 trace 로 따로 보낸다)."""
    return {key: answer[key] for key in ("reply", "interpretation", "status", "cited_ids")}


def _get_session(db: Session, session_id: str | None) -> ChatSession | None:
    try:
        return crud.get_session(db, uuid.UUID(session_id)) if session_id else None
    except ValueError:
        return None


def _resolve_session(db: Session, request: ChatRequest, character_key: str, chapters: list[int]) -> ChatSession:
    """세션은 장·대화 상대 선택에 묶인다. 세션이 없거나 작품·인물(쉼표로 이은 id)·장이 달라졌으면 새로 만든다."""
    session = _get_session(db, request.session_id)
    if (
        session is not None
        and session.book_id == request.book_id
        and session.character_id == character_key
        and sorted(set(session.chapters)) == chapters
    ):
        return session
    return crud.create_session(db, request.book_id, character_key, chapters)


# 관계 카드 끝의 "Evidence: WN-02-001, WN-02-007" — 카드가 근거면 이 원문 문단으로 이어 준다.
# 발췌에서 문단이 시작하는 자리(줄 맨 앞의 번호). 번호와 본문을 나눌 때 쓴다.
PARAGRAPH_START = re.compile(r"^\[([A-Z]+(?:-REL)?-\d{2}-\d{3})\]", re.MULTILINE)
EVIDENCE_REF = re.compile(r"(?<![A-Z-])([A-Z]+-\d{2}-\d{3})")


def _paragraph_ids(excerpt: str) -> list[str]:
    """발췌의 문단 번호. 관계 카드(…-REL-…)는 원문 보기에서 열 수 없으니 카드가 가리키는 원문 문단 번호로 바꾼다."""
    ids = PARAGRAPH_ID.findall(excerpt)
    if not any("-REL-" in item for item in ids):
        return ids
    refs = [item for item in EVIDENCE_REF.findall(excerpt) if "-REL-" not in item]
    return list(dict.fromkeys([item for item in ids if "-REL-" not in item] + refs))


def _build_evidence(results: list[dict], chapters: list[int], titles: dict[int, str]) -> list[Evidence]:
    """검색 결과를 발췌 단위 근거로 편다. 선택하지 않은 장의 발췌는 버린다(스포일러 이중 방어).

    Args:
        results: 검색 서비스의 results.
        chapters: 선택된 장 번호.
        titles: 장 번호 → 한국어 장 제목.

    Returns:
        최대 MAX_EVIDENCE 개의 근거.
    """
    evidence = []
    for result in results:
        chapter = result.get("chapter")
        if chapter not in chapters:
            continue
        if len(evidence) == MAX_EVIDENCE:
            break
        excerpt = (result.get("excerpt") or "").strip()[:MAX_EXCERPT_CHARS]
        if not excerpt:
            continue
        evidence.append(
            Evidence(
                chapter=chapter,
                chapter_title=titles[chapter],
                excerpt=excerpt,
                paragraph_ids=_paragraph_ids(excerpt),
            )
        )
    return evidence


def _question_with_passages(question: str, evidence: list[Evidence], note: str = "") -> str:
    if evidence:
        passages = "\n\n".join(f"({item.chapter_title}) {item.excerpt}" for item in evidence)
    else:
        passages = "(주어진 대목이 없습니다. 기억나는 것이 없다고 답해야 합니다.)"
    middle = f"{note}\n\n" if note else ""
    return f"[기억나는 대목]\n{passages}\n\n{middle}[독자의 질문]\n{question}"


# 연결어미 바로 뒤 쉼표는 한국어 AI 글의 대표 흔적이다 (im-not-ai C-11). 해석 문장에서만 지운다.
_COMMA_AFTER_ENDING = re.compile(r"(며|면서|지만|는데|고|어서|아서),\s")


def _plain(text: str) -> str:
    return _COMMA_AFTER_ENDING.sub(r"\1 ", text.strip())


def _answer_or_retry(llm: LlmPort, messages: list[dict], raw: str) -> dict:
    """답을 풀고, 비었으면 reply 를 강제해 한 번만 다시 부른다. 다시 불러도 실패하면 다시 물어 달라는 답을 쓴다."""
    answer = _parse_answer(raw)
    if answer["reply"] != EMPTY_ANSWER_REPLY:
        return answer
    try:
        return _parse_answer(llm.complete(messages, json_mode=True, temperature=0.7, schema=ANSWER_SCHEMA))
    except ExternalServiceError as exc:  # 스키마를 받지 않는 모델 서버여도 대화는 이어 간다
        logger.warning("빈 답 다시 부르기 실패(%s)", type(exc).__name__)
        return answer


def _parse_answer(raw: str) -> dict:
    """모델 출력(JSON)을 reply·interpretation·status 로 푼다.

    - JSON 이 아닌 평문이면 그 문장을 답으로 쓴다.
    - JSON 이 끊겼으면 지금까지 온 reply 를 쓴다.
    - 비었거나 reply 가 없는 JSON(예: "{}")이면 원문을 보여 주지 않고 다시 물어 달라는 답으로 바꾼다.
    """
    text = raw.strip()
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if isinstance(data, dict) and isinstance(data.get("reply"), str) and data["reply"].strip():
        pass
    elif data is None and text and not text.startswith(("{", "[")):
        return {"reply": text, "interpretation": "", "status": "answered", "cited": []}
    else:
        partial = _partial_reply(text).strip() if data is None else ""
        if partial:
            return {"reply": partial, "interpretation": "", "status": "answered", "cited": []}
        return {"reply": EMPTY_ANSWER_REPLY, "interpretation": "", "status": "insufficient_evidence", "cited": []}
    interpretation = data.get("interpretation")
    status = data.get("status")
    cited = data.get("evidenceIds")
    return {
        "reply": data["reply"].strip(),
        "interpretation": _plain(interpretation) if isinstance(interpretation, str) else "",
        "status": status if status in STATUSES else "answered",
        "cited": [item for item in cited if isinstance(item, str)] if isinstance(cited, list) else [],
    }


def _check_citations(answer: dict, evidence: list[Evidence]) -> dict:
    """모델이 낸 evidenceIds 를 이번에 실제로 찾은 근거의 문단 번호와 대조한다.

    - 찾은 근거에 없는 번호(지어낸 번호, 고르지 않은 장의 번호)는 버린다.
    - "answered" 인데 확인된 인용이 하나도 없으면 원문으로 확인할 수 없는 답이므로 "insufficient_evidence" 로 낮춘다.
    - 결과는 cited_ids(확인된 번호)와 검색 기록에 붙일 cite 단계로 돌려준다.

    Args:
        answer: _parse_answer 결과(cited 에 모델이 낸 번호).
        evidence: 이번 질문에서 찾아 모델에게 준 근거.

    Returns:
        reply·interpretation·status·cited_ids·cite 를 가진 답.
    """
    allowed = {pid for item in evidence for pid in (*item.paragraph_ids, *PARAGRAPH_ID.findall(item.excerpt))}
    cited = list(dict.fromkeys(_normalize_id(item) for item in answer.get("cited", []) if _normalize_id(item)))
    valid = [item for item in cited if item in allowed]
    dropped = [item for item in cited if item not in allowed]
    status = answer["status"]
    parts = [f"모델이 낸 번호 {len(cited)}개 중 {len(valid)}개가 찾은 근거와 일치"]
    if dropped:
        parts.append(f"근거에 없는 번호 {len(dropped)}개 제외({', '.join(dropped[:3])})")
    if status == "answered" and not valid:
        status = "insufficient_evidence"
        parts.append("확인된 인용이 없어 '근거 부족'으로 표시")
    cite = {"step": "cite", "detail": ", ".join(parts)}
    if valid:
        cite["citedIds"] = valid
    return {
        "reply": answer["reply"],
        "interpretation": answer["interpretation"],
        "status": status,
        "cited_ids": valid,
        "cite": cite,
    }


def _normalize_id(value: str) -> str:
    """"[wn-02-013]" 같은 표기를 "WN-02-013" 으로 맞춘다. 번호 꼴이 아니면 빈 문자열."""
    text = value.strip().strip("[]").strip().upper()
    return text if re.fullmatch(r"[A-Z]+(?:-REL)?-\d{2}-\d{3}", text) else ""


def _partial_reply(text: str) -> str:
    """스트리밍 중인 JSON 조각에서 지금까지 온 reply 값을 꺼낸다. 덜 온 이스케이프는 다음 조각까지 미룬다."""
    start = REPLY_START.search(text)
    if start is None:
        return ""
    try:
        reply = json.loads(f'"{REPLY_BODY.match(text, start.end())[0]}"', strict=False)
    except ValueError:
        return ""
    # 이모지처럼 \uXXXX 두 개로 오는 글자는 앞 절반만 왔으면 빼 둔다.
    return reply[:-1] if reply and "\ud800" <= reply[-1] <= "\udbff" else reply
