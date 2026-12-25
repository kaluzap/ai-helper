"""
The saved chats: what the window showed, one JSON file for each chat, and a folder
with the same name for the images that the user has pasted.

Claude Code keeps its own part, the memory of the chat, under the same id in
~/.claude, as for a chat in the terminal. It deletes that part when the chat was
not used for some time (30 days, if the user has not set another time). The chat
can then still be read, but not continued.
"""

import json
import os
import shutil
import threading
from datetime import datetime
from pathlib import Path

from helper import images

ROOT = Path.home() / ".local/share/ai-helper/chats"


def claude_folder() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


class SavedChats:
    """The chats of one project folder."""

    def __init__(self, project: Path):
        self._project = str(project)
        self._lock = threading.Lock()  # an answer can end while the user gives a name

    def save(self, id_: str, messages: list[dict], name: str = "") -> None:
        """`name` is '' as long as the user has not given one."""
        chat = {
            "id": id_,
            "name": name,
            "project": self._project,
            "used": datetime.now().isoformat(timespec="milliseconds"),
            "messages": messages,
        }
        with self._lock:
            self._write(chat)

    def rename(self, id_: str, name: str) -> None:
        """Changes only the name, not the time of the last use. Does nothing if
        the chat is not saved yet."""
        with self._lock:
            if chat := self._read_all().get(id_):
                self._write(chat | {"name": name})

    def all(self) -> list[dict]:
        """The chats without their messages, the last used first."""
        chats = [
            {
                "id": id_,
                "used": chat["used"],
                "title": title(chat["messages"], chat.get("name", "")),
            }
            for id_, chat in self._read_all().items()
        ]
        return sorted(chats, key=lambda chat: chat["used"], reverse=True)

    def load(self, id_: str) -> tuple[list[dict], str]:
        """The messages and the name; empty if this project has no such chat."""
        chat = self._read_all().get(id_)
        if chat is None:
            return [], ""
        for message in chat["messages"]:
            if message.get("state") == "open":  # nobody waits for the answer any more
                message["state"] = "Not needed any more"
        return chat["messages"], chat.get("name", "")

    def save_image(self, id_: str, name: str, content: bytes) -> None:
        """Only for a chat that is saved: delete() then also finds the image."""
        folder = ROOT / id_
        folder.mkdir(exist_ok=True, mode=0o700)
        file = folder / name
        file.touch(mode=0o600)
        file.write_bytes(content)

    def image(self, id_: str, name: str) -> tuple[bytes, str] | None:
        """The content and the type, None if there is no such image."""
        return images.read(ROOT / id_, name)

    def can_continue(self, id_: str) -> bool:
        """Whether Claude Code still has its part."""
        return any(claude_folder().glob(f"projects/*/{id_}.jsonl"))

    def delete(self, id_: str) -> bool:
        """Erases the chat, also the part of Claude Code. False if this project
        has no such chat."""
        # Only an id from the list: `id_` could be a pattern or a path
        if id_ not in self._read_all():
            return False
        for path in claude_folder().glob(f"projects/*/{id_}*"):
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
        if (ROOT / id_).is_dir():
            shutil.rmtree(ROOT / id_)
        (ROOT / f"{id_}.json").unlink()
        return True

    def _write(self, chat: dict) -> None:
        # Only for the user: a chat can hold private data
        ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
        # First complete, then in its place: never half a file
        new = ROOT / f"{chat['id']}.new"
        new.touch(mode=0o600)
        # backslashreplace: half a character (\ud83d) stays as its code, as JSON has it
        text = json.dumps(chat, ensure_ascii=False)
        new.write_text(text, encoding="utf-8", errors="backslashreplace")
        new.replace(ROOT / f"{chat['id']}.json")

    def _read_all(self) -> dict[str, dict]:
        chats = {}
        for file in ROOT.glob("*.json"):
            try:
                chat = json.loads(file.read_text(encoding="utf-8"))
                if chat["project"] == self._project and chat["id"] == file.stem:
                    chats[file.stem] = chat
            except (OSError, ValueError, KeyError, TypeError):
                continue  # not a file of this program, or damaged
        return chats


def one_line(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= 80 else text[:79] + "…"


def title(messages: list[dict], name: str) -> str:
    """The name of the user, or else the first question."""
    first = next((message for message in messages if message["role"] == "you"), {"text": ""})
    only_images = "Image" if first.get("images") else ""
    return name or one_line(first["text"]) or only_images or "New chat"
