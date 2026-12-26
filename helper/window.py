"""
The chat window: a small local web server, and Chrome or Chromium without tabs
or address bar as its window.

    venv/bin/python -m helper.window [folder]
    venv/bin/python -m helper.window --locked

The chat belongs to the server: it goes on when the window is closed. A second
start opens the window again, see helper/running.py; "Quit" ends the server. The
chats of the normal helper are saved, see helper/chats.py.

Other programs and websites can also send requests to a local server. So it
listens only on 127.0.0.1, checks the address and the origin of each request,
and gives and takes chat data only with a secret key, new at each start.
"""

import argparse
import base64
import json
import logging
import os
import secrets
import shutil
import signal
import subprocess
import threading
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from flask import Flask, abort, request
from werkzeug.serving import make_server

from helper import images as shown_images
from helper import folders, normal, notes, risk, running, strict
from helper.chat import (
    WORKSPACE,
    Chat,
    ChatEnded,
    image_type,
    new_text,
    tools_failed,
    tools_used,
)
from helper.chats import SavedChats, one_line, title
from helper.context import ContextUse

HOST = "127.0.0.1"
PORT = 8737
# Starts Claude Code for the chat with this id; True: goes on with a saved chat
StartChat = Callable[[str, bool], Chat]
BROWSERS = ("google-chrome", "chromium")  # the first one found is used
MAX_REQUEST = 1_000_000
# For a question with images, see also helper/static/window.js
MAX_QUESTION = 10_000_000
MAX_IMAGES = 5
MAX_IMAGE = 3_750_000  # bytes of the file
# The page may load only its own files, and no other page may show it. blob: is
# an image that the user has pasted or that the page got from this server, never
# one from the web
PAGE_RULES = (
    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
    "img-src blob:; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


def describe(tool_input: dict) -> str:
    """All that Claude wants to give to a tool, for the eyes of the user.
    Invisible characters are shown as codes: they could hide something."""
    lines = [
        f"{name}: {value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)}"
        for name, value in tool_input.items()
    ]
    return "".join(
        c if c.isprintable() or c in "\n\t" else f"\\u{ord(c):04x}" for c in "\n".join(lines)
    )


@dataclass(frozen=True)
class Project:
    """The folder where Claude works, and what belongs to it. Without
    `notes_folder` there are no notes, without `saved` no saved chats."""

    folder: str
    start_chat: StartChat
    notes_folder: Path | None = None
    saved: SavedChats | None = None

    def rate(self, tool: str, tool_input: dict) -> dict:
        """The level and the reason for a card, see helper/risk.py."""
        return risk.rate(tool, tool_input, Path(self.folder), self.notes_folder)


class Conversation:
    """A chat and its messages, as the window shows them. A thread reads all
    that Claude Code says, so it goes on when the window is closed."""

    def __init__(self, project: Project, old_id: str | None = None):
        """`old_id` opens a saved chat."""
        self.project = project
        saved = project.saved
        self.id = old_id or str(uuid.uuid4())
        self.messages: list[dict]
        self.messages, self.name = saved.load(old_id) if old_id else ([], "")
        self._old = old_id is not None
        self._saved = saved
        self._closing = False
        self.busy = False
        self._stopped = False
        self._chat: Chat | None = None
        self._thread: threading.Thread | None = None
        self._tools: dict[str, dict] = {}  # the message of each tool call
        # The questions without an answer: the event and the message of each
        self._open: dict[str, tuple[dict, dict]] = {}
        # Pasted images that are not saved (yet): the name and the content
        self._images: dict[str, bytes] = {}
        self._turn_start: int | None = None  # the first message of this answer
        self.context = ContextUse()

    def ask(self, question: str, images: Sequence[bytes] = ()) -> None:
        """Sends a question; `busy` is True until the answer is complete. The
        messages only name the images: the page often fetches all of them."""
        new = {uuid.uuid4().hex: image for image in images}
        self._images |= new
        self._add("you", question, **({"images": list(new)} if new else {}))
        if self._chat is None and self._old and not self._saved.can_continue(self.id):
            self._add("error", "Claude Code no longer has this chat. Please start a new one.")
            return
        # Before the thread starts: it sets `busy` to False at the end
        self.busy = True
        self._stopped = False
        try:
            if self._chat is None:
                self._chat = self.project.start_chat(self.id, self._old)
                self._thread = threading.Thread(target=self._read, daemon=True)
                self._thread.start()
            self._save()
            self._chat.send(question, images)
        except OSError as error:
            self.busy = False
            self._add("error", f"Claude Code does not start: {error}")
        except ChatEnded:
            self.busy = False
            self._add("error", "The helper has ended, please start a new chat.")

    def answer(self, id_: str, allow: bool) -> bool:
        """The user allows or refuses what Claude asked. False if the question
        is not open any more."""
        # pop: only one answer, also with two windows
        event, message = self._open.pop(id_, (None, None))
        if event is None:
            return False
        message["state"] = "Allowed" if allow else "Refused"
        try:
            self._chat.answer(event, allow)
        except ChatEnded:
            pass  # the thread shows it
        return True

    def image(self, name: str) -> tuple[bytes, str] | None:
        """The content and the type of an image that the user has pasted."""
        # First here, then the file: _save() writes it before it goes from here
        if content := self._images.get(name):
            return content, image_type(content)
        return self._saved.image(self.id, name) if self._saved else None

    def rename(self, name: str) -> None:
        """'' goes back to the first question as the name."""
        self.name = one_line(name)
        if self._saved is not None:
            self._saved.rename(self.id, self.name)

    def stop(self) -> None:
        """Stops the answer and refuses the open questions; the chat goes on."""
        if not self.busy and not self._open:
            return
        self._stopped = self.busy
        for id_ in list(self._open):
            self.answer(id_, False)
        try:
            self._chat.stop()
        except ChatEnded:
            pass

    def close(self) -> None:
        if self._chat is None:
            return
        self._closing = True
        self._chat.kill()
        self._thread.join()
        self._chat.close()

    def _add(self, role: str, text: str, **more) -> dict:
        message = {"role": role, "text": text, **more}
        self.messages.append(message)
        return message

    def _save(self) -> None:
        if self._saved is None:
            return
        try:
            self._saved.save(self.id, self.messages, self.name)
            # After the chat: no image without a chat, nobody could delete it
            for name, content in list(self._images.items()):
                self._saved.save_image(self.id, name, content)
                self._images.pop(name, None)
        except OSError as error:
            self._add("error", f"The chat was not saved: {error}")

    def _read(self) -> None:
        try:
            for event in self._chat.events():
                self._show(event)
        except ChatEnded as error:
            if not self._closing:
                self._add("error", f"The helper has ended, please start a new chat. {error}")
        except Exception as error:  # e.g. a new version of Claude Code writes another format
            # Without this thread nobody reads the answers: end it, and say so
            self._chat.kill()
            self._add(
                "error",
                "The helper does not understand Claude Code and has ended this chat, please "
                f"start a new one. {type(error).__name__}: {error}",
            )
        finally:
            for id_ in list(self._open):
                self._cancel(id_)
            self._save()
            self.busy = False

    def _show(self, event: dict) -> None:
        kind = event.get("type")
        if kind == "control_request":
            self._question(event)
            return
        if kind == "control_cancel_request":
            self._cancel(event.get("request_id"))
            return
        # The steps of a subagent, which can go on after the answer
        if event.get("parent_tool_use_id"):
            return
        self.context.read(event)
        if kind in ("stream_event", "assistant"):
            # Also without a question: another session has written, or a
            # command in the background has ended
            self.busy = True
            if self._turn_start is None:
                self._turn_start = len(self.messages)
        if text := new_text(event):
            # A new answer never goes on in the text of the one before
            if len(self.messages) == self._turn_start or self.messages[-1]["role"] != "helper":
                self._add("helper", "")
            self.messages[-1]["text"] += text
        for id_, name in tools_used(event).items():
            self._tools[id_] = self._add("tool", name)
        for id_ in tools_failed(event):
            if id_ in self._tools:
                self._tools[id_]["text"] += ": refused or failed"
        if kind == "result":
            self._end_of_answer(event)

    def _end_of_answer(self, event: dict) -> None:
        origin = event.get("origin") or {}
        if origin.get("kind") == "peer":
            # Only now it is known that this was the answer to another session
            text = f"Message from the session \"{origin.get('name')}\":\n{origin.get('body')}"
            start = len(self.messages) if self._turn_start is None else self._turn_start
            self.messages.insert(start, {"role": "peer", "text": text})
        if self._stopped:
            self._add("tool", "Stopped")
        elif event.get("is_error"):
            self._add("error", str(event.get("result") or event.get("subtype")))
        self._stopped = False
        self._turn_start = None
        self._save()
        self.busy = False

    def _question(self, event: dict) -> None:
        request, id_ = event["request"], event["request_id"]
        if request.get("subtype") != "can_use_tool":
            self._chat.answer(event, False)
            return
        text = describe(request["input"])
        # First known, then shown: a fast click must find it
        message = {"role": "question", "text": text, "id": id_, "state": "open"}
        message["tool"] = request["tool_name"]
        message["risk"] = self.project.rate(request["tool_name"], request["input"])
        self._open[id_] = (event, message)
        self.messages.append(message)

    def _cancel(self, id_: str) -> None:
        _, message = self._open.pop(id_, (None, None))
        if message is not None:
            message["state"] = "Not needed any more"


def read_images(images: object) -> list[bytes] | None:
    """The images of a request, sent as base64. None if one of them is not an
    image for Claude, or if they are too many or too large."""
    if not isinstance(images, list) or len(images) > MAX_IMAGES:
        return None
    try:
        files = [base64.b64decode(image, validate=True) for image in images]
    except (TypeError, ValueError):
        return None
    good = all(len(file) <= MAX_IMAGE and image_type(file) for file in files)
    return files if good else None


def create_app(
    key: str,
    start_chat: StartChat,
    folder: str = "",
    port: int = PORT,
    notes_folder: Path | None = None,
    saved: SavedChats | None = None,
    end: Callable[[], None] = lambda: None,
    open_project: Callable[[Path], Project] | None = None,
) -> Flask:
    """The first four are for the first Project. `end` ends the helper, for "Quit".
    Without `open_project` the user cannot change the folder. Give the window a
    ticket of app.new_ticket()."""
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = MAX_REQUEST
    address = f"{HOST}:{port}"
    lock = threading.Lock()  # requests come in several threads

    # The project belongs to the conversation: both always change together
    app.conversation = Conversation(Project(folder, start_chat, notes_folder, saved))
    tickets: dict[str, str] = {}  # with the notice for the window

    def new_ticket(notice: str = "") -> str:
        """Opens one window: it is changed for the key, once. The key itself
        would stay readable in the command line of the browser. The window
        shows the `notice`."""
        tickets.clear()
        ticket = secrets.token_urlsafe(32)
        tickets[ticket] = notice
        return ticket

    app.new_ticket = new_ticket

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
        # the key when it opens them. The login checks its ticket
        if request.endpoint in ("page", "static", "login"):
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

    @app.post("/login")
    def login():
        body = request.get_json()
        ticket = body.get("ticket") if isinstance(body, dict) else None
        with lock:
            if not isinstance(ticket, str) or ticket not in tickets:
                abort(403)
            notice = tickets.pop(ticket)
        return {"key": key, "notice": notice}

    @app.get("/chat")
    def chat():
        conversation = app.conversation
        project = conversation.project
        # `busy` first: if it is False, the messages are complete
        return {
            "busy": conversation.busy,
            "context": conversation.context.shown,
            "folder": project.folder,
            "folders": open_project is not None,
            "id": conversation.id,
            "messages": conversation.messages,
            "notes": project.notes_folder is not None,
            "saved": project.saved is not None,
            "title": title(conversation.messages, conversation.name),
        }

    @app.post("/ask")
    def ask():
        request.max_content_length = MAX_QUESTION
        body = request.get_json()
        question = body.get("question") if isinstance(body, dict) else None
        if not isinstance(question, str):
            abort(400)
        images = read_images(body.get("images", []))
        if images is None or not (question.strip() or images):
            abort(400)
        with lock:
            if app.conversation.busy:
                abort(409)
            app.conversation.ask(question.strip(), images)
        return {}

    @app.post("/answer")
    def answer():
        body = request.get_json()
        # `allow` must be exactly true or false
        if not isinstance(body, dict) or not isinstance(body.get("allow"), bool):
            abort(400)
        if not app.conversation.answer(str(body.get("id")), body["allow"]):
            abort(409)
        return {}

    @app.post("/stop")
    def stop():
        with lock:
            app.conversation.stop()
        return {}

    @app.post("/quit")
    def quit_helper():
        response = app.make_response({})
        response.call_on_close(end)  # first the window gets its answer
        return response

    @app.post("/new")
    def new():
        with lock:
            change_chat()
        return {}

    def change_chat(old_id: str | None = None, project: Project | None = None) -> None:
        # First closed, then read: closing saves the last messages
        app.conversation.close()
        app.conversation = Conversation(project or app.conversation.project, old_id)

    @app.get("/folders")
    def all_folders():
        if open_project is None:
            abort(404)
        return {"folders": folders.recent()}

    @app.post("/folders/open")
    def open_folder():
        """Changes the folder. Answers with a `problem`, or with the `folder`
        and its `warnings` if the user has to trust it first."""
        if open_project is None:
            abort(404)
        body = request.get_json()
        text = body.get("folder") if isinstance(body, dict) else None
        if not isinstance(text, str):
            abort(400)
        path = folders.find(text)
        if path is None:
            return {"problem": "There is no such folder. Write the full path, or begin with ~/"}
        # `trust` must be exactly true
        if body.get("trust") is not True and not folders.trusted(path):
            return {"folder": str(path), "warnings": folders.warnings(path)}
        with lock:
            if str(path) != app.conversation.project.folder:
                try:
                    project = open_project(path)
                    folders.add(path)
                except OSError as error:
                    return {"problem": f"This folder does not open: {error}"}
                change_chat(project=project)
        return {}

    def saved_id() -> str:
        """The id in the request, only if it is a saved chat of this project."""
        body = request.get_json()
        id_ = body.get("id") if isinstance(body, dict) else None
        saved = app.conversation.project.saved
        if saved is None or id_ not in [chat["id"] for chat in saved.all()]:
            abort(404)
        return id_

    @app.post("/rename")
    def rename():
        body = request.get_json()
        name = body.get("name") if isinstance(body, dict) else None
        if not isinstance(name, str):
            abort(400)
        with lock:
            app.conversation.rename(name)
        return {}

    @app.get("/chats")
    def chats():
        saved = app.conversation.project.saved
        if saved is None:
            abort(404)
        return {"chats": saved.all()}

    @app.post("/chats/open")
    def open_chat():
        with lock:
            id_ = saved_id()
            if id_ != app.conversation.id:
                change_chat(id_)
        return {}

    @app.post("/chats/delete")
    def delete_chat():
        with lock:
            id_ = saved_id()
            if id_ == app.conversation.id:
                change_chat()
            app.conversation.project.saved.delete(id_)
        return {}

    @app.get("/notes")
    def all_notes():
        notes_folder = app.conversation.project.notes_folder
        if notes_folder is None:
            abort(404)
        return {"folder": str(notes_folder), "notes": notes.read_all(notes_folder)}

    @app.get("/images/<name>")
    def image(name: str):
        """An image of an answer. The page asks with the key, as for the chat."""
        notes_folder = app.conversation.project.notes_folder
        found = notes_folder and shown_images.read(shown_images.folder_of(notes_folder), name)
        if not found:
            abort(404)
        content, kind = found
        return app.response_class(content, mimetype=kind)

    @app.get("/pasted/<name>")
    def pasted(name: str):
        """An image that the user has pasted, only of the open chat."""
        found = app.conversation.image(name)
        if not found:
            abort(404)
        content, kind = found
        return app.response_class(content, mimetype=kind)

    @app.post("/notes/delete")
    def delete_note():
        body = request.get_json()
        name = body.get("file") if isinstance(body, dict) else None
        notes_folder = app.conversation.project.notes_folder
        if notes_folder is None or not notes.delete(notes_folder, name):
            abort(404)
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


def normal_project(folder: Path) -> Project:
    """For the normal helper."""
    notes_folder = notes.folder_of(folder)
    shown_images.folder_of(notes_folder).mkdir(parents=True, exist_ok=True)

    def start_chat(id_: str, go_on: bool) -> Chat:
        return Chat(normal.command(notes_folder, id_, go_on), folder)

    return Project(str(folder), start_chat, notes_folder, SavedChats(folder))


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="python -m helper.window", description="A chat window with Claude Code."
    )
    parser.add_argument("folder", nargs="?", type=Path, help="where Claude works (default: here)")
    parser.add_argument(
        "--locked", action="store_true", help="the locked helper, in its own folder"
    )
    args = parser.parse_args()
    if args.locked:
        if args.folder:
            parser.error("the locked helper has its own folder")
        folder, name = WORKSPACE, f"{WORKSPACE} (locked)"
    else:
        folder = (args.folder or Path()).resolve()
        if not folder.is_dir():
            parser.error(f"there is no folder {folder}")
        name = str(folder)

    # Before anything is made for this folder
    if other := running.ask_running(name):
        print(f"The helper is already running in {other}. Its window opens again.")
        return
    if args.locked:
        folder.mkdir(exist_ok=True)
        project = Project(name, lambda *_: Chat(strict.command(folder), folder))
    else:
        normal.leave_own_venv(os.environ)
        project = normal_project(folder)

    logging.getLogger("werkzeug").setLevel(logging.ERROR)  # no line per request
    key = secrets.token_urlsafe(32)

    # Also when the program that started the helper ignores Ctrl+C
    signal.signal(signal.SIGINT, signal.default_int_handler)

    def end() -> None:
        """The same as Ctrl+C in the terminal."""
        signal.pthread_kill(threading.main_thread().ident, signal.SIGINT)

    app = create_app(
        key,
        project.start_chat,
        project.folder,
        PORT,
        project.notes_folder,
        project.saved,
        end,
        None if args.locked else normal_project,
    )
    try:
        server = make_server(HOST, PORT, app, threaded=True)
    except SystemExit:  # the port is in use, werkzeug has said so
        print("Is it a helper that does not answer? This ends it: pkill -INT -f helper.window")
        raise
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    # Browsers do not send the part after '#' to any server; the page reads it
    def open_new_window(notice: str = ""):
        open_window(f"http://{HOST}:{PORT}/#{app.new_ticket(notice)}")

    def now_in() -> str:
        return app.conversation.project.folder

    def open_again(wanted: str) -> None:
        how = "quit it first" if args.locked else "click the project name or quit it first"
        other = f"The helper still works in {now_in()}. For {wanted}, {how}."
        open_new_window("" if wanted == now_in() else other)

    try:
        running.listen(now_in, open_again)
    except OSError as error:
        print(f"A second start will not find this helper: {error}")
    if not args.locked:
        try:
            folders.add(folder)
        except OSError as error:
            print(f"This folder will not be in the list of folders: {error}")
    open_new_window()
    print(f"Claude works in {project.folder}.")
    print("The helper is open. Enter: open the window again. Ctrl+C: end.")
    try:
        while True:
            try:
                input()
            except EOFError:  # no terminal: run until it is stopped
                thread.join()
            open_new_window()
    except KeyboardInterrupt:
        print("\nThe helper has ended.")
    finally:
        app.conversation.close()


if __name__ == "__main__":
    main()
