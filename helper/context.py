"""
How full the context of a chat is, and which model answers. Claude Code tells
both with each answer, so this asks it nothing.
"""

import re

INPUT = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")


class ContextUse:
    def __init__(self):
        # For the window: the model, its short name, the used tokens and the size
        # of the context. None until the first answer is complete
        self.shown: dict | None = None
        self._model = ""
        self._input = 0
        self._output = 0

    def read(self, event: dict) -> None:
        """Give it all events of the chat, but not those of subagents: they have
        a context of their own."""
        try:
            self._read(event)
        except (AttributeError, KeyError, TypeError):
            pass  # another format: only a display, the chat must go on without it

    def _read(self, event: dict) -> None:
        if event.get("type") == "stream_event":
            part = event["event"]
            # An answer with tools has several messages. Each one reads the whole
            # chat again, so the last one counts and not the sum
            if part.get("type") == "message_start":
                message = part["message"]
                self._input = sum(message["usage"].get(name) or 0 for name in INPUT)
                self._output = 0
                self._model = message["model"]
            elif part.get("type") == "message_delta":
                self._output = part["usage"]["output_tokens"]
        elif event.get("type") == "result" and self._model:
            size = _size(event["modelUsage"], self._model)
            if size:
                self.shown = {
                    "model": self._model,
                    "name": short_name(self._model),
                    "used": self._input + self._output,
                    "size": size,
                }


def _size(models: dict, model: str) -> int | None:
    """The size of the context of `model`. `models` also has those of side tasks."""
    for name, usage in models.items():
        # The name can end with an option, e.g. "[1m]"
        if model in (name.split("[")[0], usage.get("canonicalModel")):
            return usage.get("contextWindow")
    return None


def short_name(model: str) -> str:
    """'Opus 5.6' for 'claude-opus-5-6'; an unknown form stays as it is."""
    found = re.fullmatch(r"claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?:-\d{8})?", model)
    if not found:
        return model
    family, *version = found.groups()
    return f"{family.capitalize()} {'.'.join(filter(None, version))}"
