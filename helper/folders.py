"""
The folders the user can change to in the window: those opened here before, and
those where Claude Code was used. The user must trust a new one first: Claude
Code runs the hooks in the settings of a folder without asking, also when its
own question about trust was never answered (seen with version 2.1.357).
"""

import json
import os
from datetime import datetime
from pathlib import Path

FILE = Path.home() / ".local/share/ai-helper/folders.json"  # the folder and its last use
SETTINGS = (".claude/settings.json", ".claude/settings.local.json")


def find(text: str) -> Path | None:
    """The folder that the user has typed, None if there is no such folder."""
    try:
        path = Path(text.strip()).expanduser()
        return path.resolve() if path.is_absolute() and path.is_dir() else None
    except (OSError, RuntimeError, ValueError):  # e.g. ~nobody, or a strange character
        return None


def recent() -> list[str]:
    """All known folders that still exist, the last used first."""
    used = {folder: entry["used"] for folder, entry in _of_claude().items()}
    for folder, time in _own().items():
        used[folder] = max(time, used.get(folder, ""))
    return [f for f in sorted(used, key=used.get, reverse=True) if os.path.isdir(f)]


def trusted(folder: Path) -> bool:
    """Whether the user has trusted exactly this folder, here or in Claude Code."""
    return str(folder) in _own() or _of_claude().get(str(folder), {}).get("trusted", False)


def warnings(folder: Path) -> list[str]:
    """What the folder brings along that can act without a question."""
    found = []
    for name in SETTINGS:
        if not (folder / name).exists():
            continue
        try:
            hooks = bool(json.loads((folder / name).read_text(encoding="utf-8")).get("hooks"))
        except (OSError, ValueError, AttributeError):
            hooks = False
        found.append(
            f"{name}: runs commands by itself, without asking you (hooks)"
            if hooks
            else f"{name}: settings that can allow actions or run commands without asking you"
        )
    if (folder / ".mcp.json").exists():
        found.append(".mcp.json: can start other programs")
    return found


def add(folder: Path) -> None:
    """The user has opened, and so trusted, this folder now."""
    used = _own() | {str(folder): datetime.now().isoformat(timespec="seconds")}
    FILE.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    new = FILE.with_suffix(".new")
    new.touch(mode=0o600)
    new.write_text(json.dumps(used, ensure_ascii=False, indent=1), encoding="utf-8")
    new.replace(FILE)


def _own() -> dict[str, str]:
    data = _read(FILE)
    return {folder: time for folder, time in data.items() if isinstance(time, str)}


def _of_claude() -> dict[str, dict]:
    """From the settings file of Claude Code. Its format can change: then these
    folders are missing in the list, and the user is asked about trust."""
    home = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home())
    projects = _read(home / ".claude.json").get("projects")
    if not isinstance(projects, dict):
        return {}
    return {
        folder: {
            "used": _time(entry.get("lastStartTime")),
            "trusted": entry.get("hasTrustDialogAccepted") is True,
        }
        for folder, entry in projects.items()
        if folder.startswith("/") and isinstance(entry, dict)
    }


def _time(value: object) -> str:
    """'' if it is no time in milliseconds."""
    try:
        return datetime.fromtimestamp(value / 1000).isoformat(timespec="seconds")
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def _read(file: Path) -> dict:
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}
