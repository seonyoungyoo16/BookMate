"""LLM 어댑터 테스트. 실제 모델 대신 호출 인자를 기록하는 가짜 클라이언트를 넣는다."""
from types import SimpleNamespace

import pytest

from app.domains.chat import router as chat_router
from app.domains.chat.adapters.llm import OpenAiLlm

MESSAGES = [{"role": "user", "content": "안녕"}]


class RecordingCompletions:
    def __init__(self):
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if kwargs.get("stream"):
            delta = SimpleNamespace(content="안녕")
            return iter([SimpleNamespace(choices=[SimpleNamespace(delta=delta)])])
        message = SimpleNamespace(content="안녕")
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def make_llm(**options) -> tuple[OpenAiLlm, RecordingCompletions]:
    llm = OpenAiLlm("key", "http://localhost:11434/v1", "qwen3:4b", **options)
    completions = RecordingCompletions()
    llm._client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    return llm, completions


def test_max_tokens_is_sent_on_complete_and_stream():
    llm, completions = make_llm(max_tokens=600)

    assert llm.complete(MESSAGES, json_mode=True) == "안녕"
    assert list(llm.stream(MESSAGES, json_mode=True)) == ["안녕"]

    assert [call["max_tokens"] for call in completions.calls] == [600, 600]
    assert completions.calls[1]["stream"] is True
    assert completions.calls[0]["response_format"] == {"type": "json_object"}


def test_max_tokens_zero_means_no_limit_and_extra_body_is_kept():
    llm, completions = make_llm(extra_body='{"enable_thinking": false}', max_tokens=0)

    llm.complete(MESSAGES)

    assert "max_tokens" not in completions.calls[0]
    assert completions.calls[0]["extra_body"] == {"enable_thinking": False}


@pytest.mark.parametrize("limit", [600, 120])
def test_router_passes_setting_to_adapter(monkeypatch, limit):
    monkeypatch.setattr(chat_router.settings, "llm_max_tokens", limit)
    monkeypatch.setattr(chat_router.settings, "openai_api_key", "test-key")  # SDK 는 빈 키로 클라이언트를 만들지 않는다
    llm = chat_router.get_llm()
    llm._client = SimpleNamespace(chat=SimpleNamespace(completions=(completions := RecordingCompletions())))

    llm.complete(MESSAGES)

    assert completions.calls[0]["max_tokens"] == limit


def test_schema_is_sent_as_json_schema_format():
    llm, completions = make_llm()
    schema = {"type": "object", "properties": {"reply": {"type": "string"}}, "required": ["reply"]}

    llm.complete(MESSAGES, json_mode=True, schema=schema)

    assert completions.calls[0]["response_format"] == {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}}
