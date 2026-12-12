"""AI 해석 문장 다듬기: 어미 뒤의 쉼표만 지우고 어미는 남긴다."""
import json

import pytest

from app.domains.chat.service import _plain
from tests.test_chat import ask, ctx  # noqa: F401  (ctx 는 pytest fixture)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("그녀를 보고, 말을 건넨다.", "그녀를 보고 말을 건넨다."),
        ("놀랐지만, 다가간다.", "놀랐지만 다가간다."),
        ("  인상을 받아서, 마음을 연다.  ", "인상을 받아서 마음을 연다."),
        ("밤, 운하에서 만난다.", "밤, 운하에서 만난다."),
    ],
)
def test_plain_keeps_the_ending(raw, expected):
    assert _plain(raw) == expected


def test_chat_response_keeps_the_ending_in_interpretation(ctx):  # noqa: F811
    client, _, llm = ctx
    answer = {"reply": "만났지요.", "interpretation": "그녀를 보고, 말을 건넨다.", "evidenceIds": [], "status": "answered"}
    llm.complete = lambda messages, json_mode=False, temperature=0.0: json.dumps(answer) if json_mode else "bridge"

    response = ask(client, [1])

    assert response.status_code == 200
    assert response.json()["interpretation"] == "그녀를 보고 말을 건넨다."
