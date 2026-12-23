"""
One conversation with a Claude Code that stays open, so it remembers the
earlier questions. Nothing of the chat is saved.

    venv/bin/python -m helper.chat

is a simple chat with the locked helper in the terminal, without a window.
"""

import base64
import json
import os
import re
import signal
import subprocess
import tempfile
import threading
from collections.abc import Iterator, Sequence
from pathlib import Path

from helper import strict

# The own folder of the locked helper, outside of this repository
WORKSPACE = Path.home() / "ai-helper-workspace"


# How the files of the images that Claude can see begin
IMAGE_TYPES = {
    "image/png": rb"\x89PNG\r\n\x1a\n",
    "image/jpeg": rb"\xff\xd8\xff",
    "image/gif": rb"GIF8[79]a",
    "image/webp": rb"RIFF.{4}WEBP",
}


class ChatEnded(Exception):
    """Claude Code ended before the answer was complete."""


class Chat:
    """Use it with `with`, or call close() at the end."""

    def __init__(self, command: list[str], folder: Path):
        """`command` is from helper/strict.py or helper/normal.py."""
        # A file and not a pipe: nobody reads it in between, a pipe could get full
        self._errors = tempfile.TemporaryFile("w+")
        self._input_lock = threading.Lock()  # stop() comes from another thread
        self._process = subprocess.Popen(
            command,
            cwd=folder,
            env=strict.environment(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self._errors,
            text=True,
            encoding="utf-8",
            # A group of its own, so that close() also ends what Claude started
            start_new_session=True,
        )

    def ask(self, question: str) -> Iterator[dict]:
        """Sends a question and gives the events of the answer as they come;
        the last one has the type 'result'. Read them all before the next
        question. Raises ChatEnded if Claude Code ends before that.
        Only for the locked helper: a normal one also works without a
        question, e.g. when another session writes to it."""
        self.send(question)
        for event in self.events():
            yield event
            if event.get("type") == "result":
                return

    def send(self, question: str, images: Sequence[bytes] = ()) -> None:
        """`images` are the contents of files of the IMAGE_TYPES."""
        content = question
        if images:
            content = [_image_block(image) for image in images]
            if question:
                content.append({"type": "text", "text": question})
        self._send({"type": "user", "message": {"role": "user", "content": content}})

    def events(self) -> Iterator[dict]:
        """All events as they come. Raises ChatEnded when Claude Code ends."""
        for line in self._process.stdout:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(event, dict):
                yield event
        raise ChatEnded(self._error_text())

    def stop(self) -> None:
        """Stops the answer, not the chat: ask() then soon gives its 'result',
        with is_error. Does nothing if there is no answer to stop."""
        request = {"subtype": "interrupt"}
        self._send({"type": "control_request", "request_id": "stop", "request": request})

    def answer(self, event: dict, allow: bool) -> None:
        """Answers a 'control_request' event: may Claude use this tool, with
        exactly this input? Other requests are not supported."""
        request = event["request"]
        response = {"subtype": "success", "request_id": event["request_id"]}
        if request.get("subtype") != "can_use_tool":
            response |= {"subtype": "error", "error": "Not supported"}
        elif allow:
            response["response"] = {"behavior": "allow", "updatedInput": request["input"]}
        else:
            response["response"] = {"behavior": "deny", "message": "The user refused this."}
        self._send({"type": "control_response", "response": response})

    def kill(self) -> None:
        """Ends Claude Code and all it started, at once. May be called from
        another thread while ask() waits: ask() then raises ChatEnded."""
        try:
            os.killpg(self._process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    def close(self) -> None:
        try:
            self._process.stdin.close()  # Claude Code ends when the input ends
        except OSError:
            pass
        try:
            self._process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        self.kill()
        self._process.wait()
        self._process.stdout.close()
        self._errors.close()

    def __enter__(self) -> "Chat":
        return self

    def __exit__(self, *_) -> None:
        self.close()

    def _send(self, message: dict) -> None:
        try:
            with self._input_lock:
                self._process.stdin.write(json.dumps(message) + "\n")
                self._process.stdin.flush()
        except (OSError, ValueError):  # it has ended, or close() was called
            raise ChatEnded(self._error_text()) from None

    def _error_text(self) -> str:
        if self._errors.closed:
            return "The chat is closed."
        self._errors.seek(0)
        return self._errors.read().strip() or "Claude Code ended without a message."


def image_type(image: bytes) -> str | None:
    """The type by the content; None if Claude cannot see such a file."""
    for name, start in IMAGE_TYPES.items():
        if re.match(start, image, re.DOTALL):
            return name
    return None


def _image_block(image: bytes) -> dict:
    data = base64.b64encode(image).decode()
    source = {"type": "base64", "media_type": image_type(image), "data": data}
    return {"type": "image", "source": source}


def new_text(event: dict) -> str:
    """The piece of the answer in this event, '' if it has none."""
    if event.get("type") != "stream_event":
        return ""
    delta = event.get("event", {}).get("delta", {})
    return delta.get("text", "") if delta.get("type") == "text_delta" else ""


def _blocks(event: dict, event_type: str, block_type: str) -> list[dict]:
    if event.get("type") != event_type:
        return []
    content = event.get("message", {}).get("content")
    if not isinstance(content, list):  # it can be only a text
        return []
    return [block for block in content if block.get("type") == block_type]


def tools_used(event: dict) -> dict[str, str]:
    """The tools that Claude calls in this event: the id of the call and the name."""
    return {block["id"]: block["name"] for block in _blocks(event, "assistant", "tool_use")}


def tools_failed(event: dict) -> list[str]:
    """The ids of the calls that were refused or failed, as told by this event."""
    results = _blocks(event, "user", "tool_result")
    return [block["tool_use_id"] for block in results if block.get("is_error")]


def main() -> None:
    WORKSPACE.mkdir(exist_ok=True)
    print(f"Folder of the helper: {WORKSPACE}. End with Ctrl+D.")
    with Chat(strict.command(WORKSPACE), WORKSPACE) as chat:
        while True:
            try:
                question = input("\n> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return
            if not question:
                continue
            try:
                for event in chat.ask(question):
                    print(new_text(event), end="", flush=True)
                    for name in tools_used(event).values():
                        print(f"\n[{name}]", flush=True)
                    if event.get("type") == "result" and event.get("is_error"):
                        print(f"\nError: {event.get('result') or event.get('subtype')}")
            except KeyboardInterrupt:
                print()
                return
            except ChatEnded as error:
                print(f"\nThe helper has ended: {error}")
                return
            print()


if __name__ == "__main__":
    main()
