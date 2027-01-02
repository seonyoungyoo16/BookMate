"""외부 시스템(AutoRAG 검색, LLM) 포트. service 가 의존하고 adapters 가 구현한다."""
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol


class ExternalServiceError(Exception):
    """검색 서비스나 LLM 호출이 실패했을 때 어댑터가 던진다."""


@dataclass(frozen=True)
class Perspective:
    """한 인물이 말하거나 느끼거나 본 것 하나. 사실이라는 보증이 아니라 그 인물의 관점이다."""

    speaker_id: str
    speaker_label: str
    subject_id: str
    claim: str
    stance: str  # Supports | Rejects | Uncertain
    mode: str  # DirectSpeech(소리 내어 한 말) | NarratedSelf(속으로 느낀 것) | NarratedObservation(본 것)
    belief: bool  # 근거가 있는 믿음(사실로 확인된 것은 아님)
    revised: bool  # 앞서 가졌던 생각이 바뀐 것
    paragraph_ids: tuple[str, ...]


@dataclass(frozen=True)
class PerspectiveContext:
    """한 인물에게 줄 관점과, 그 인물이 알 수 없는 문단."""

    chapter: int
    perspectives: tuple[Perspective, ...]
    private_paragraph_ids: tuple[str, ...]  # 그 인물도 나오지만 다른 인물의 속마음이 섞인 문단(이번 발췌에 있는 것만)
    unseen_paragraph_ids: frozenset[str]  # 다른 인물 혼자의 일과 생각만 적힌 문단. 이 인물에게는 본문을 주지 않는다


class SearchPort(Protocol):
    def search(self, queries: list[str], book_id: str, chapters: list[int], deep: bool, weights: list[float] | None = None) -> dict:
        """선택한 장 범위 안에서 검색한다. deep 이면 AutoRAG Agent 가 마지막 검색어로 반복 탐색한다.

        weights 는 순위를 합칠 때 쓰는 검색어별 비중이다. 없으면 모두 같다.

        Returns:
            {"mode": fast|deep, "results": [{chapter, excerpt, score, foundBy}], "trace": [{step, detail, ...}]}
        """
        ...


class LlmPort(Protocol):
    def complete(
        self, messages: list[dict], json_mode: bool = False, temperature: float = 0.0, schema: dict | None = None
    ) -> str:
        """채팅 메시지를 보내고 응답 본문 텍스트를 돌려준다. schema(JSON Schema)를 주면 그 모양의 JSON 을 강제한다."""
        ...

    def stream(self, messages: list[dict], json_mode: bool = False, temperature: float = 0.0) -> Iterator[str]:
        """채팅 메시지를 보내고 응답 본문 텍스트를 조각 단위로 흘려보낸다."""
        ...


class PerspectivePort(Protocol):
    def context(
        self, book_id: str, character_id: str, chapters: list[int], passages: dict[str, str]
    ) -> PerspectiveContext | None:
        """인물이 알아도 되고 근거가 모두 passages(모델에게 준 원문 문단 번호 → 본문)로 확인되는 관점만 돌려준다.

        다루지 않는 작품·장이거나 줄 것이 없으면 None.
        """
        ...

    def locate(self, book_id: str, chapter: int, text: str) -> str | None:
        """문단 번호 없이 중간부터 잘린 발췌가 어느 문단인지 찾는다. 알 수 없으면 None."""
        ...


class IndexPort(Protocol):
    def status(self) -> dict:
        """색인 상태를 돌려준다: {"ready": bool, "indexError": str}."""
        ...

    def refresh(self) -> dict:
        """말뭉치 폴더를 다시 색인한다: {"ready": bool, "books": [str], "ms": int, "trace": [{step, detail, ms}]}."""
        ...
