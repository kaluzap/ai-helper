import base64
import json
import sys
import time
from pathlib import Path

import pytest

from helper import normal, notes, running, window
from helper.chat import Chat
from helper.images import MAX_SHOWN
from helper.window import MAX_IMAGE, create_app, describe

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
call = {"type": "tool_use", "id": "1", "name": "Read"}
for line in sys.stdin:
    question = json.loads(line)["message"]["content"]
    if isinstance(question, list):
        question = json.dumps(question)
    if question == "crash":
        sys.exit("it broke")
    if question == "strange":
        send(type="assistant", message={"content": [{"type": "tool_use"}]})
        time.sleep(60)
    if question == "wait":
        piece("Once upon")
        assert json.loads(sys.stdin.readline())["request"] == {"subtype": "interrupt"}
        send(type="result", is_error=True, subtype="error_during_execution")
        continue
    if question in ("permit", "permit and end"):
        request = {"subtype": "can_use_tool", "tool_name": "Bash", "input": {"command": "ls"}}
        send(type="control_request", request_id="q1", request=request)
        if question == "permit and end":
            sys.exit("it broke")
        answer = json.loads(sys.stdin.readline())["response"]
        piece(json.dumps(answer))
        send(type="result")
        continue
    if question == "withdraw":
        request = {"subtype": "can_use_tool", "tool_name": "Bash", "input": {}}
        send(type="control_request", request_id="q2", request=request)
        send(type="control_cancel_request", request_id="q2")
        send(type="result")
        continue
    if question == "peer":
        piece("Asked.")
        send(type="result")
        send(type="assistant", parent_tool_use_id="9", message={"content": [call]})
        piece("It says apples.")
        origin = {"kind": "peer", "name": "worker", "body": "apples"}
        send(type="result", origin=origin)
        continue
    if question == "hang":
        time.sleep(60)
    send(type="assistant", message={"content": [call]})
    result = {"type": "tool_result", "tool_use_id": "1", "content": "no", "is_error": True}
    send(type="user", message={"content": [result]})
    usage = {"input_tokens": 90}
    start = {"type": "message_start", "message": {"model": "claude-opus-5-6", "usage": usage}}
    send(type="stream_event", event=start)
    start["message"]["usage"] = {"input_tokens": 7}
    send(type="stream_event", event=start, parent_tool_use_id="9")
    piece("You said ")
    piece(question)
    send(type="result", modelUsage={"claude-opus-5-6": {"contextWindow": 1000}})
"""


@pytest.fixture
def client(tmp_path):
    start_chat = lambda *_: Chat([sys.executable, "-c", FAKE], tmp_path)
    app = create_app(KEY, start_chat, notes_folder=tmp_path)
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


def test_the_context_use_belongs_to_the_chat(client):
    assert finished_chat(client)["context"] is None
    ask(client, "hello")
    # The subagent in between has a context of its own
    context = {"model": "claude-opus-5-6", "name": "Opus 5.6", "used": 90, "size": 1000}
    assert finished_chat(client)["context"] == context
    client.post("/new", json={}, headers=GOOD)
    assert finished_chat(client)["context"] is None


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


def test_an_event_that_is_not_understood_ends_the_chat(client):
    ask(client, "strange")
    last = finished_chat(client)["messages"][-1]
    assert last["role"] == "error" and "does not understand" in last["text"]
    assert ask(client, "hello") == 200
    last = finished_chat(client)["messages"][-1]
    assert last["role"] == "error" and "has ended" in last["text"]
    client.post("/new", json={}, headers=GOOD)
    ask(client, "hello")
    assert finished_chat(client)["messages"][-1]["text"] == "You said hello"


def test_claude_code_that_does_not_start():
    def start_chat(*_):
        raise FileNotFoundError("claude")

    client = create_app(KEY, start_chat).test_client()
    for _ in range(2):
        assert ask(client, "hello") == 200
        assert "does not start" in finished_chat(client)["messages"][-1]["text"]


def test_a_second_start_makes_no_folders(tmp_path, monkeypatch):
    monkeypatch.setattr(notes, "ROOT", tmp_path / "ai-notes")
    monkeypatch.setattr(running, "ask_running", lambda folder: "/one")
    monkeypatch.setattr(sys, "argv", ["window", str(tmp_path)])
    window.main()
    assert not (tmp_path / "ai-notes").exists()


PNG = b"\x89PNG\r\n\x1a\n the rest"


def ask_with_images(client, question, *images):
    data = [base64.b64encode(image).decode() for image in images]
    return client.post("/ask", json={"question": question, "images": data}, headers=GOOD)


def test_images(client):
    assert ask_with_images(client, "Look", PNG, b"\xff\xd8\xff rest").status_code == 200
    first, *_, last = finished_chat(client)["messages"]
    assert first["text"] == "Look" and len(first["images"]) == 2
    # Without saved chats, as in the locked helper, they are only in the memory
    shown = client.get(f"/pasted/{first['images'][0]}", headers=GOOD)
    assert (shown.status_code, shown.data, shown.mimetype) == (200, PNG, "image/png")
    client.post("/new", json={}, headers=GOOD)
    assert client.get(f"/pasted/{first['images'][0]}", headers=GOOD).status_code == 404
    png, jpeg, text = json.loads(last["text"].removeprefix("You said "))
    data = base64.b64encode(PNG).decode()
    assert png["source"] == {"type": "base64", "media_type": "image/png", "data": data}
    assert jpeg["source"]["media_type"] == "image/jpeg"
    assert text == {"type": "text", "text": "Look"}


def test_a_large_image_without_text(client):
    assert ask_with_images(client, "", PNG.ljust(MAX_IMAGE)).status_code == 200
    first, *_, last = finished_chat(client)["messages"]
    assert first["text"] == "" and len(first["images"]) == 1
    assert client.get("/chat", headers=GOOD).json["title"] == "Image"
    assert len(json.loads(last["text"].removeprefix("You said "))) == 1


def test_wrong_images(client):
    for images in ([b"<svg/>"], [b""], [PNG, b"text"], [PNG] * 6, [PNG.ljust(MAX_IMAGE + 1)]):
        assert ask_with_images(client, "Look", *images).status_code == 400
    for images in ("x", None, [3], ["no base64!"], [None]):
        body = {"question": "Look", "images": images}
        assert client.post("/ask", json=body, headers=GOOD).status_code == 400
    assert ask_with_images(client, "Look", *[PNG.ljust(MAX_IMAGE)] * 3).status_code == 413
    # The other requests stay small
    body = {"name": "x" * 1_000_001}
    assert client.post("/rename", json=body, headers=GOOD).status_code == 413
    assert finished_chat(client)["messages"] == []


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
    for path in ("/chat", "/notes", "/chats", "/images/x.png", "/pasted/x", "/folders"):
        assert client.get(path, headers=headers).status_code == 403
    for path in (
        "/ask",
        "/answer",
        "/stop",
        "/quit",
        "/new",
        "/notes/delete",
        "/chats/open",
        "/chats/delete",
        "/rename",
        "/folders/open",
    ):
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


def open_question(client):
    for _ in range(100):
        last = client.get("/chat", headers=GOOD).json["messages"][-1]
        if last["role"] == "question":
            return last
        time.sleep(0.05)
    raise AssertionError("no question")


def answer(client, **body):
    return client.post("/answer", json=body, headers=GOOD).status_code


@pytest.mark.parametrize("allow, state", [(True, "Allowed"), (False, "Refused")])
def test_only_the_user_answers_a_question(client, allow, state):
    ask(client, "permit")
    question = open_question(client)
    assert question["state"] == "open"
    assert (question["tool"], question["text"]) == ("Bash", "command: ls")
    assert question["risk"]["level"] == "careful"
    for wrong in ("yes", 1, None):
        assert answer(client, id="q1", allow=wrong) == 400
    assert answer(client, id="other", allow=True) == 409
    assert answer(client, id="q1", allow=allow) == 200
    assert answer(client, id="q1", allow=not allow) == 409  # the first answer counts
    messages = finished_chat(client)["messages"]
    assert messages[-2]["state"] == state
    response = json.loads(messages[-1]["text"])["response"]
    if allow:
        assert response == {"behavior": "allow", "updatedInput": {"command": "ls"}}
    else:
        assert response["behavior"] == "deny"


def test_stop_refuses_the_question(client):
    ask(client, "permit")
    open_question(client)
    client.post("/stop", json={}, headers=GOOD)
    messages = finished_chat(client)["messages"]
    assert [m["state"] for m in messages if m["role"] == "question"] == ["Refused"]


@pytest.mark.parametrize("how", ["withdraw", "permit and end"])
def test_a_question_that_is_not_needed_any_more(client, how):
    ask(client, how)
    messages = finished_chat(client)["messages"]
    (question,) = [m for m in messages if m["role"] == "question"]
    assert question["state"] == "Not needed any more"
    assert answer(client, id=question["id"], allow=True) == 409


def test_a_message_of_another_session(client):
    ask(client, "peer")
    for _ in range(100):
        messages = finished_chat(client)["messages"]
        if len(messages) == 4:
            break
        time.sleep(0.05)
    assert messages[1:] == [
        {"role": "helper", "text": "Asked."},
        {"role": "peer", "text": 'Message from the session "worker":\napples'},
        {"role": "helper", "text": "It says apples."},
    ]


def test_describe_hides_nothing():
    text = describe({"command": "ls\necho \u202e\x1b x", "timeout": 5, "more": {"ñ": 1}})
    assert text == 'command: ls\necho \\u202e\\u001b x\ntimeout: 5\nmore: {"ñ": 1}'


def test_a_ticket_works_once(client):
    headers = {"Host": ADDRESS, "Origin": f"http://{ADDRESS}"}

    def login(ticket, **change):
        return client.post("/login", json={"ticket": ticket}, headers=headers | change)

    old, ticket = client.application.new_ticket(), client.application.new_ticket()
    for wrong in (old, "", None, KEY):
        assert login(wrong).status_code == 403
    assert login(ticket, Origin="https://example.com").status_code == 403
    assert login(ticket).json == {"key": KEY, "notice": ""}
    assert login(ticket).status_code == 403
    ticket = client.application.new_ticket("Another folder")
    assert login(ticket).json["notice"] == "Another folder"


def test_quit():
    ended = []
    client = create_app(KEY, lambda *_: None, end=lambda: ended.append(1)).test_client()
    assert client.post("/quit", json={}, headers=GOOD | {"X-Key": "wrong"}).status_code == 403
    assert ended == []
    with client.post("/quit", json={}, headers=GOOD) as answer:
        assert answer.status_code == 200
    assert ended == [1]


def test_a_second_start_finds_the_first(tmp_path):
    path = tmp_path / "helper.sock"
    assert running.ask_running("/two", path) is None
    path.touch()  # left by a helper that has ended
    assert running.ask_running("/two", path) is None
    wanted = []
    running.listen(lambda: "/one", wanted.append, path)
    assert path.stat().st_mode & 0o777 == 0o600
    assert running.ask_running("/two", path) == "/one"
    assert running.ask_running("/one", path) == "/one"
    assert wanted == ["/two", "/one"]


def test_notes(client, tmp_path):
    (tmp_path / "2026-01-05_bread.txt").write_text("Bread\n")
    chat = client.get("/chat", headers=GOOD).json
    answer = client.get("/notes", headers=GOOD).json
    assert chat["notes"] is True and answer["folder"] == str(tmp_path)
    assert [note["title"] for note in answer["notes"]] == ["Bread"]

    def delete(body):
        return client.post("/notes/delete", json=body, headers=GOOD).status_code

    for wrong in ({}, [], {"file": 3}, {"file": "../x.txt"}):
        assert delete(wrong) == 404
    assert delete({"file": "2026-01-05_bread.txt"}) == 200
    assert client.get("/notes", headers=GOOD).json["notes"] == []


def test_images_of_answers(client, tmp_path):
    folder = tmp_path / "images"
    folder.mkdir()
    (folder / "plane.png").write_bytes(PNG)
    (folder / "page.png").write_text("<html>")
    (folder / "folder.png").mkdir()
    (tmp_path / "outside.png").write_bytes(PNG)
    (folder / "link.png").symlink_to(tmp_path / "outside.png")
    with (folder / "large.png").open("wb") as file:
        file.write(PNG)
        file.truncate(MAX_SHOWN + 1)
    answer = client.get("/images/plane.png", headers=GOOD)
    assert (answer.status_code, answer.data, answer.mimetype) == (200, PNG, "image/png")
    wrong = ["page.png", "folder.png", "link.png", "large.png", "missing.png"]
    for name in (*wrong, "../outside.png", "..%2Foutside.png", "%2Fetc%2Fpasswd"):
        assert client.get(f"/images/{name}", headers=GOOD).status_code == 404


def test_the_locked_helper_has_no_notes_and_chats(tmp_path):
    client = create_app(KEY, lambda *_: None).test_client()
    chat = client.get("/chat", headers=GOOD).json
    assert chat["notes"] is False and chat["saved"] is False
    assert chat["folders"] is False
    for path in ("/chats", "/folders"):
        assert client.get(path, headers=GOOD).status_code == 404
    for path in ("/chats/open", "/chats/delete", "/folders/open"):
        assert (
            client.post(
                path, json={"id": "x", "folder": "/tmp", "trust": True}, headers=GOOD
            ).status_code
            == 404
        )
    assert client.get("/notes", headers=GOOD).status_code == 404
    assert client.get("/images/x.png", headers=GOOD).status_code == 404
    answer = client.post("/notes/delete", json={"file": "x.txt"}, headers=GOOD)
    assert answer.status_code == 404


def test_the_normal_helper_asks():
    command = normal.command(Path("/notes/project"), "the-id", False)
    assert "--add-dir=/notes/project" in command and "--session-id=the-id" in command
    assert "--resume=the-id" in normal.command(Path("/notes/project"), "the-id", True)
    assert any("files in /notes/project." in argument for argument in command)
    assert any("files in /notes/project/images." in argument for argument in command)
    assert "--permission-mode=manual" in command and "--permission-prompts=host" in command
    assert '--settings={"permissions": {"ask": ["SendMessage"]}}' in command
