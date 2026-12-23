import json
from pathlib import Path

from helper import strict

WORKSPACE = Path("/home/someone/workspace")


def test_the_locks_are_on():
    settings = strict.settings(WORKSPACE)
    permissions, sandbox = settings["permissions"], settings["sandbox"]
    assert permissions["defaultMode"] == "dontAsk"
    assert permissions["blockReadsOutsideWorkingDirectories"] is True
    assert permissions["blockWritesOutsideWorkingDirectories"] is True
    assert sandbox["enabled"] is True
    assert sandbox["failIfUnavailable"] is True
    assert sandbox["allowUnsandboxedCommands"] is False
    assert sandbox["network"] == {"allowedDomains": [], "strictAllowlist": True}
    assert "~/" in sandbox["filesystem"]["denyRead"]
    assert sandbox["filesystem"]["allowRead"] == [str(WORKSPACE)]


def test_only_reading_is_allowed_by_default():
    assert strict.settings(WORKSPACE)["permissions"]["allow"] == ["Read", "Grep", "Glob"]
    allowed = strict.settings(WORKSPACE, ("Bash(date)",))["permissions"]["allow"]
    assert allowed == ["Read", "Grep", "Glob", "Bash(date)"]


def test_command():
    command = strict.command("--help me", WORKSPACE)
    assert {"--restricted", "--strict-mcp-config", "--permission-prompts=none"} <= set(command)
    # A question that looks like an option stays a question
    assert command[-2:] == ["--", "--help me"]
    (settings,) = [a.split("=", 1)[1] for a in command if a.startswith("--settings=")]
    assert json.loads(settings) == strict.settings(WORKSPACE)


def test_environment_without_the_session_that_started_it(monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_SOMETHING", "x")
    monkeypatch.setenv("OTHER", "y")
    environment = strict.environment()
    assert "CLAUDECODE" not in environment
    assert "CLAUDE_CODE_SOMETHING" not in environment
    assert environment["OTHER"] == "y"
