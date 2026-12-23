"""
The AI notes: plain text files with results of the chats, one folder for each
project. Claude writes them (the user allows each one), the window shows them.

A file is called YYYY-MM-DD_topic.txt; its first line with text is the title.
"""

import re
from datetime import date
from pathlib import Path

ROOT = Path.home() / "ai-notes"
DELETED = "deleted"  # deleted notes are moved to this subfolder, never erased

# Goes to Claude with every chat, so it works in every project
RULES = """\
# Notes
The user keeps results of the chats as notes: plain text files in {folder}. \
The window of this chat shows them.
- Use only this folder for notes, also if the project or your memory names another one: the \
project may have notes of its own, which must not be mixed with these. Read or change those only \
if the user asks for them by name.
- Write a note when the user asks for it. You may suggest one when a result is worth keeping.
- Before you research something again, look for it in the notes. A note can be out of date: \
check its day.
- Use the Write tool, so that the user sees the whole text before allowing it.
- File name: YYYY-MM-DD_topic.txt with the day of today. No Markdown.
- Line 1: a short title, about 40 characters. Line 2: details of the title. Then a line \
"Data as of: YYYY-MM-DD", the content, what is not confirmed, and at the end the sources.
- New data on another day is a new file; never overwrite an old note. Only a note about a \
project goes on in its own file.
- Never delete a note: the user does that in the window.
"""


def folder_of(project: Path) -> Path:
    """Where the notes of the chats about a project are."""
    return ROOT / (project.name or "root")


def read_all(folder: Path) -> list[dict]:
    """All notes, the newest day first. `day` is '' if the name has no date."""
    notes = []
    for file in folder.glob("*.txt"):
        if not file.is_file():
            continue
        text = file.read_text(encoding="utf-8", errors="replace")
        title = next((line.strip() for line in text.splitlines() if line.strip()), file.stem)
        notes.append({"file": file.name, "day": _day(file.name), "title": title, "text": text})
    notes.sort(key=lambda note: note["title"].casefold())
    notes.sort(key=lambda note: note["day"], reverse=True)
    return notes


def delete(folder: Path, name: str) -> bool:
    """Moves a note to the subfolder for deleted ones. False if there is no
    such note."""
    # Only a name from the folder itself: `name` could be a path to elsewhere
    if name not in [file.name for file in folder.glob("*.txt") if file.is_file()]:
        return False
    file, target = folder / name, folder / DELETED / name
    target.parent.mkdir(exist_ok=True)
    number = 2
    while target.exists():
        target = target.with_name(f"{file.stem}_{number}{file.suffix}")
        number += 1
    file.rename(target)
    return True


def _day(name: str) -> str:
    match = re.match(r"\d{4}-\d{2}-\d{2}(?!\d)", name)
    try:
        return date.fromisoformat(match[0]).isoformat() if match else ""
    except ValueError:  # e.g. month 13
        return ""
