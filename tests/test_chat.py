import sys
import threading

import pytest

from helper import chat, strict
from helper.chat import Chat, ChatEnded

# Stands in for Claude Code: counts the questions, so a new process would show
FAKE = """
import json, sys, time
count = 0
for line in sys.stdin:
    question = json.loads(line)["message"]["content"]
    count += 1
    if question == "crash":
        sys.exit("it broke")
    if question == "hang":
        time.sleep(60)
    print("not json")
    print(json.dumps({"type": "assistant", "text": question}))
    print(json.dumps({"type": "result", "count": count}), flush=True)
"""


@pytest.fixture
def fake_chat(monkeypatch, tmp_path):
    monkeypatch.setattr(strict, "command", lambda *_: [sys.executable, "-c", FAKE])
    with Chat(tmp_path) as fake:
        yield fake


def test_one_process_answers_several_questions(fake_chat):
    first = list(fake_chat.ask("one\nwith ñ"))
    assert first == [
        {"type": "assistant", "text": "one\nwith ñ"},
        {"type": "result", "count": 1},
    ]
    assert list(fake_chat.ask("two"))[-1]["count"] == 2


def test_a_crash_is_not_an_answer(fake_chat):
    with pytest.raises(ChatEnded, match="it broke"):
        list(fake_chat.ask("crash"))
    with pytest.raises(ChatEnded):
        list(fake_chat.ask("again"))


def test_kill_ends_a_waiting_question(fake_chat):
    timer = threading.Timer(0.3, fake_chat.kill)
    timer.start()
    with pytest.raises(ChatEnded):
        list(fake_chat.ask("hang"))


def test_ask_after_close(fake_chat):
    fake_chat.close()
    with pytest.raises(ChatEnded, match="closed"):
        list(fake_chat.ask("one"))


def test_new_text_and_tools_used():
    piece = {"type": "stream_event", "event": {"delta": {"type": "text_delta", "text": "Hi"}}}
    call = {
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "id": "7", "name": "Read"}]},
    }
    result = {"type": "tool_result", "tool_use_id": "7", "content": "no", "is_error": True}
    refused = {"type": "user", "message": {"content": [result]}}
    assert chat.new_text(piece) == "Hi" and chat.tools_used(piece) == {}
    assert chat.new_text(call) == "" and chat.tools_used(call) == {"7": "Read"}
    assert chat.tools_failed(refused) == ["7"] and chat.tools_failed(call) == []
    assert chat.tools_failed({"type": "user", "message": {"content": "only text"}}) == []
