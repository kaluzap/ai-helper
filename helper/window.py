"""
The chat window: a small local web server, and Chrome or Chromium without tabs
or address bar as its window.

    venv/bin/python -m helper.window

The chat belongs to the server: it goes on when the window is closed, and is
gone when the server ends.

Other programs and websites can also send requests to a local server. So it
listens only on 127.0.0.1, checks the address and the origin of each request,
and gives and takes chat data only with a secret key, new at each start.
"""

import logging
import secrets
import shutil
import subprocess
import threading
from pathlib import Path

from flask import Flask, abort, request
from werkzeug.serving import make_server

from helper.chat import WORKSPACE, Chat, ChatEnded, new_text, tools_failed, tools_used

HOST = "127.0.0.1"
PORT = 8737
BROWSERS = ("google-chrome", "chromium")  # the first one found is used
# The page may load only its own files, and no other page may show it
PAGE_RULES = (
    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


class Conversation:
    """A chat and its messages, as the window shows them. The answers are read
    in a thread, so they go on when the window is closed."""

    def __init__(self, workspace: Path):
        self.id = secrets.token_hex(8)
        self.messages: list[dict] = []
        self.busy = False
        self._workspace = workspace
        self._stopped = False
        self._chat: Chat | None = None
        self._thread: threading.Thread | None = None

    def ask(self, question: str) -> None:
        """Starts the answer; `busy` is True until it is complete."""
        self._add("you", question)
        if self._chat is None:
            try:
                self._chat = Chat(self._workspace)
            except OSError as error:
                self._add("error", f"Claude Code does not start: {error}")
                return
        self.busy = True
        self._stopped = False
        self._thread = threading.Thread(target=self._answer, args=(question,), daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stops the answer; the chat goes on."""
        if not self.busy:
            return
        self._stopped = True
        try:
            self._chat.stop()
        except ChatEnded:
            pass  # the thread of the answer shows it

    def close(self) -> None:
        if self._chat is None:
            return
        self._chat.kill()
        if self._thread is not None:
            self._thread.join()
        self._chat.close()

    def _add(self, role: str, text: str) -> dict:
        message = {"role": role, "text": text}
        self.messages.append(message)
        return message

    def _answer(self, question: str) -> None:
        tools = {}
        try:
            for event in self._chat.ask(question):
                if text := new_text(event):
                    if self.messages[-1]["role"] != "helper":
                        self._add("helper", "")
                    self.messages[-1]["text"] += text
                for id_, name in tools_used(event).items():
                    tools[id_] = self._add("tool", name)
                for id_ in tools_failed(event):
                    if id_ in tools:
                        tools[id_]["text"] += ": refused or failed"
                if event.get("type") != "result" or not event.get("is_error"):
                    continue
                if self._stopped:
                    self._add("tool", "Stopped")
                else:
                    self._add("error", str(event.get("result") or event.get("subtype")))
        except ChatEnded as error:
            self._add("error", f"The helper has ended, please start a new chat. {error}")
        finally:
            self.busy = False


def create_app(key: str, port: int = PORT, workspace: Path = WORKSPACE) -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 1_000_000
    address = f"{HOST}:{port}"
    lock = threading.Lock()  # requests come in several threads
    app.conversation = Conversation(workspace)

    @app.before_request
    def check_request():
        # Another name for this computer is how a website would get around
        # the origin check (DNS rebinding)
        if request.host != address:
            abort(403)
        origin = request.headers.get("Origin")
        if origin != f"http://{address}" and (origin is not None or request.method == "POST"):
            abort(403)
        # The empty page and its files hold no secrets, and Chrome cannot send
        # the key when it opens them
        if request.endpoint in ("page", "static"):
            return
        if not secrets.compare_digest(request.headers.get("X-Key", "").encode(), key.encode()):
            abort(403)

    @app.after_request
    def add_rules(response):
        response.headers["Content-Security-Policy"] = PAGE_RULES
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/")
    def page():
        return app.send_static_file("index.html")

    @app.get("/chat")
    def chat():
        conversation = app.conversation
        # `busy` first: if it is False, the messages are complete
        return {
            "busy": conversation.busy,
            "id": conversation.id,
            "messages": conversation.messages,
        }

    @app.post("/ask")
    def ask():
        body = request.get_json()
        question = body.get("question") if isinstance(body, dict) else None
        if not isinstance(question, str) or not question.strip():
            abort(400)
        with lock:
            if app.conversation.busy:
                abort(409)
            app.conversation.ask(question.strip())
        return {}

    @app.post("/stop")
    def stop():
        with lock:
            app.conversation.stop()
        return {}

    @app.post("/new")
    def new():
        with lock:
            old, app.conversation = app.conversation, Conversation(workspace)
        old.close()
        return {}

    return app


def open_window(url: str) -> None:
    browser = next(filter(None, map(shutil.which, BROWSERS)), None)
    if browser is None:
        print(f"No Chrome or Chromium was found. Open this address in a browser:\n{url}")
        return
    subprocess.Popen(
        [browser, f"--app={url}"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        # Ctrl+C in the terminal must not close the other windows of the browser
        start_new_session=True,
    )


def main() -> None:
    WORKSPACE.mkdir(exist_ok=True)
    logging.getLogger("werkzeug").setLevel(logging.ERROR)  # no line per request
    key = secrets.token_urlsafe(32)
    app = create_app(key)
    try:
        server = make_server(HOST, PORT, app, threaded=True)
    except SystemExit:  # the port is in use, werkzeug has said so
        print("Is the helper already open? Then press Enter in its terminal to see the window.")
        raise
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    # Browsers do not send the part after '#' to any server; the page reads it
    url = f"http://{HOST}:{PORT}/#{key}"
    open_window(url)
    print("The helper is open. Enter: open the window again. Ctrl+C: end.")
    try:
        while True:
            try:
                input()
            except EOFError:  # no terminal: run until it is stopped
                thread.join()
            open_window(url)
    except KeyboardInterrupt:
        print("\nThe helper has ended.")
    finally:
        app.conversation.close()


if __name__ == "__main__":
    main()
