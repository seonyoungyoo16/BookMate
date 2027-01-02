"""기존 검색(rag)과 검색+인물 관점 자료(ontology: 온톨로지, 문단별 아는 인물 표)의 실제 답을 비교한다.

질문마다 검색은 한 번만 하고, 같은 근거·모델·설정으로 두 방식의 답을 번갈아 만든다. 답은 서비스 코드(service)를
그대로 거친다. 실행 방법과 채점 기준은 eval/README.md 참고.
"""
import argparse
import json
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.config import settings  # noqa: E402
from app.db import Base  # noqa: E402
from app.domains.chat import service  # noqa: E402
from app.domains.chat.adapters.autorag import AutoRagSearch  # noqa: E402
from app.domains.chat.adapters.knowledge import KNOWLEDGE_FILES, CombinedPerspectives, load_knowledge  # noqa: E402
from app.domains.chat.adapters.llm import OpenAiLlm  # noqa: E402
from app.domains.chat.adapters.ontology import load_perspectives  # noqa: E402
from app.domains.chat.schemas import ChatRequest  # noqa: E402

SYSTEMS = ("rag", "ontology")


class CountingLlm(OpenAiLlm):
    """답변 호출의 토큰 수를 함께 남기는 LLM 어댑터."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        create = self._client.chat.completions.create
        self.usage = (0, 0)

        def counted(**call):
            response = create(**call)
            if response.usage:
                self.usage = (response.usage.prompt_tokens, response.usage.completion_tokens)
            return response

        self._client.chat.completions.create = counted


def ask(turn, llm) -> dict:
    """준비된 질문 한 번에 서비스와 같은 방식으로 답을 만든다."""
    answers, tokens = [], [0, 0]
    started = time.perf_counter()
    for character in turn.speakers:
        raw = llm.complete(service._speaker_messages(turn, character, answers), json_mode=True, temperature=0.7)
        answers.append(service._check_citations(service._parse_answer(raw), turn.evidence))
        tokens = [total + used for total, used in zip(tokens, llm.usage)]
    return {
        "seconds": round(time.perf_counter() - started, 1),
        "promptTokens": tokens[0],
        "completionTokens": tokens[1],
        "answers": [
            {"characterId": item["id"], **service._fields(answer), "cite": answer["cite"]["detail"]}
            for item, answer in zip(turn.speakers, answers)
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", default=str(ROOT / "eval" / "ontology_cases.json"))
    parser.add_argument("--only", default="", help="쉼표로 이은 사례 번호")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--out", required=True, help="결과 jsonl 경로(있으면 이어 쓴다)")
    args = parser.parse_args()
    cases = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    only = {item for item in args.only.split(",") if item}

    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    corpus = str(ROOT / "corpus")
    books = service.load_books(corpus)
    port = CombinedPerspectives([load_perspectives(corpus), *(load_knowledge(corpus, file) for file in KNOWLEDGE_FILES)])
    search = AutoRagSearch(settings.autorag_url)
    llm = CountingLlm(
        settings.openai_api_key, settings.openai_base_url, settings.chat_model, settings.llm_extra_body,
        max_tokens=settings.llm_max_tokens,
    )
    with open(args.out, "a", encoding="utf-8", newline="\n") as out:
        for case in cases:
            if only and case["id"] not in only:
                continue
            request = ChatRequest(
                book_id=case.get("bookId", "white-nights"), character_ids=case["characterIds"], chapters=case["chapters"], question=case["question"]
            )
            with Session(engine) as db:
                turn = service._prepare(db, request, books, search, llm, port)
                contexts = turn.perspectives
                for index in range(args.repeat):
                    # 앞뒤 순서가 시간에 주는 영향을 줄이려고 번갈아 먼저 묻는다.
                    for system in SYSTEMS if index % 2 == 0 else reversed(SYSTEMS):
                        turn.perspectives = contexts if system == "ontology" else {}
                        row = {
                            "id": case["id"], "system": system, "run": index + 1, "question": case["question"],
                            "chapters": case["chapters"], "model": settings.chat_model,
                            "at": datetime.now().isoformat(timespec="seconds"),
                            "evidenceIds": sorted({pid for item in turn.evidence for pid in item.paragraph_ids}),
                            "perspectives": {
                                key: [item.claim for item in value.perspectives] for key, value in contexts.items()
                            } if system == "ontology" else {},
                            "note": next((s["detail"] for s in turn.trace if s["step"] == "perspective"), "") if system == "ontology" else "",
                            **ask(turn, llm),
                        }
                        out.write(json.dumps(row, ensure_ascii=False) + "\n")
                        out.flush()
                        print(case["id"], system, index + 1, row["seconds"], [a["status"] for a in row["answers"]], flush=True)


def summary(path: str) -> dict:
    """방식별 시간·토큰 중앙값과 상태 수. 답의 내용은 사람이 읽고 판정한다."""
    rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()]
    result = {}
    for system in SYSTEMS:
        own = [row for row in rows if row["system"] == system]
        answers = [answer for row in own for answer in row["answers"]]
        result[system] = {
            "answers": len(answers),
            "answered": sum(answer["status"] == "answered" for answer in answers),
            "cited": sum(bool(answer["cited_ids"]) for answer in answers),
            **{key: statistics.median(row[key] for row in own) for key in ("seconds", "promptTokens", "completionTokens")},
        }
    return result


if __name__ == "__main__":
    main()
