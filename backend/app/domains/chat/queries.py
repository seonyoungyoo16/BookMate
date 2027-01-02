"""한국어 질문을 영어 원문 검색어로 바꾼다. service._prepare 가 호출한다.

원문은 1인칭 소설이라 서술자가 이름 없이 "I"로 나온다. 질문의 "당신"과 서술자 이름을 그대로 옮기면 정답 문단과 낱말이
겹치지 않아 순위가 밀린다. 번역은 모델이 하고, 누가 누구인지 바꿔 쓰는 일은 작은 모델이 자주 틀려서 코드가 한다.
"""
import re

from app.domains.chat.ports import LlmPort

# 1인칭 서술자. 여기에 없는 작품은 서술자 이름을 바꾸지 않는다. {작품: 인물 ID}
NARRATORS = {"white-nights": "dreamer", "notes-from-underground": "underground-man"}
# 검색어마다의 비중. 인물을 풀어 쓴 질문을 낱말 검색어보다 두 배로 본다 (eval/search_eval.py 로 정함).
KEYWORD_WEIGHT, RESOLVED_WEIGHT = 1.0, 2.0

KEYWORD_PROMPT = (
    "Rewrite the Korean reader's question to a novel's first-person narrator as a short English search "
    "query for finding the relevant passages in the English text of the novel. Use concrete words likely "
    "to appear in the text (feelings, people, places, actions). Do not include the book title or author. "
    "Output only the query, no quotes, at most 12 words."
)
RESOLVE_PROMPT = (
    "Translate a reader's Korean question into one natural English question, used to search a novel told in the first person. "
    "The narrator of the novel is \"I\" in the text, so always write the narrator as I/me/my. "
    "The question is spoken to one character: write that character's name instead of 당신/너, also when the Korean sentence has no subject. "
    "Keep every detail, use the given English names, do not answer the question. Output only the English question."
)
# 이 앱에 없는 소설로 든 예시 (이름과 대명사를 풀어 쓰는 방법만 보여 준다)
RESOLVE_EXAMPLES = (
    ("에이해브 (Captain Ahab)", "갑판에서 이스마엘이 당신에게 뭐라고 했어요?", "What did I say to Captain Ahab on the deck?"),
    ("퀴퀘그 (Queequeg)", "그 사람이 여관에 들어왔을 때 무엇을 하고 있었어?", "What was Queequeg doing when I came into the inn?"),
    ("이스마엘 (Ishmael)", "에이해브 선장이 왜 무서우셨어요?", "Why was I afraid of Captain Ahab?"),
    ("스타벅 (Starbuck)", "이스마엘이 잠든 사이 갑판에 낯선 배가 다가와서 무슨 일이 있었는지 아세요?", "What happened when a strange ship came near the deck while I was asleep?"),
    ("스타벅 (Starbuck)", "선장이 화를 낼 때 당신은 어떻게 했나요?", "What did Starbuck do when the captain got angry?"),
)
# "~했는지 아세요?"의 앞머리. 찾을 장면이 아니라서 뺀다.
DO_YOU_KNOW = re.compile(r"^(?:do|does|did) [^,?]{1,60}? (?:know|remember) (?=(?:what|who|whom|whose|why|how|where|when|which)\b)", re.IGNORECASE)
AFTER_VERB = r"to|with|at|from|for|of|about|by|show|shows|showed|tell|told|ask|asked|give|gave|call|called|visit|visited"


def search_queries(llm: LlmPort, question: str, book: dict, speakers: list[dict], last_chapter: int) -> tuple[list[str], list[float]]:
    """영어 검색어 두 개와 비중을 만든다: 짧은 낱말 검색어, 인물을 풀어 쓴 질문.

    Args:
        llm: 검색어를 만들 모델.
        question: 독자의 한국어 질문.
        book: book.json 내용.
        speakers: 질문을 받는 인물들.
        last_chapter: 독자가 고른 마지막 장. 그때까지 안 나온 인물과 밝혀지지 않은 이름은 쓰지 않는다.

    Returns:
        (검색어 목록, 비중 목록). 모델이 빈 답을 내면 그 자리에 한국어 질문을 쓴다.
    """
    keywords = llm.complete([{"role": "system", "content": KEYWORD_PROMPT}, {"role": "user", "content": question}]).strip()
    messages = [{"role": "system", "content": RESOLVE_PROMPT}]
    for name, asked, answer in RESOLVE_EXAMPLES:
        messages += [{"role": "user", "content": _request("이스마엘 (Ishmael)", name, "", asked)}, {"role": "assistant", "content": answer}]
    narrator = NARRATORS.get(book["id"], "")
    here = [item for item in book.get("characters", []) if item.get("firstChapter", 1) <= last_chapter]
    ids = {item["id"] for item in speakers}
    messages.append({"role": "user", "content": _request(
        next((_label(item, last_chapter) for item in here if item["id"] == narrator), ""),
        ", ".join(_label(item, last_chapter) for item in here if item["id"] in ids),
        ", ".join(_label(item, last_chapter) for item in here if item["id"] not in ids | {narrator}),
        question,
    )})
    translated = llm.complete(messages).strip().strip('"')
    resolved = resolve_people(translated, narrator, [item for item in here if item["id"] in ids], last_chapter)
    return [keywords or question, resolved or question], [KEYWORD_WEIGHT, RESOLVED_WEIGHT]


def resolve_people(text: str, narrator: str, speakers: list[dict], last_chapter: int) -> str:
    """영어 질문에서 서술자 이름은 I/me/my 로, you 는 말하는 인물로 바꾸고 "아세요?"의 앞머리는 뺀다.

    이름이 아직 밝혀지지 않은 인물이면 you 를 그대로 둔다.
    """
    text = DO_YOU_KNOW.sub("", text)
    if narrator:
        name = re.escape(english_name(narrator).removeprefix("the "))
        text = re.sub(rf"\b(?:the )?{name}['’]s\b", "my", text, flags=re.IGNORECASE)
        text = re.sub(rf"\b({AFTER_VERB}) (?:the )?{name}\b", r"\1 me", text, flags=re.IGNORECASE)
        text = re.sub(rf"(?<!\ba )\b(?:the )?{name}\b", "I", text, flags=re.IGNORECASE)  # "a dreamer"는 이름이 아니다
    if not speakers or any(_hidden(item, last_chapter) for item in speakers):
        return text
    if [item["id"] for item in speakers] == [narrator]:
        who, whom, whose, verbs = "I", "me", "my", {"are": "am", "were": "was"}
    else:
        who = whom = " and ".join(english_name(item["id"]) for item in speakers)
        whose = f"{who}'s"
        verbs = {"are": "is", "were": "was", "do": "does", "have": "has"} if len(speakers) == 1 else {}
    text = re.sub(r"\byour\b", whose, text, flags=re.IGNORECASE)
    text = re.sub(r"\byourself\b", whom, text, flags=re.IGNORECASE)
    text = re.sub(rf"\b({AFTER_VERB}) you\b", lambda match: f"{match[1]} {whom}", text, flags=re.IGNORECASE)
    text = re.sub(r"\byou['’]re\b", "you are", text, flags=re.IGNORECASE)
    text = re.sub(
        r"\b(are|were|do|have) you\b", lambda match: f"{_like(match[1], verbs.get(match[1].lower(), match[1]))} {who}", text, flags=re.IGNORECASE
    )
    text = re.sub(r"\byou (are|were|do|have)\b", lambda match: f"{who} {verbs.get(match[1].lower(), match[1])}", text, flags=re.IGNORECASE)
    return re.sub(r"\byou\b", who, text, flags=re.IGNORECASE)


def english_name(character_id: str) -> str:
    """인물 ID 로 영어 이름을 만든다: liza → Liza, new-lodger → the new lodger."""
    return f"the {character_id.replace('-', ' ')}" if "-" in character_id else character_id.capitalize()


def _hidden(character: dict, last_chapter: int) -> bool:
    return str(last_chapter) in character.get("earlyNames", {})


def _label(character: dict, last_chapter: int) -> str:
    """번역할 때 참고할 이름. 이름이 아직 밝혀지지 않았으면 그때의 호칭만 알려 준다."""
    if _hidden(character, last_chapter):
        return character["earlyNames"][str(last_chapter)]
    return f"{character['name']} ({english_name(character['id'])})"


def _request(narrator: str, spoken_to: str, others: str, question: str) -> str:
    rows = [("Narrator", narrator), ("Spoken to", spoken_to), ("Other characters", others), ("Question", question)]
    return "\n".join(f"{key}: {value}" for key, value in rows if value)


def _like(original: str, word: str) -> str:
    return word.capitalize() if original[:1].isupper() else word
