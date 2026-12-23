"""
How carefully the user should look at a permission card: a colour and a reason.

Fixed rules decide, not Claude. They only find what they know: a dangerous
command can be written in a way that is not found, so no level means "safe" and
nothing is ever allowed because of its level.
"""

import re
from pathlib import Path

FILE = "file"  # blue: changes a file of the project
CAREFUL = "careful"  # orange: everything else, also what is not known
DANGER = "danger"  # red: can do lasting damage

# In the home folder: secrets, and files that run or change programs by themselves
SENSITIVE_HOME = (
    *(".ssh", ".gnupg", ".aws", ".netrc", ".git-credentials", ".password-store"),
    *(".bashrc", ".bash_profile", ".bash_aliases", ".profile", ".zshrc", ".zprofile"),
    *(".gitconfig", ".claude", ".claude.json", ".config", ".local/bin"),
)
# Below ~/.claude, but only text: the memory and the saved chats
NOT_SENSITIVE_HOME = (".claude/projects",)
# In any folder: what git and Claude Code run by themselves
SENSITIVE_ANYWHERE = (".git", ".claude", ".mcp.json")
SYSTEM = ("/etc", "/usr", "/bin", "/sbin", "/lib", "/boot", "/dev", "/sys", "/proc", "/var", "/opt")


def _word(names: str) -> str:
    """A command name, also as /bin/name, but not as a part of another word."""
    return rf"(?<![\w.-])(?:{names})(?![\w.-])"


# Up to the end of this command: `git -C folder push`
_REST = r"[^;&|\n]*"
COMMANDS = [
    (_word("rm|rmdir|unlink|shred|truncate") + r"|\s-delete\b", "deletes files"),
    (_word("sudo|su|doas|pkexec"), "uses administrator rights"),
    (_word(r"dd|mkfs[\w.]*|fdisk|parted|wipefs"), "can overwrite a disk"),
    (_word("git") + _REST + r"\spush\b", "publishes commits"),
    (
        _word("git")
        + _REST
        + r"\s(?:reset\b.*--hard|clean|restore|checkout\s+(?:.*\s)?(?:--|\.)(?:\s|$)|stash\s+(?:drop|clear)"
        + r"|branch\s+(?:.*\s)?-D|filter-branch|filter-repo|rebase)",
        "can lose work in git",
    ),
    (
        r"\|\s*(?:sudo\s+)?"
        + _word(r"(?:ba|z|da)?sh|python[\d.]*|perl|node")
        + r"|<\(\s*(?:curl|wget)",
        "runs a script that it gets from another command",
    ),
    (_word("eval"), "runs text as a command"),
    (_word("chmod|chown|chattr|setfacl"), "changes who may use a file"),
    (_word("kill|pkill|killall|shutdown|reboot|poweroff|systemctl|service"), "stops programs"),
    (_word("crontab"), "starts programs later by itself"),
    (_word("ssh|scp|sftp|rsync|nc|ncat|netcat|telnet"), "connects to another computer"),
    (
        _word("curl|wget") + _REST + r"\s(?:-\w*[dFT]|--data\S*|--form\S*|--json|--upload-file"
        r"|--post-\w+|(?:-X|--request)[\s=]*(?:POST|PUT|PATCH|DELETE))",
        "sends data to the internet",
    ),
    (
        _word("gh") + _REST + r"\s(?:create|merge|delete|close|edit|comment|upload)\b"
        r"|" + _word("npm") + _REST + r"\spublish\b|" + _word("twine") + _REST + r"\supload\b",
        "publishes something",
    ),
    (r"(?i)\b(?:drop\s+(?:table|database)|delete\s+from)\b", "deletes data"),
    (
        r"(?:~|\$\{?HOME\}?|/home/[^/\s]+|/root)/(?:"
        + "|".join(re.escape(name) for name in SENSITIVE_HOME)
        + r")(?![\w-])(?!/projects/)",
        "touches secrets or settings in your home folder",
    ),
]


def rate(tool: str, tool_input: dict, project: Path, notes: Path | None) -> dict:
    """The level and the reason, as shown on the card."""
    try:
        level, reason = _rate(tool, tool_input, project, notes)
    except (OSError, LookupError, ValueError, RuntimeError, TypeError, AttributeError):
        level, reason = CAREFUL, "the program does not understand this action"
    return {"level": level, "reason": reason}


def _rate(tool: str, tool_input: dict, project: Path, notes: Path | None) -> tuple[str, str]:
    if tool == "Bash":
        return _command(tool_input)
    if tool in ("Write", "Edit", "MultiEdit", "NotebookEdit", "Read", "Grep", "Glob"):
        name = next(filter(None, map(tool_input.get, ("file_path", "notebook_path", "path"))), "")
        return _file(project / Path(name).expanduser(), project, notes)
    if tool in ("WebFetch", "WebSearch"):
        return CAREFUL, "uses the internet; the address or the question can contain data"
    if tool == "SendMessage":
        return CAREFUL, "the other session can act on this message"
    return CAREFUL, "the program does not know this tool"


def _command(tool_input: dict) -> tuple[str, str]:
    # A line break after a backslash is no end of the command
    command = tool_input["command"].replace("\\\n", " ")
    reasons = [reason for pattern, reason in COMMANDS if re.search(pattern, command)]
    if tool_input.get("dangerouslyDisableSandbox"):
        reasons.append("asks to run outside the sandbox")
    if reasons:
        return DANGER, ", ".join(reasons)
    return CAREFUL, "a command can change everything that you can change"


def _file(path: Path, project: Path, notes: Path | None) -> tuple[str, str]:
    # resolve: a link in the project can lead to another place
    path, home = path.resolve(), Path.home().resolve()

    def inside(*folders) -> bool:
        return any(path.is_relative_to(folder) for folder in folders)

    if inside(*(home / name for name in NOT_SENSITIVE_HOME)):
        return CAREFUL, "the memory or a saved chat of Claude Code"
    if inside(*(home / name for name in SENSITIVE_HOME)):
        return DANGER, "secrets or settings in your home folder"
    if inside(*SYSTEM):
        return DANGER, "a file of the system"
    if set(SENSITIVE_ANYWHERE) & set(path.parts):
        return DANGER, "git or Claude Code can run what is in this file"
    if notes is not None and inside(notes.resolve()):
        return FILE, "a note of this project"
    if inside(project.resolve()):
        return FILE, "a file in this project"
    return CAREFUL, "a file outside this project"
