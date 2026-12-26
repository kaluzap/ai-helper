import pytest

from helper.context import ContextUse, short_name

MODEL = "claude-opus-5-6"


def start(tokens, model=MODEL):
    usage = {
        "input_tokens": 2,
        "cache_creation_input_tokens": 8,
        "cache_read_input_tokens": tokens - 10,
    }
    message = {"model": model, "usage": usage}
    return {"type": "stream_event", "event": {"type": "message_start", "message": message}}


def end(tokens):
    part = {"type": "message_delta", "usage": {"output_tokens": tokens}}
    return {"type": "stream_event", "event": part}


def result(**models):
    side_task = {"claude-haiku-5-5": {"contextWindow": 200}}
    return {
        "type": "result",
        "modelUsage": side_task | (models or {MODEL: {"contextWindow": 1000}}),
    }


def read(*events):
    context = ContextUse()
    for event in events:
        context.read(event)
    return context


def test_the_last_message_counts():
    context = read(start(100), end(20), start(130), end(30))
    assert context.shown is None  # the size comes with the result
    context.read(result())
    assert context.shown == {"model": MODEL, "name": "Opus 5.6", "used": 160, "size": 1000}
    # Less after Claude Code has made a summary of the chat
    for event in (start(50), end(5), result()):
        context.read(event)
    assert context.shown["used"] == 55


@pytest.mark.parametrize(
    "models",
    [
        {f"{MODEL}[1m]": {"contextWindow": 1000}},
        {"other-name": {"contextWindow": 1000, "canonicalModel": MODEL}},
    ],
)
def test_other_names_of_the_model(models):
    assert read(start(100), result(**models)).shown["size"] == 1000


def test_another_format_shows_nothing():
    strange = [
        {"type": "stream_event"},
        {"type": "stream_event", "event": {"type": "message_start", "message": None}},
        {"type": "stream_event", "event": {"type": "message_delta"}},
        {"type": "result"},
    ]
    assert read(*strange, start(100), *strange).shown is None
    assert read(start(100), {"type": "result", "modelUsage": {MODEL: {}}}).shown is None


@pytest.mark.parametrize(
    "model, name",
    [
        ("claude-opus-5-6", "Opus 5.6"),
        ("claude-sonnet-5", "Sonnet 5"),
        ("claude-haiku-4-5-20251001", "Haiku 4.5"),
        ("claude-sonnet-4-20250514", "Sonnet 4"),
        ("my-model", "my-model"),
    ],
)
def test_short_name(model, name):
    assert short_name(model) == name
