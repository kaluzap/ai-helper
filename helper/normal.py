"""
The normal helper: Claude Code as in the terminal, with its tools, the
settings, the CLAUDE.md and the memory of the folder it is opened in.

No lock protects the computer here. Whatever Claude Code would ask in the
terminal, it asks the program that started it, and the user answers.
"""

import json
from pathlib import Path

from helper import images, notes

# More questions than in the terminal: a message can make another session act,
# and Claude Code sends it without asking
SETTINGS = {"permissions": {"ask": ["SendMessage"]}}


def command(notes_folder: Path, chat_id: str, go_on: bool, model: str | None = None) -> list[str]:
    """The command line of the helper. It stays open, see strict.command.
    Claude may read `notes_folder` without asking, but not write there.
    `go_on` is for a saved chat; otherwise `chat_id` is the id of a new one."""
    rules = notes.RULES.format(folder=notes_folder)
    rules += images.RULES.format(folder=images.folder_of(notes_folder))
    return [
        "claude",
        "--print",
        f"--{'resume' if go_on else 'session-id'}={chat_id}",
        # Asks before risky actions, also if the settings of the user say
        # another mode. The questions come as events, see Chat.answer
        "--permission-mode=manual",
        "--permission-prompts=host",
        "--permission-prompt-tool=stdio",
        f"--settings={json.dumps(SETTINGS)}",
        f"--add-dir={notes_folder}",
        f"--append-system-prompt={rules}",
        # These need a menu of their own; without them Claude asks in the chat
        "--disallowedTools=AskUserQuestion,EnterPlanMode,ExitPlanMode",
        *([f"--model={model}"] if model else []),
        "--input-format=stream-json",
        "--output-format=stream-json",
        "--include-partial-messages",
        "--verbose",
    ]
