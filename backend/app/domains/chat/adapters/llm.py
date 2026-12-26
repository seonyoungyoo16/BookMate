"""OpenAI 호환 LLM 어댑터(LlmPort 구현). router 가 만들어 service 에 넘긴다."""
import json
from collections.abc import Iterator

from openai import OpenAI, OpenAIError

from app.domains.chat.ports import ExternalServiceError


class OpenAiLlm:
    def __init__(self, api_key: str, base_url: str, model: str, extra_body: str = "", max_tokens: int = 0):
        # base_url 이 비면 SDK 기본 주소를 쓴다. Qwen 전환은 환경변수만 바꾸면 된다.
        self._client = OpenAI(api_key=api_key, base_url=base_url or None, timeout=120.0)
        self._model = model
        self.model = model  # 검색 로그에 어떤 Qwen 모델을 불렀는지 남기려고 공개한다
        self._extra = {"extra_body": json.loads(extra_body)} if extra_body else {}
        # 응답 길이 상한. 끝에서 잘린 JSON 은 service._parse_answer 가 온 데까지 살린다.
        if max_tokens > 0:
            self._extra["max_tokens"] = max_tokens

    def complete(
        self, messages: list[dict], json_mode: bool = False, temperature: float = 0.0, schema: dict | None = None
    ) -> str:
        kwargs = {"response_format": {"type": "json_object"}} if json_mode else {}
        if schema:
            kwargs = {"response_format": {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}}}
        try:
            response = self._client.chat.completions.create(
                model=self._model, messages=messages, temperature=temperature, **kwargs, **self._extra
            )
        except OpenAIError as exc:
            raise ExternalServiceError("모델 호출에 실패했습니다") from exc
        return response.choices[0].message.content or ""

    def stream(self, messages: list[dict], json_mode: bool = False, temperature: float = 0.0) -> Iterator[str]:
        kwargs = {"response_format": {"type": "json_object"}} if json_mode else {}
        try:
            chunks = self._client.chat.completions.create(
                model=self._model, messages=messages, temperature=temperature, stream=True, **kwargs, **self._extra
            )
            for chunk in chunks:
                if chunk.choices and chunk.choices[0].delta.content:
                    yield chunk.choices[0].delta.content
        except OpenAIError as exc:
            raise ExternalServiceError("모델 호출에 실패했습니다") from exc
