import sys
import time

import pytest

from helper import strict
from helper.window import create_app

KEY = "the-key"
ADDRESS = "127.0.0.1:8737"
GOOD = {"Host": ADDRESS, "Origin": f"http://{ADDRESS}", "X-Key": KEY}

# Stands in for Claude Code: a refused tool, then the question in two pieces
FAKE = """
import json, sys, time
def send(**event):
    print(json.dumps(event), flush=True)
def piece(text):
    send(type="stream_event", event={"delta": {"type": "text_delta", "text": text}})
for line in sys.stdin:
    question = json.loads(line)["message"]["content"]
    if question == "crash":
        sys.exit("it broke")
    if question == "wait":
        piece("Once upon")
        assert json.loads(sys.stdin.readline())["request"] == {"subtype": "interrupt"}
        send(type="result", is_error=True, subtype="error_during_execution")
        continue
    if question == "hang":
        time.sleep(60)
    call = {"type": "tool_use", "id": "1", "name": "Read"}
    send(type="assistant", message={"content": [call]})
    result = {"type": "tool_result", "tool_use_id": "1", "content": "no", "is_error": True}
    send(type="user", message={"content": [result]})
    piece("You said ")
    piece(question)
    send(type="result")
"""


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(strict, "command", lambda *_: [sys.executable, "-c", FAKE])
    app = create_app(KEY, workspace=tmp_path)
    yield app.test_client()
    app.conversation.close()


def ask(client, question):
    return client.post("/ask", json={"question": question}, headers=GOOD).status_code


def finished_chat(client):
    for _ in range(100):
        chat = client.get("/chat", headers=GOOD).json
        if not chat["busy"]:
            return chat
        time.sleep(0.05)
    raise AssertionError("still busy")


def test_question_and_answer(client):
    assert ask(client, " hello ") == 200
    assert finished_chat(client)["messages"] == [
        {"role": "you", "text": "hello"},
        {"role": "tool", "text": "Read: refused or failed"},
        {"role": "helper", "text": "You said hello"},
    ]


def test_one_question_at_a_time_and_new_chat(client):
    old = finished_chat(client)["id"]
    assert ask(client, "hang") == 200
    assert ask(client, "two") == 409
    assert client.post("/new", json={}, headers=GOOD).status_code == 200
    chat = finished_chat(client)
    assert chat["id"] != old and chat["messages"] == []
    assert ask(client, "hello") == 200
    assert finished_chat(client)["messages"][-1]["text"] == "You said hello"


def test_stop_keeps_the_chat(client):
    assert client.post("/stop", json={}, headers=GOOD).status_code == 200  # nothing to stop
    ask(client, "wait")
    assert client.post("/stop", json={}, headers=GOOD).status_code == 200
    assert finished_chat(client)["messages"][-1] == {"role": "tool", "text": "Stopped"}
    ask(client, "hello")
    assert finished_chat(client)["messages"][-1]["text"] == "You said hello"


def test_a_crash_is_shown(client):
    ask(client, "crash")
    last = finished_chat(client)["messages"][-1]
    assert last["role"] == "error" and "it broke" in last["text"]


@pytest.mark.parametrize("question", ["", "  ", None, 3])
def test_no_question(client, question):
    assert ask(client, question) == 400


@pytest.mark.parametrize(
    "change",
    [
        {"X-Key": None},
        {"X-Key": "wrong"},
        {"X-Key": "ñ"},
        {"Origin": "https://example.com"},
        {"Origin": "http://127.0.0.1:9999"},
        {"Origin": "null"},
        {"Host": "example.com:8737"},
        {"Host": "localhost:8737"},
    ],
)
def test_wrong_requests_are_refused(client, change):
    headers = {name: value for name, value in {**GOOD, **change}.items() if value is not None}
    assert client.get("/chat", headers=headers).status_code == 403
    for path in ("/ask", "/stop", "/new"):
        answer = client.post(path, json={"question": "x"}, headers=headers)
        assert answer.status_code == 403
    assert finished_chat(client)["messages"] == []


def test_post_needs_an_origin(client):
    headers = {"Host": ADDRESS, "X-Key": KEY}
    assert client.post("/ask", json={"question": "x"}, headers=headers).status_code == 403


def test_page_needs_no_key_but_the_right_address(client):
    for path in ("/", "/static/window.js", "/static/style.css"):
        answer = client.get(path, headers={"Host": ADDRESS})
        assert answer.status_code == 200
        assert KEY not in answer.text
        assert "default-src 'none'" in answer.headers["Content-Security-Policy"]
        assert client.get(path, headers={"Host": "example.com"}).status_code == 403
