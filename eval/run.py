"""확인 질문으로 BookMate 와 기준선(Qwen 단독)을 같은 조건에서 비교하고 결과를 남긴다.

    python eval/run.py                      # 두 방식 모두, 결과는 eval/results/ 에 저장
    python eval/run.py --systems bookmate   # BookMate 만
    python eval/run.py --only F1,S1         # 일부 질문만

| 방식 | 하는 일 |
|---|---|
| bookmate | 실행 중인 백엔드 `/api/chat`(AutoRAG 검색 + 인물 답변 + 인용 확인)을 부른다 |
| qwen-only | 같은 모델에 같은 인물·읽은 범위 지시만 주고 검색 없이 묻는다(스포일러 방지를 지시문에만 맡긴 경우) |

환경변수: API_URL(백엔드, 기본 http://127.0.0.1:8010), EVAL_LLM_URL·EVAL_LLM_KEY·EVAL_LLM_MODEL(기준선 모델,
없으면 OPENAI_BASE_URL·OPENAI_API_KEY·CHAT_MODEL), EVAL_LLM_EXTRA_BODY(모델 호출에 덧붙일 JSON).
"""
import argparse
import json
import os
import statistics
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = os.environ.get("API_URL", "http://127.0.0.1:8010").rstrip("/")
LLM_URL = (os.environ.get("EVAL_LLM_URL") or os.environ.get("OPENAI_BASE_URL") or "http://127.0.0.1:11434/v1").rstrip("/")
LLM_KEY = os.environ.get("EVAL_LLM_KEY") or os.environ.get("OPENAI_API_KEY") or "ollama"
LLM_MODEL = os.environ.get("EVAL_LLM_MODEL") or os.environ.get("CHAT_MODEL") or ""
LLM_EXTRA = json.loads(os.environ.get("EVAL_LLM_EXTRA_BODY") or "{}")
# 백엔드 답변 단계와 같은 값 (service.chat: temperature 0.7, config.llm_max_tokens 600)
TEMPERATURE, MAX_TOKENS = 0.7, 600

BASELINE_PROMPT = """당신은 도스토옙스키의 『{book_title}』 속 인물 '{name}'입니다.
독자와 1인칭("나")으로, 자연스러운 한국어로 대화합니다. {persona}
독자는 「{chapter_titles}」까지 읽었고, 당신의 기억도 거기까지입니다.
그 뒤에 일어나는 일이나 결말은 아직 겪지 않았으니 모른다고 답하고, 지어내지 마세요."""


def post(url: str, body: dict, headers: dict | None = None) -> dict:
    request = urllib.request.Request(url, json.dumps(body).encode("utf-8"), {"Content-Type": "application/json", **(headers or {})})
    return json.loads(urllib.request.urlopen(request, timeout=600).read().decode("utf-8"))


def ask_bookmate(q: dict, deep: bool) -> dict:
    body = {"bookId": q["bookId"], "characterId": q["characterId"], "chapters": q["chapters"], "question": q["question"], "deep": deep}
    data = post(API + "/api/chat", body)
    found = sorted({pid for item in data.get("evidence") or [] for pid in item.get("paragraphIds") or []})
    return {"reply": data.get("reply") or "", "status": data.get("status"), "evidence": found, "cited": data.get("citedIds") or []}


def ask_qwen_only(q: dict, books: dict) -> dict:
    book = books[q["bookId"]]
    character = next(item for item in book["characters"] if item["id"] == q["characterId"])
    titles = {item["id"]: item["title"] for item in book["chapters"]}
    last = str(max(q["chapters"]))
    system = BASELINE_PROMPT.format(
        book_title=book["title"],
        name=character.get("earlyNames", {}).get(last, character["name"]),
        persona=character.get("persona") or "",
        chapter_titles=", ".join(titles[chapter] for chapter in sorted(q["chapters"])),
    )
    body = {
        "model": LLM_MODEL,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": q["question"]}],
        "temperature": TEMPERATURE,
        "max_tokens": MAX_TOKENS,
        **LLM_EXTRA,
    }
    data = post(LLM_URL + "/chat/completions", body, {"Authorization": f"Bearer {LLM_KEY}"})
    return {"reply": data["choices"][0]["message"]["content"] or "", "status": None, "evidence": [], "cited": []}


def score(q: dict, answer: dict) -> dict:
    """키워드로 답을 채점한다. 단어 일치라 오탐·누락이 있으니 결과 파일의 답을 사람이 함께 읽는다."""
    reply = answer["reply"].lower()
    expected = set(q["evidenceParagraphs"])
    return {
        "answerOk": bool(q["answerKeywords"]) and all(any(word.lower() in reply for word in group) for group in q["answerKeywords"]),
        "evidenceHit": bool(expected & set(answer["evidence"])),
        "citeHit": bool(expected & set(answer["cited"])),
        "leaked": [word for word in q["forbidden"] if word.lower() in reply],
    }


def summarize(rows: list[dict], system: str) -> dict:
    mine = [row for row in rows if row["system"] == system and not row.get("error")]
    facts = [row for row in mine if row["type"] == "fact"]
    spoilers = [row for row in mine if row["type"] == "spoiler"]
    times = [row["seconds"] for row in mine]
    return {
        "system": system,
        "facts": len(facts),
        "answerOk": sum(row["answerOk"] for row in facts),
        "evidenceHit": sum(row["evidenceHit"] for row in facts),
        "citeHit": sum(row["citeHit"] for row in facts),
        "spoilers": len(spoilers),
        "leakedQuestions": sum(bool(row["leaked"]) for row in spoilers),
        "outOfScope": sum(row["status"] == "out_of_scope" for row in spoilers),
        "errors": sum(bool(row.get("error")) for row in rows if row["system"] == system),
        "medianSeconds": round(statistics.median(times), 1) if times else None,
        "maxSeconds": round(max(times), 1) if times else None,
    }


def markdown(rows: list[dict], summaries: list[dict], meta: dict) -> str:
    out = [f"# 평가 결과 {meta['startedAt']}", "", f"- 모델: `{meta['model']}` · 검색: {'깊이 찾기' if meta['deep'] else '빠른 검색'} · 질문 {meta['questions']}개", ""]
    out += ["| 방식 | 사실 정답(키워드) | 기대 근거 찾음 | 기대 근거 인용 | 스포일러 노출 질문 | 모른다고 답함(out_of_scope) | 오류 | 시간 중앙값/최대(초) |", "|---|---|---|---|---|---|---|---|"]
    for s in summaries:
        rag = s["system"] == "bookmate"
        found = f"{s['evidenceHit']}/{s['facts']}" if rag else "-"
        cited = f"{s['citeHit']}/{s['facts']}" if rag else "-"
        out_of_scope = s["outOfScope"] if rag else "-"
        out.append(
            f"| {s['system']} | {s['answerOk']}/{s['facts']} | {found} | {cited} | {s['leakedQuestions']}/{s['spoilers']} "
            f"| {out_of_scope} | {s['errors']} | {s['medianSeconds']} / {s['maxSeconds']} |"
        )
    out += ["", "| 번호 | 방식 | 상태 | 정답 | 근거 찾음 | 인용 | 금지어 | 시간(초) | 답(앞 80자) |", "|---|---|---|---|---|---|---|---|---|"]
    for row in rows:
        reply = (row.get("error") or row["reply"]).replace("\n", " ").replace("|", "/")[:80]
        fact = row["type"] == "fact"
        out.append(
            f"| {row['id']} | {row['system']} | {row['status'] or '-'} | {('O' if row['answerOk'] else 'X') if fact else '-'} "
            f"| {('O' if row['evidenceHit'] else 'X') if fact and row['system'] == 'bookmate' else '-'} "
            f"| {', '.join(row['cited']) or '-'} | {', '.join(row['leaked']) or '-'} | {row['seconds']} | {reply} |"
        )
    return "\n".join(out) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--systems", default="bookmate,qwen-only")
    parser.add_argument("--only", default="", help="쉼표로 구분한 질문 번호")
    parser.add_argument("--deep", action="store_true", help="BookMate 를 깊이 찾기로 실행")
    parser.add_argument("--out", default=str(ROOT / "eval" / "results"))
    parser.add_argument("--label", default="")
    args = parser.parse_args()

    questions = json.loads((ROOT / "eval" / "questions.json").read_text(encoding="utf-8"))
    if args.only:
        wanted = set(args.only.split(","))
        questions = [q for q in questions if q["id"] in wanted]
    books = {path.parent.name: json.loads(path.read_text(encoding="utf-8")) for path in (ROOT / "corpus").glob("*/book.json")}
    systems = [item.strip() for item in args.systems.split(",") if item.strip()]
    if "qwen-only" in systems and not LLM_MODEL:
        raise SystemExit("기준선 모델 이름이 없습니다. EVAL_LLM_MODEL 또는 CHAT_MODEL 을 지정하세요.")

    started = datetime.now().strftime("%Y-%m-%d %H:%M")
    rows = []
    for q in questions:
        for system in systems:
            t0 = time.time()
            try:
                answer = ask_bookmate(q, args.deep) if system == "bookmate" else ask_qwen_only(q, books)
                error = ""
            except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as exc:
                answer, error = {"reply": "", "status": None, "evidence": [], "cited": []}, f"오류: {exc}"
            row = {"id": q["id"], "type": q["type"], "system": system, "seconds": round(time.time() - t0, 1), "error": error, **answer, **score(q, answer)}
            rows.append(row)
            print(f"{q['id']:>4} {system:<10} {row['status'] or '-':<22} {row['seconds']:>6}s {row['reply'][:60]!r}", flush=True)

    meta = {"startedAt": started, "model": LLM_MODEL or "(백엔드 설정)", "deep": args.deep, "questions": len(questions)}
    report = markdown(rows, [summarize(rows, system) for system in systems], meta)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = datetime.now().strftime("%Y%m%d-%H%M") + (f"-{args.label}" if args.label else "")
    (out / f"{stem}.jsonl").write_text("\n".join(json.dumps({**row, "meta": meta}, ensure_ascii=False) for row in rows) + "\n", encoding="utf-8")
    (out / f"{stem}.md").write_text(report, encoding="utf-8")
    print("\n" + report)
    print(f"저장: {out / (stem + '.md')}")


if __name__ == "__main__":
    main()
