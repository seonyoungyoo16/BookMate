"""정답이 적힌 문단을 검색이 찾는지만 잰다. 인물의 답은 만들지 않는다.

영어 검색어 만들기(모델 1회) → 검색 → 근거 자르기까지 서비스 코드(service._prepare)를 그대로 거친다.

    python eval/search_eval.py --label before                 # 질문 전부
    python eval/search_eval.py --sets tune --label query      # 일부 묶음만
    python eval/search_eval.py --reuse 이전결과.jsonl          # 이전 실행의 영어 검색어를 그대로 써서 검색만 비교

환경변수: AUTORAG_URL, OPENAI_BASE_URL, OPENAI_API_KEY, CHAT_MODEL. 실행 방법과 지표는 eval/README.md 참고.
"""
import argparse
import json
import re
import sys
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
from app.domains.chat.adapters.llm import OpenAiLlm  # noqa: E402
from app.domains.chat.schemas import ChatRequest  # noqa: E402

MIN_SHARE = 0.5  # 문단 글자의 절반 이상이 모델에게 넘어가야 원문을 찾은 것으로 센다
CANDIDATES = re.compile(r"범위 안 (\d+)개")


class RecordingSearch(AutoRagSearch):
    """검색 서비스가 돌려준 원래 결과를 함께 남긴다."""

    last: dict = {}

    def search(self, queries, book_id, chapters, deep):
        self.last = super().search(queries, book_id, chapters, deep)
        return self.last


class FixedQuery:
    """이전 실행의 영어 검색어를 그대로 돌려주는 LLM 자리."""

    model = "이전 검색어"

    def __init__(self, query: str):
        self._query = query

    def complete(self, *_args, **_kwargs) -> str:
        return self._query


def load_cases(sets: set[str]) -> list[dict]:
    """검색 질문(tune·check)과 기존 확인 질문의 사실 질문(facts)·스포일러 질문(spoilers)을 모은다."""
    cases = json.loads((ROOT / "eval" / "search_cases.json").read_text(encoding="utf-8"))
    for item in json.loads((ROOT / "eval" / "questions.json").read_text(encoding="utf-8")):
        cases.append({**item, "set": "facts" if item["type"] == "fact" else "spoilers"})
    return [case for case in cases if not sets or case["set"] in sets]


def paragraphs(book_id: str) -> dict[str, str]:
    """작품의 모든 원문 문단. {문단 번호: 본문}"""
    found = {}
    for path in sorted((ROOT / "corpus" / book_id).glob("ch*/text.md")):
        for block in re.split(r"\n\s*\n", path.read_text(encoding="utf-8")):
            if match := service.PARAGRAPH_LINE.match(block.strip()):
                found[match[1]] = match[2]
    return found


def share(paragraph: str, excerpts: list[str]) -> float:
    """문단 글자 중 발췌들에 실제로 들어 있는 비율. 번호 없이 잘린 조각도 센다."""
    flat = [re.sub(r"\s+", " ", excerpt) for excerpt in excerpts]
    pieces = [piece for piece in re.split(r"(?<=[.?!])\s+", re.sub(r"\s+", " ", paragraph)) if piece]
    total = sum(map(len, pieces))
    return sum(len(piece) for piece in pieces if any(piece in text for text in flat)) / total if total else 0.0


def measure(case: dict, turn, raw: dict, texts: dict[str, str]) -> dict:
    """한 질문의 결과: 단계마다 정답 문단이 남아 있는지와, 읽은 범위 밖 문단이 섞였는지."""
    gold, allowed = case["evidenceParagraphs"], set(case["chapters"])
    results = raw.get("results", [])
    given = [item.excerpt for item in turn.evidence]
    ids = {pid for item in turn.evidence for pid in item.paragraph_ids}
    every_id = {pid for text in [*given, *(item["excerpt"] for item in results)] for pid in service.EVIDENCE_REF.findall(text)}
    outside = {pid for pid in every_id if int(pid.split("-")[-2]) not in allowed}
    outside |= {f"chapter {item['chapter']}" for item in results if item["chapter"] not in allowed}
    # 번호 없이 잘린 조각에 범위 밖 원문이 섞였는지도 본문으로 확인한다.
    outside |= {
        pid for pid, text in texts.items()
        if int(pid.split("-")[-2]) not in allowed and len(text) > 80 and share(text, [item["excerpt"] for item in results]) >= MIN_SHARE
    }
    return {
        "candidates": [int(found[1]) for step in raw.get("trace", []) if (found := CANDIDATES.search(step.get("detail", "")))],
        "searched": any(share(texts[pid], [item["excerpt"] for item in results]) >= MIN_SHARE for pid in gold),
        "text": any(share(texts[pid], given) >= MIN_SHARE for pid in gold),
        "hit": bool(set(gold) & ids),
        "outside": sorted(outside),
        "evidenceIds": sorted(ids),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sets", default="", help="tune,check,facts,spoilers 중 쉼표로 고른다")
    parser.add_argument("--reuse", default="", help="영어 검색어를 가져올 이전 결과 jsonl")
    parser.add_argument("--out", default=str(ROOT / "eval" / "results"))
    parser.add_argument("--label", default="search")
    args = parser.parse_args()

    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    books = service.load_books(str(ROOT / "corpus"))
    texts = {book["id"]: paragraphs(book["id"]) for book in books}
    search = RecordingSearch(settings.autorag_url)
    llm = OpenAiLlm(
        settings.openai_api_key, settings.openai_base_url, settings.chat_model, settings.llm_extra_body,
        max_tokens=settings.llm_max_tokens,
    )
    reuse = {}
    if args.reuse:
        rows = map(json.loads, Path(args.reuse).read_text(encoding="utf-8").splitlines())
        reuse = {row["id"]: row["query"] for row in rows}

    rows = []
    for case in load_cases({item for item in args.sets.split(",") if item}):
        request = ChatRequest(
            book_id=case["bookId"], character_ids=[case["characterId"]], chapters=case["chapters"], question=case["question"]
        )
        with Session(engine) as db:
            turn = service._prepare(db, request, books, search, FixedQuery(reuse[case["id"]]) if reuse else llm)
        query = next(step["detail"].split(": ", 1)[1] for step in turn.trace if step["step"] == "query")
        row = {"id": case["id"], "set": case["set"], "question": case["question"], "query": query,
               **measure(case, turn, search.last, texts[case["bookId"]])}
        rows.append(row)
        print(f"{row['id']:>4} 후보 {row['candidates']} 검색 {row['searched']:d} 원문 {row['text']:d} 적중 {row['hit']:d} "
              f"범위 밖 {len(row['outside'])} | {query}", flush=True)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{datetime.now():%Y%m%d-%H%M}-{args.label}.jsonl"
    path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8")
    print("\n| 묶음 | 검색 결과 6개에 원문 | 모델에게 준 원문 | 근거 적중(관계 카드 포함) | 범위 밖 문단이 나온 질문 |\n|---|---|---|---|---|")
    for name in dict.fromkeys(row["set"] for row in rows):
        own = [row for row in rows if row["set"] == name]
        cells = [f"{sum(row[key] for row in own)}/{len(own)}" for key in ("searched", "text", "hit")]
        print(f"| {name} | {' | '.join(cells if name != 'spoilers' else ['-'] * 3)} | {sum(bool(row['outside']) for row in own)} |")
    print(f"저장: {path}")


if __name__ == "__main__":
    main()
