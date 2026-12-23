"""
The saved chats: what the window showed, one JSON file for each chat.

Claude Code keeps its own part, the memory of the chat, under the same id in
~/.claude, as for a chat in the terminal. It deletes that part when the chat was
not used for some time (30 days, if the user has not set another time). The chat
can then still be read, but not continued.
"""

import json
import os
import shutil
from datetime import datetime
from pathlib import Path

ROOT = Path.home() / ".local/share/ai-helper/chats"


def claude_folder() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


class SavedChats:
    """The chats of one project folder."""

    def __init__(self, project: Path):
        self._project = str(project)

    def save(self, id_: str, messages: list[dict]) -> None:
        # Only for the user: a chat can hold private data
        ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
        chat = {
            "id": id_,
            "project": self._project,
            "used": datetime.now().isoformat(timespec="seconds"),
            "messages": messages,
        }
        # First complete, then in its place: never half a file
        new = ROOT / f"{id_}.new"
        new.touch(mode=0o600)
        new.write_text(json.dumps(chat, ensure_ascii=False), encoding="utf-8")
        new.replace(ROOT / f"{id_}.json")

    def all(self) -> list[dict]:
        """The chats without their messages, the last used first."""
        chats = [
            {"id": id_, "used": chat["used"], "title": _title(chat["messages"])}
            for id_, chat in self._read_all().items()
        ]
        return sorted(chats, key=lambda chat: chat["used"], reverse=True)

    def messages(self, id_: str) -> list[dict] | None:
        """None if this project has no such chat."""
        chat = self._read_all().get(id_)
        if chat is None:
            return None
        for message in chat["messages"]:
            if message.get("state") == "open":  # nobody waits for the answer any more
                message["state"] = "Not needed any more"
        return chat["messages"]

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
        (ROOT / f"{id_}.json").unlink()
        return True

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


def _title(messages: list[dict]) -> str:
    """The first question, in one line."""
    first = next((message["text"] for message in messages if message["role"] == "you"), "")
    title = " ".join(first.split())
    return title if len(title) <= 80 else title[:79] + "…"
