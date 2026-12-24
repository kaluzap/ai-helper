import json
import sys
from pathlib import Path

import pytest

from helper import chats, folders, normal
from helper.chat import Chat
from helper.chats import SavedChats
from helper.window import Project, create_app

ADDRESS = "127.0.0.1:8737"
GOOD = {"Host": ADDRESS, "Origin": f"http://{ADDRESS}", "X-Key": "key"}


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A home folder; Claude Code was used in "old" (trusted) and "seen" (not)."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.setattr(folders, "FILE", tmp_path / "data/folders.json")
    monkeypatch.setattr(chats, "ROOT", tmp_path / "data/chats")
    for name in ("old", "seen", "new"):
        (tmp_path / name).mkdir()
    projects = {
        str(tmp_path / "old"): {"hasTrustDialogAccepted": True, "lastStartTime": 1_700_000_000_000},
        str(tmp_path / "seen"): {"hasTrustDialogAccepted": False, "lastStartTime": None},
        str(tmp_path / "gone"): {"hasTrustDialogAccepted": True},
        str(tmp_path / "strange"): "x",
    }
    (tmp_path / ".claude.json").write_text(json.dumps({"projects": projects}))
    return tmp_path


@pytest.fixture
def client(home):
    def project(folder):
        start_chat = lambda *_: Chat([sys.executable, "-c", "input()"], folder)
        return Project(str(folder), start_chat, folder / "notes", SavedChats(folder))

    first = project(home / "old")
    app = create_app(
        "key",
        first.start_chat,
        first.folder,
        notes_folder=first.notes_folder,
        saved=first.saved,
        open_project=project,
    )
    yield app.test_client()
    app.conversation.close()


def open_folder(client, folder, **more):
    return client.post("/folders/open", json={"folder": str(folder), **more}, headers=GOOD).json


def chat(client):
    return client.get("/chat", headers=GOOD).json


def test_the_last_used_folder_is_first(home):
    assert folders.recent() == [str(home / "old"), str(home / "seen")]
    folders.add(home / "new")
    assert folders.recent() == [str(home / name) for name in ("new", "old", "seen")]
    assert folders.FILE.stat().st_mode & 0o077 == 0


@pytest.mark.parametrize("text", ["", "{", "[]", '{"projects": 3}', '{"projects": {"/x": 3}}'])
def test_another_format_of_claude_code(home, text):
    (home / ".claude.json").write_text(text)
    assert folders.recent() == [] and not folders.trusted(home / "old")


def test_only_exactly_a_trusted_folder_is_trusted(home):
    (home / "old/sub").mkdir()
    trusted = [name for name in ("old", "old/sub", "seen", "new") if folders.trusted(home / name)]
    assert trusted == ["old"]


def test_what_the_user_types(home):
    (home / "link").symlink_to(home / "new")
    (home / "file").touch()
    assert folders.find(" ~/new ") == folders.find(str(home / "link")) == home / "new"
    for wrong in ("", "new", "~/missing", "~nobody-here/x", "~/file", "a\0b", "/a\0b"):
        assert folders.find(wrong) is None


def test_a_new_folder_needs_trust(client, home):
    new = home / "new"
    (new / ".claude").mkdir()
    (new / ".claude/settings.json").write_text('{"hooks": {"SessionStart": []}}')
    (new / ".claude/settings.local.json").write_text("broken")
    (new / ".mcp.json").touch()
    for trust in ({}, {"trust": "yes"}, {"trust": 1}, {"trust": False}):
        answer = open_folder(client, new, **trust)
        assert answer["folder"] == str(new)
        hooks, settings, programs = answer["warnings"]
        assert "hooks" in hooks and "allow" in settings and "programs" in programs
    assert chat(client)["folder"] == str(home / "old") and not folders.trusted(new)
    assert open_folder(client, new, trust=True) == {}
    assert chat(client)["folder"] == str(new)
    assert open_folder(client, home / "old") == {} and open_folder(client, new) == {}


def test_everything_changes_with_the_folder(client, home):
    old, new = home / "old", home / "new"
    for folder in (old, new):
        (folder / "notes").mkdir()
        (folder / f"notes/{folder.name}.txt").write_text(folder.name)
        SavedChats(folder).save(f"chat-{folder.name}", [{"role": "you", "text": folder.name}])

    def shown():
        notes = client.get("/notes", headers=GOOD).json["notes"]
        saved = client.get("/chats", headers=GOOD).json["chats"]
        return [note["title"] for note in notes] + [chat["title"] for chat in saved]

    before = chat(client)["id"]
    assert shown() == ["old", "old"]
    assert open_folder(client, new, trust=True) == {}
    assert shown() == ["new", "new"] and chat(client)["id"] != before
    # A chat of the other folder cannot be opened or deleted from here
    for path in ("/chats/open", "/chats/delete"):
        assert client.post(path, json={"id": "chat-old"}, headers=GOOD).status_code == 404
    rated = client.application.conversation.project.rate("Write", {"file_path": str(old / "x")})
    assert rated["reason"] == "a file outside this project"


def test_wrong_and_same_folders_change_nothing(client, home):
    before = chat(client)["id"]
    assert "no such folder" in open_folder(client, "~/missing", trust=True)["problem"]
    assert open_folder(client, home / "old") == {}
    for body in ({}, [], {"folder": 3}):
        assert client.post("/folders/open", json=body, headers=GOOD).status_code == 400
    assert chat(client)["id"] == before


def test_the_own_venv_is_left():
    own = {"VIRTUAL_ENV": "/app/venv", "PATH": "/app/venv/bin:/usr/bin", "VIRTUAL_ENV_PROMPT": "x"}
    normal.leave_own_venv(own, "/app/venv")
    assert own == {"PATH": "/usr/bin"}
    other = {"VIRTUAL_ENV": "/other/venv", "PATH": "/other/venv/bin:/usr/bin"}
    normal.leave_own_venv(other, "/app/venv")
    assert other == {"VIRTUAL_ENV": "/other/venv", "PATH": "/other/venv/bin:/usr/bin"}
