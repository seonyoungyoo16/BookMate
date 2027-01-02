"""문단마다 "이 일을 아는 인물"을 적은 표(JSON)의 읽기 전용 어댑터(PerspectivePort 구현).

온톨로지보다 단순하다. 누가 무엇을 느꼈는지는 다루지 않고, 인물이 알 수 없는 문단만 가려낸다.
"""
import json
from pathlib import Path

from app.domains.chat.adapters.ontology import ONTOLOGY_DIR, PARAGRAPH, OntologyError, read_source, squash
from app.domains.chat.ports import PerspectiveContext, PerspectivePort

# 작품마다 표 하나. 새 작품은 파일을 만들고 여기에 적는다.
KNOWLEDGE_FILES = tuple(ONTOLOGY_DIR / f"{book}-knowledge.json" for book in ("white-nights", "notes-from-underground"))
FRAGMENT_KEY_CHARS = 80  # 잘린 조각이 어느 문단인지 찾을 때 비교하는 길이


class KnowledgeMap:
    """한 작품의 문단별 아는 인물 표."""

    def __init__(self, book_id: str, paragraphs: dict[int, dict[str, str]], knows: dict[str, set[str]], hidden: dict[str, set[str]]):
        self.book_id = book_id
        self._paragraphs = {chapter: {pid: squash(text) for pid, text in items.items()} for chapter, items in paragraphs.items()}
        self._knows = knows  # 문단 → 아는 인물
        self._hidden = hidden  # 문단 → 자리에는 있었지만 적힌 속마음은 듣지 못한 인물

    def context(
        self, book_id: str, character_id: str, chapters: list[int], passages: dict[str, str]
    ) -> PerspectiveContext | None:
        """이 인물이 알 수 없는 문단을 돌려준다. 다루지 않는 작품·장이거나 가릴 것이 없으면 None."""
        covered = [chapter for chapter in chapters if chapter in self._paragraphs] if book_id == self.book_id else []
        ids = [pid for chapter in covered for pid in self._paragraphs[chapter]]
        unseen = frozenset(pid for pid in ids if character_id not in self._knows[pid])
        private = tuple(pid for pid in ids if pid in passages and character_id in self._hidden[pid])
        if not unseen and not private:
            return None
        return PerspectiveContext(
            chapter=covered[-1], perspectives=(), private_paragraph_ids=private, unseen_paragraph_ids=unseen
        )

    def locate(self, book_id: str, chapter: int, text: str) -> str | None:
        """번호 없이 문단 중간부터 잘린 조각이 어느 문단인지 원문에서 찾는다. 하나로 정해지지 않으면 None."""
        key = squash(text)[:FRAGMENT_KEY_CHARS]
        if book_id != self.book_id or not key:
            return None
        found = [pid for pid, original in self._paragraphs.get(chapter, {}).items() if key in original]
        return found[0] if len(found) == 1 else None


class CombinedPerspectives:
    """온톨로지의 관점과 작품별 표를 합친다. 하나라도 모른다고 한 문단은 가린다."""

    def __init__(self, ports: list[PerspectivePort]):
        self._ports = ports

    def context(
        self, book_id: str, character_id: str, chapters: list[int], passages: dict[str, str]
    ) -> PerspectiveContext | None:
        found = [port.context(book_id, character_id, chapters, passages) for port in self._ports]
        contexts = [item for item in found if item is not None]
        if not contexts:
            return None
        main = next((item for item in contexts if item.perspectives), contexts[0])
        return PerspectiveContext(
            chapter=main.chapter,
            perspectives=main.perspectives,
            private_paragraph_ids=tuple(sorted({pid for item in contexts for pid in item.private_paragraph_ids})),
            unseen_paragraph_ids=frozenset().union(*(item.unseen_paragraph_ids for item in contexts)),
        )

    def locate(self, book_id: str, chapter: int, text: str) -> str | None:
        return next((pid for port in self._ports if (pid := port.locate(book_id, chapter, text))), None)


def load_knowledge(corpus_dir: str, file: Path) -> KnowledgeMap:
    """한 작품의 표를 읽고 원문·인물과 맞는지 확인한다. 빠지거나 겹친 문단이 하나라도 있으면 OntologyError."""
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
        book_id = data["bookId"]
        folder = Path(corpus_dir) / book_id
        people = {item["id"] for item in json.loads((folder / "book.json").read_text(encoding="utf-8"))["characters"]}
        paragraphs: dict[int, dict[str, str]] = {}
        knows: dict[str, set[str]] = {}
        hidden: dict[str, set[str]] = {}
        for item in data["chapters"]:
            chapter = item["chapter"]
            texts = dict(PARAGRAPH.findall(read_source(folder / f"ch{chapter:02d}" / "text.md", item["sourceBlob"])))
            order, covered = list(texts), []
            for row in item["rows"]:
                first, _, last = row["paragraphs"].partition("-")
                who, unaware = set(row["knows"]), set(row.get("feelingsHiddenFrom", []))
                if not who or not who <= people or not unaware <= who:
                    raise OntologyError(f"{chapter}장 {row['paragraphs']}의 인물이 잘못됐습니다")
                for pid in order[int(first) - 1 : int(last or first)]:
                    covered.append(pid)
                    knows[pid], hidden[pid] = who, unaware
            if covered != order:
                raise OntologyError(f"{chapter}장에 빠지거나 겹친 문단이 있습니다")
            paragraphs[chapter] = texts
        return KnowledgeMap(book_id, paragraphs, knows, hidden)
    except OntologyError:
        raise
    except Exception as exc:  # noqa: BLE001 - 어떤 이유로든 못 읽으면 기존 검색으로 답하게 한다
        raise OntologyError(f"문단별 아는 인물 표를 읽지 못했습니다({type(exc).__name__})") from exc
