"""
A second start finds the helper that is already running and asks it to open its
window again: it may have no terminal, e.g. when it was started with an icon.

They talk over a socket file in the folder of the user in /run/user, which other
users cannot open. The only thing it can do is open the window; it never gives
out the key or a ticket.
"""

import os
import socket
import threading
from collections.abc import Callable
from pathlib import Path

SOCKET = Path(f"/run/user/{os.getuid()}/ai-helper.sock")
MAX_TEXT = 4096  # bytes, enough for the path of a folder


def ask_running(folder: str, path: Path = SOCKET) -> str | None:
    """Asks the running helper to open its window. `folder` is where the user
    wanted to work now. Gives the folder of the running helper, None if there
    is no running helper."""
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(5)
        try:
            connection.connect(str(path))
            connection.sendall(folder.encode("utf-8", "replace"))
            connection.shutdown(socket.SHUT_WR)
            return _read(connection) or None
        except OSError:  # no file, or one that an ended helper has left
            return None


def listen(
    folder: Callable[[], str], open_again: Callable[[str], None], path: Path = SOCKET
) -> None:
    """Calls `open_again` with the wanted folder at each second start. `folder`
    gives the folder of this helper, which can change. Call it
    only with the port in hand: then a socket file that is there is an old one."""
    server = socket.socket(socket.AF_UNIX)
    try:
        path.unlink(missing_ok=True)
        server.bind(str(path))
        path.chmod(0o600)
        server.listen()
    except OSError:
        server.close()
        raise
    threading.Thread(target=_serve, args=(server, folder, open_again), daemon=True).start()


def _serve(
    server: socket.socket, folder: Callable[[], str], open_again: Callable[[str], None]
) -> None:
    while True:
        connection, _ = server.accept()
        with connection:
            connection.settimeout(2)
            try:
                if wanted := _read(connection):
                    open_again(wanted)
                    connection.sendall(folder().encode("utf-8", "replace"))
            except OSError:  # the other side has gone, or the browser does not start
                pass


def _read(connection: socket.socket) -> str:
    data = b""
    while len(data) < MAX_TEXT and (piece := connection.recv(MAX_TEXT - len(data))):
        data += piece
    return data.decode("utf-8", "replace")
