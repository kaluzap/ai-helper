"""
The normal helper: Claude Code as in the terminal, with its tools, the
settings, the CLAUDE.md and the memory of the folder it is opened in.

No lock protects the computer here. Whatever Claude Code would ask in the
terminal, it asks the program that started it, and the user answers.
"""

import json
from pathlib import Path

from helper import notes

# More questions than in the terminal: a message can make another session act,
# and Claude Code sends it without asking
SETTINGS = {"permissions": {"ask": ["SendMessage"]}}


def command(notes_folder: Path, model: str | None = None) -> list[str]:
    """The command line of the helper. It stays open, see strict.command.
    Claude may read `notes_folder` without asking, but not write there."""
    return [
        "claude",
        "--print",
        "--no-session-persistence",
        # Asks before risky actions, also if the settings of the user say
        # another mode. The questions come as events, see Chat.answer
        "--permission-mode=manual",
        "--permission-prompts=host",
        "--permission-prompt-tool=stdio",
        f"--settings={json.dumps(SETTINGS)}",
        f"--add-dir={notes_folder}",
        f"--append-system-prompt={notes.RULES.format(folder=notes_folder)}",
        # These need a menu of their own; without them Claude asks in the chat
        "--disallowedTools=AskUserQuestion,EnterPlanMode,ExitPlanMode",
        *([f"--model={model}"] if model else []),
        "--input-format=stream-json",
        "--output-format=stream-json",
        "--include-partial-messages",
        "--verbose",
    ]
