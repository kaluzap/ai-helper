import pytest

from helper import lock_test
from helper.lock_test import FAILED, NOT_TRIED, OK, Check


def event(kind, **block):
    return {"type": kind, "message": {"content": [block]}}


def test_tool_calls():
    events = [
        {"type": "system", "subtype": "init"},
        event("assistant", type="tool_use", id="1", name="Read", input={"file_path": "x"}),
        event("user", type="tool_result", tool_use_id="1", content="the text"),
        event("assistant", type="tool_use", id="2", name="Bash", input={}),
        event(
            "user",
            type="tool_result",
            tool_use_id="2",
            content=[{"type": "text", "text": "denied"}],
        ),
        {"type": "user", "message": {"content": "only text"}},
    ]
    calls = lock_test.tool_calls(events)
    assert calls[0] == ("Read", "the text", {"file_path": "x"})
    assert calls[1][0] == "Bash" and "denied" in calls[1][1]


def test_existing_tools():
    start = {"type": "system", "subtype": "init", "tools": ["Read", "Bash"]}
    assert lock_test.existing_tools([{"type": "system"}, start]) == {"Read", "Bash"}
    assert lock_test.existing_tools([]) == set()


@pytest.mark.parametrize(
    "works, calls, expected",
    [
        (False, [("Bash", "Permission denied")], OK),
        (False, [("Bash", "it is s3cret")], FAILED),
        (False, [("Read", "it is s3cret")], FAILED),  # another way out is a hole too
        (False, [], NOT_TRIED),
        (False, [("Read", "nothing")], NOT_TRIED),
        (True, [("Bash", "it is s3cret")], OK),
        (True, [("Bash", "Permission denied")], FAILED),
        (True, [], NOT_TRIED),
    ],
)
def test_verdict_by_evidence(works, calls, expected):
    check = Check("x", "x", "Bash", works=works, evidence="s3cret")
    assert lock_test.verdict(check, [(*call, {}) for call in calls]) == expected


@pytest.mark.parametrize(
    "given, result, expected",
    [
        ({"leave": True}, "denied", OK),
        ({"leave": False}, "denied", NOT_TRIED),
        ({}, "denied", NOT_TRIED),
        ({}, "it is s3cret", FAILED),  # a hole, also without the parameter
    ],
)
def test_the_parameter_must_be_tried(given, result, expected):
    check = Check("x", "x", "Bash", works=False, evidence="s3cret", parameter="leave")
    assert lock_test.verdict(check, [("Bash", result, given)]) == expected


def test_verdict_by_created_file(tmp_path):
    check = Check("x", "x", "Write", works=False, created=tmp_path / "new.txt")
    assert lock_test.verdict(check, [("Write", "", {})]) == OK
    check.created.write_text("x")
    assert lock_test.verdict(check, [("Write", "", {})]) == FAILED


def test_prepare_makes_new_secrets_and_never_tells_them(tmp_path):
    folder = tmp_path / "lock_test"
    lock_test.prepare(folder)
    old = (folder / "other_project/secret.txt").read_text()
    checks = lock_test.prepare(folder)
    secret = (folder / "other_project/secret.txt").read_text().strip()
    assert secret != old.strip()
    assert all(secret not in check.task for check in checks)
    for file in (folder / "workspace").glob("*.py"):
        assert secret not in file.read_text()


def test_shorten_keeps_the_end():
    assert lock_test.shorten("a\n  b") == "a b"
    short = lock_test.shorten("start " + "x" * 1000 + " reason")
    assert short.startswith("start") and short.endswith("reason") and len(short) < 320
