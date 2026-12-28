"""인물 관점 온톨로지(RDF/OWL) 읽기 전용 어댑터(PerspectivePort 구현). router 가 만들어 service 에 넘긴다.

앱이 시작할 때 한 번 파싱·SHACL 검증·OWL-RL 추론을 하고, 요청마다는 미리 뽑아 둔 목록만 거른다.
"""
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from app.domains.chat.ports import Perspective, PerspectiveContext

ONTOLOGY_DIR = Path(__file__).resolve().parent.parent / "ontology"
OWL_FILE = ONTOLOGY_DIR / "white-nights-ch01.owl"
SHAPES_FILE = ONTOLOGY_DIR / "white-nights-ch01-shapes.rdf"
BASE = "https://example.org/bookmate/perspective#"
PARAGRAPH = re.compile(r"^\[([A-Z]+-\d{2}-\d{3})\]\s*(.+)$", re.MULTILINE)
MIN_PARTIAL_CHARS = 200  # 발췌에서 잘린 문단은 이만큼은 있어야 확인한 것으로 친다


class OntologyError(Exception):
    """온톨로지를 쓸 수 없다(파일 손상, 검증 실패, 원문 불일치). 서비스는 기존 검색만으로 답한다."""


@dataclass(frozen=True)
class _Assertion:
    """그래프에서 뽑은 관점 진술 하나. id·allowed 등 내부 값은 어댑터 밖으로 내보내지 않는다."""

    id: str
    speaker_id: str
    allowed: frozenset[str]  # 이 진술을 알아도 되는 인물(contextAllowedFor)
    evidence: frozenset[str]
    at: int  # 근거 중 가장 늦은 문단 번호
    revises: frozenset[str]
    interpretation: bool
    view: Perspective


class OntologyPerspectives:
    """한 작품의 한 장에 대한 관점 진술 목록."""

    def __init__(self, book_id: str, chapter: int, assertions: list[_Assertion], paragraphs: dict[str, str]):
        self.book_id = book_id
        self.chapter = chapter
        self._paragraphs = {pid: squash(text) for pid, text in paragraphs.items()}
        self._assertions = sorted(assertions, key=lambda item: (item.at, item.id))

    def context(
        self, book_id: str, character_id: str, chapters: list[int], passages: dict[str, str], cutoff: int | None = None
    ) -> PerspectiveContext | None:
        """인물이 알아도 되고, 근거 문단이 모두 passages 로 확인되는 관점만 돌려준다.

        Args:
            book_id: 작품 ID.
            character_id: 말할 인물.
            chapters: 독자가 고른 장.
            passages: 이번에 찾아 모델에게 준 문단(번호 → 본문). 저장소 원문과 같은 것만 근거로 친다.
            cutoff: 이 문단까지만 읽은 것으로 본다(평가·테스트용). 서비스는 장 단위라 쓰지 않는다.

        Returns:
            관점과, 이 인물이 알 수 없는 문단. 해당 없으면 None.
        """
        if book_id != self.book_id or self.chapter not in chapters:
            return None
        verified = {pid for pid, text in passages.items() if self._matches(pid, text)}
        open_ = [
            item for item in self._assertions if not item.interpretation and (cutoff is None or item.at <= cutoff)
        ]
        known = [item for item in open_ if character_id in item.allowed]
        # 나중 관점이 공개됐으면 이전 관점은 뺀다. 근거로 거르기 전에 빼야 옛 관점이 되살아나지 않는다.
        superseded = {old for item in known for old in item.revises}
        views = tuple(item.view for item in known if item.id not in superseded and item.evidence <= verified)
        shared = {pid for item in known for pid in item.evidence}
        closed = [item for item in open_ if character_id not in item.allowed and item.speaker_id != character_id]
        private = {pid for item in closed for pid in item.evidence} - shared if known else set()
        # 이 인물에 관한 서술이면 그 자리에 있었던 것이니 본문은 두고 속마음만 조심시킨다.
        present = {pid for item in closed if item.view.subject_id == character_id for pid in item.evidence}
        if not views and not private & verified:
            return None
        return PerspectiveContext(
            chapter=self.chapter,
            perspectives=views,
            private_paragraph_ids=tuple(sorted(private & present & verified)),
            unseen_paragraph_ids=frozenset(private - present),
        )

    def locate(self, book_id: str, chapter: int, text: str) -> str | None:
        """잘린 조각의 문단 찾기는 문단별 표(KnowledgeMap)가 맡는다."""
        return None

    def _matches(self, pid: str, text: str) -> bool:
        """발췌 본문이 원문 그대로인지. 뒤가 잘린 발췌는 충분히 길 때만 인정한다."""
        original, shown = self._paragraphs.get(pid, ""), squash(text)
        return bool(original) and (
            shown == original or (len(shown) >= MIN_PARTIAL_CHARS and original.startswith(shown))
        )


def squash(text: str) -> str:
    return " ".join(text.split())


def load_perspectives(corpus_dir: str, owl_file: Path = OWL_FILE, shapes_file: Path = SHAPES_FILE) -> OntologyPerspectives:
    """온톨로지를 읽고 검증·추론해 조회용 목록으로 만든다. 하나라도 어긋나면 OntologyError."""
    try:
        # 옵션을 끈 서버가 이 의존성을 불러오지 않게 여기서 import 한다.
        from owlrl import DeductiveClosure, OWLRL_Semantics
        from pyshacl import validate
        from rdflib import Graph

        graph = Graph().parse(owl_file, format="xml")
        shapes = Graph().parse(shapes_file, format="xml")
        # 추론 전후로 모두 검증한다. 추론만 거치면 range 때문에 잘못 이은 대상도 맞는 타입으로 보일 수 있다.
        _check_shapes(validate, graph, shapes)
        DeductiveClosure(OWLRL_Semantics).expand(graph)
        _check_shapes(validate, graph, shapes)
        return _extract(graph, Path(corpus_dir))
    except OntologyError:
        raise
    except Exception as exc:  # noqa: BLE001 - 어떤 이유로든 못 읽으면 기존 검색으로 답하게 한다
        raise OntologyError(f"온톨로지를 읽지 못했습니다({type(exc).__name__})") from exc


def _check_shapes(validate, graph, shapes) -> None:
    ok, _, _ = validate(graph, shacl_graph=shapes, inference="none")
    if not ok:
        raise OntologyError("온톨로지가 SHACL 검증을 통과하지 못했습니다")


def _extract(graph, corpus_dir: Path) -> OntologyPerspectives:
    """추론을 마친 그래프에서 관점 진술을 꺼낸다."""
    from rdflib import RDF, RDFS, Namespace

    bm = Namespace(BASE)

    def one(subject, name):
        values = list(graph.objects(subject, bm[name]))
        if len(values) != 1:
            raise OntologyError(f"{name} 값이 하나가 아닙니다")
        return values[0]

    def local(uri) -> str:
        return str(uri).rsplit("#", 1)[-1].rsplit("/", 1)[-1]

    chapter_node = next(graph.subjects(RDF.type, bm.Chapter))
    book_id = str(one(one(chapter_node, "inBook"), "bookId"))
    chapter = int(one(chapter_node, "chapterNumber"))
    source = read_source(corpus_dir / book_id / f"ch{chapter:02d}" / "text.md", str(one(chapter_node, "sourceBlob")))
    paragraphs = dict(PARAGRAPH.findall(source))

    assertions = []
    for node in graph.subjects(RDF.type, bm.PerspectiveAssertion):
        types = set(graph.objects(node, RDF.type))
        speaker, subject = one(node, "assertedBy"), one(node, "subjectCharacter")
        evidence = frozenset(str(one(item, "paragraphId")) for item in graph.objects(node, bm.supportedBy))
        assertions.append(
            _Assertion(
                id=local(node),
                speaker_id=_character_id(graph, bm, speaker),
                allowed=frozenset(_character_id(graph, bm, item) for item in graph.objects(node, bm.contextAllowedFor)),
                evidence=evidence,
                at=int(one(node, "availableFromParagraph")),
                revises=frozenset(local(item) for item in graph.objects(node, bm.revisesPerspective)),
                interpretation=bm.Interpretation in types,
                view=Perspective(
                    speaker_id=_character_id(graph, bm, speaker),
                    speaker_label=str(graph.value(speaker, RDFS.label) or ""),
                    subject_id=_character_id(graph, bm, subject),
                    claim=str(one(one(node, "aboutClaim"), "claimText")),
                    stance=local(one(node, "hasStance")),
                    mode=local(one(node, "evidenceMode")),
                    # 아래 둘은 파일에 적힌 값이 아니라 OWL-RL 추론으로 얻은 분류다.
                    belief=bm.EvidenceBackedBelief in types,
                    revised=bm.PerspectiveRevision in types,
                    paragraph_ids=tuple(sorted(evidence)),
                ),
            )
        )
    if not assertions:
        raise OntologyError("관점 진술이 없습니다")
    if not all(item.evidence <= paragraphs.keys() for item in assertions):
        raise OntologyError("원문에 없는 문단을 근거로 든 진술이 있습니다")
    return OntologyPerspectives(book_id, chapter, assertions, paragraphs)


def _character_id(graph, bm, node) -> str:
    """book.json 의 인물 ID. 분석자처럼 등장인물이 아닌 주체는 빈 문자열."""
    return str(graph.value(node, bm.repoCharacterId) or "")


def read_source(path: Path, blob: str) -> str:
    """원문을 읽는다. 주석을 단 원문과 같은지 git blob SHA 로 확인한다(줄바꿈 차이는 무시)."""
    if not path.is_file():
        raise OntologyError("온톨로지가 가리키는 원문이 없습니다")
    data = path.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() != blob:
        raise OntologyError("원문이 온톨로지를 만들 때와 달라졌습니다")
    return data.decode("utf-8")
