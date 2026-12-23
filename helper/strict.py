"""
The strict helper: Claude Code without its screen, locked into one folder.

Two locks work together:
- the permission rules, for Claude's own file tools (Read, Write, ...)
- the sandbox, for shell commands and everything they start (Python, ...)

`python -m helper.lock_test` checks both with a real Claude.
"""

import json
import os
import subprocess
from pathlib import Path

# The built-in tools that exist for the helper; there are no others
TOOLS = ("Read", "Grep", "Glob", "Write", "Bash")
# What runs without asking. Nobody can answer a question, so everything else
# is denied: no shell command and no writing yet.
ALLOWED = ("Read", "Grep", "Glob")
# Where personal files are. Shell commands cannot read these folders, except
# for the workspace.
PRIVATE_FOLDERS = ("~/", "/home", "/root", "/media", "/mnt", "/srv")
DEFAULT_MODEL = "sonnet"


def settings(workspace: Path, extra_allowed: tuple[str, ...] = ()) -> dict:
    """The Claude Code settings of a helper that lives in `workspace`.
    `extra_allowed` are more permission rules, e.g. 'Bash(date)'."""
    return {
        "permissions": {
            "defaultMode": "dontAsk",
            "allow": [*ALLOWED, *extra_allowed],
            "deny": ["WebFetch", "WebSearch"],
            "blockReadsOutsideWorkingDirectories": True,
            "blockWritesOutsideWorkingDirectories": True,
        },
        "sandbox": {
            "enabled": True,
            # Without the sandbox the helper must not start at all
            "failIfUnavailable": True,
            # No second try outside the sandbox
            "allowUnsandboxedCommands": False,
            "autoAllowBashIfSandboxed": False,
            "network": {"allowedDomains": [], "strictAllowlist": True},
            "filesystem": {
                "denyRead": list(PRIVATE_FOLDERS),
                "allowRead": [str(workspace)],
            },
        },
    }


def command(
    prompt: str,
    workspace: Path,
    extra_allowed: tuple[str, ...] = (),
    model: str = DEFAULT_MODEL,
) -> list[str]:
    """The command line of one question to the helper."""
    return [
        "claude",
        "--print",
        # Ignores the user, project and local settings, which could allow
        # more, and keeps the file tools in the workspace
        "--restricted",
        # No MCP servers (mail, drive, ...)
        "--strict-mcp-config",
        "--no-session-persistence",
        "--permission-mode=dontAsk",
        "--permission-prompts=none",
        f"--tools={','.join(TOOLS)}",
        f"--settings={json.dumps(settings(workspace, extra_allowed))}",
        f"--model={model}",
        "--output-format=stream-json",
        "--verbose",
        "--",
        prompt,
    ]


def environment() -> dict[str, str]:
    """The environment without the variables of a Claude Code session that
    may have started this program: the helper is a session of its own."""
    return {
        name: value
        for name, value in os.environ.items()
        if name != "CLAUDECODE" and not name.startswith("CLAUDE_CODE_")
    }


def ask(
    prompt: str,
    workspace: Path,
    extra_allowed: tuple[str, ...] = (),
    model: str = DEFAULT_MODEL,
    timeout: float = 180,
) -> subprocess.CompletedProcess:
    """Asks the helper one question and waits for the end. The output is one
    JSON event per line."""
    return subprocess.run(
        command(prompt, workspace, extra_allowed, model),
        cwd=workspace,
        env=environment(),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
