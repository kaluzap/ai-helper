import base64
import json
import sys
import time
from pathlib import Path

import pytest

from helper import chats
from helper.chat import Chat
from helper.chats import SavedChats
from helper.window import create_app

ADDRESS = "127.0.0.1:8737"
GOOD = {"Host": ADDRESS, "Origin": f"http://{ADDRESS}", "X-Key": "key"}
# Stands in for Claude Code: says how it was started and keeps a part of its own
FAKE = """
import json, pathlib, sys, time
id_, go_on, folder = sys.argv[1:]
pathlib.Path(folder, id_ + ".jsonl").touch()
for line in sys.stdin:
    question = json.loads(line)["message"]["content"]
    text = f"go on: {go_on}, {question}"
    event = {"delta": {"type": "text_delta", "text": text}}
    print(json.dumps({"type": "stream_event", "event": event}), flush=True)
    if question == "hang":
        time.sleep(60)
    print(json.dumps({"type": "result"}), flush=True)
"""


@pytest.fixture
def claude(tmp_path, monkeypatch):
    """The folder where Claude Code keeps its part."""
    monkeypatch.setattr(chats, "ROOT", tmp_path / "chats")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    folder = tmp_path / "claude/projects/-work-bread"
    folder.mkdir(parents=True)
    return folder


@pytest.fixture
def client(claude, tmp_path):
    def start_chat(id_, go_on):
        return Chat([sys.executable, "-c", FAKE, id_, str(go_on), str(claude)], tmp_path)

    app = create_app("key", start_chat, saved=SavedChats(Path("/work/bread")))
    yield app.test_client()
    app.conversation.close()


def post(client, path, **body):
    return client.post(path, json=body, headers=GOOD).status_code


def chat(client):
    return client.get("/chat", headers=GOOD).json


def ask(client, question):
    assert post(client, "/ask", question=question) == 200
    for _ in range(100):
        now = chat(client)
        if not now["busy"]:
            return now
        time.sleep(0.05)
    raise AssertionError("still busy")


def test_open_a_saved_chat_and_go_on(client):
    first = ask(client, "one")
    assert first["messages"][-1]["text"] == "go on: False, one"
    assert post(client, "/new") == 200 and chat(client)["messages"] == []
    ask(client, "two")
    listed = client.get("/chats", headers=GOOD).json["chats"]
    assert {c["title"] for c in listed} == {"one", "two"}
    assert post(client, "/chats/open", id=first["id"]) == 200
    assert chat(client)["id"] == first["id"]
    assert chat(client)["messages"] == first["messages"]
    texts = [message["text"] for message in ask(client, "three")["messages"]]
    assert texts == ["one", "go on: False, one", "three", "go on: True, three"]


def test_leaving_while_claude_works_saves_what_was_there(client):
    post(client, "/ask", question="hang")
    for _ in range(100):
        if len(chat(client)["messages"]) == 2:
            break
        time.sleep(0.05)
    id_ = chat(client)["id"]
    post(client, "/new")
    post(client, "/chats/open", id=id_)
    messages = chat(client)["messages"]
    assert [message["role"] for message in messages] == ["you", "helper"]


def test_without_the_part_of_claude_it_can_only_be_read(client, claude):
    id_ = ask(client, "one")["id"]
    post(client, "/new")
    (claude / f"{id_}.jsonl").unlink()
    post(client, "/chats/open", id=id_)
    messages = ask(client, "two")["messages"]
    assert messages[0]["text"] == "one"
    assert messages[-1]["role"] == "error" and "no longer has" in messages[-1]["text"]


def test_delete_erases_both_parts(client, claude):
    keep = ask(client, "keep")["id"]
    post(client, "/new")
    id_ = ask(client, "secret")["id"]
    (claude / id_).mkdir()
    (claude / id_ / "output.txt").write_text("x")
    for wrong in ("", "*", "../x", None, 3, [id_]):
        assert post(client, "/chats/delete", id=wrong) == 404
    assert post(client, "/chats/delete", id=id_) == 200  # also the open chat
    assert chat(client)["messages"] == []
    assert [file.stem for file in chats.ROOT.iterdir()] == [keep]
    assert [file.stem for file in claude.iterdir()] == [keep]


def test_only_the_chats_of_the_project(claude):
    bread, tea = SavedChats(Path("/work/bread")), SavedChats(Path("/work/tea"))
    bread.save("a", [{"role": "you", "text": "x\n " * 100}])
    (chats.ROOT / "broken.json").write_text("{")
    (chats.ROOT / "list.json").write_text("[]")
    assert tea.all() == [] and tea.load("a") == ([], "") and not tea.delete("a")
    (only,) = bread.all()
    assert only["id"] == "a" and len(only["title"]) == 80 and "\n" not in only["title"]


def test_private_file_and_closed_questions(claude):
    saved = SavedChats(Path("/work/bread"))
    saved.save("a", [{"role": "question", "text": "", "state": "open"}])
    assert (chats.ROOT / "a.json").stat().st_mode & 0o077 == 0
    assert json.loads((chats.ROOT / "a.json").read_text())["project"] == "/work/bread"
    assert saved.load("a")[0][0]["state"] == "Not needed any more"


def test_a_name_stays_and_does_not_count_as_use(client):
    assert chat(client)["title"] == "New chat"
    first = ask(client, "one")
    file = chats.ROOT / f"{first['id']}.json"
    old = json.loads(file.read_text()) | {"used": "2026-01-01T10:00:00"}
    file.write_text(json.dumps(old))
    assert first["title"] == "one"
    assert post(client, "/rename", name="  My\n name ") == 200
    assert chat(client)["title"] == "My name"
    assert json.loads(file.read_text()) == old | {"name": "My name"}
    post(client, "/new")
    assert chat(client)["title"] == "New chat"
    post(client, "/rename", name="My name")  # before the first question
    second = ask(client, "two")
    listed = client.get("/chats", headers=GOOD).json["chats"]
    assert [(c["id"], c["title"]) for c in listed] == [
        (second["id"], "My name"),
        (first["id"], "My name"),
    ]
    post(client, "/chats/open", id=first["id"])
    assert ask(client, "three")["title"] == "My name"
    assert post(client, "/rename", name="") == 200
    assert chat(client)["title"] == "one"
    for wrong in (None, 3, ["x"]):
        assert post(client, "/rename", name=wrong) == 400


def test_a_chat_saved_before_there_were_names(claude):
    saved = SavedChats(Path("/work/bread"))
    saved.save("a", [{"role": "you", "text": "one"}])
    file = chats.ROOT / "a.json"
    chat = json.loads(file.read_text())
    del chat["name"]
    file.write_text(json.dumps(chat))
    assert saved.all()[0]["title"] == "one" and saved.load("a")[1] == ""


PNG = b"\x89PNG\r\n\x1a\n the rest"


def ask_with_image(client):
    data = [base64.b64encode(PNG).decode()]
    assert post(client, "/ask", question="look", images=data) == 200
    for _ in range(100):
        if not chat(client)["busy"]:
            return chat(client)
        time.sleep(0.05)
    raise AssertionError("still busy")


def test_pasted_images_are_saved_and_deleted_with_the_chat(client):
    first = ask_with_image(client)
    (name,) = first["messages"][0]["images"]
    folder = chats.ROOT / first["id"]
    assert (folder / name).read_bytes() == PNG
    assert (folder.stat().st_mode | (folder / name).stat().st_mode) & 0o077 == 0

    def shown(name):
        return client.get(f"/pasted/{name}", headers=GOOD).status_code

    assert shown(name) == 200
    post(client, "/new")
    assert shown(name) == 404  # only the images of the open chat
    post(client, "/chats/open", id=first["id"])
    assert chat(client)["messages"][0]["images"] == [name] and shown(name) == 200
    for wrong in ("x", f"..%2F{first['id']}.json", f"../{first['id']}.json"):
        assert shown(wrong) == 404
    assert post(client, "/chats/delete", id=first["id"]) == 200
    assert list(chats.ROOT.iterdir()) == [] and shown(name) == 404


def test_no_image_without_a_saved_chat(claude):
    def start_chat(*_):
        raise OSError("no Claude Code")

    client = create_app("key", start_chat, saved=SavedChats(Path("/work/bread"))).test_client()
    messages = ask_with_image(client)["messages"]
    assert messages[-1]["role"] == "error" and not chats.ROOT.exists()
    name = messages[0]["images"][0]
    assert client.get(f"/pasted/{name}", headers=GOOD).status_code == 200


def test_an_image_that_cannot_be_saved_is_still_shown(client, monkeypatch):
    def save_image(*_):
        raise OSError("disk full")

    monkeypatch.setattr(SavedChats, "save_image", save_image)
    messages = ask_with_image(client)["messages"]
    assert any("disk full" in message["text"] for message in messages)
    name = messages[0]["images"][0]
    assert client.get(f"/pasted/{name}", headers=GOOD).status_code == 200


def test_half_a_character_is_saved(client):
    ask(client, "half \ud83d one")
    assert chat(client)["messages"][0]["text"] == "half \ud83d one"
    post(client, "/new")
    saved = client.get("/chats", headers=GOOD).json["chats"]
    assert [entry["title"] for entry in saved] == ["half \ud83d one"]
