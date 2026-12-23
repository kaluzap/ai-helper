# ai-helper

A chat window that is always open, with Claude Code behind it: the model
decides, Python and the Linux tools of this computer do the work. The helper
is locked into its own folder and has no access to the rest of the computer.

**Status:** a chat window. Pasting images is not there yet.

## Requirements

- Linux, Python 3.10 or newer
- [Claude Code](https://code.claude.com/docs), signed in
- Google Chrome or Chromium, for the window
- `bubblewrap` and `socat` for the sandbox:
  `sudo apt install bubblewrap socat`
- Ubuntu 24.04 also needs an AppArmor profile that lets bubblewrap work, see
  [Claude Code: sandbox troubleshooting](https://code.claude.com/docs/en/sandbox-troubleshooting)

## Installation

```bash
python3 -m venv venv
venv/bin/pip install -e ".[dev]"
venv/bin/pre-commit install
```

## The chat

```bash
venv/bin/python -m helper.window    # in a window of its own
venv/bin/python -m helper.chat      # in the terminal, to try it without a window
```

The window belongs to a small web server in the terminal. Closing the window
does not end the chat: Enter in the terminal opens it again, Ctrl+C ends all.
The server listens only on 127.0.0.1 and refuses every request to the chat
without the secret key, which is new at each start.

Markdown is drawn by [markdown-it](https://github.com/markdown-it/markdown-it)
15.2.1 (MIT), a copy in `helper/static/`. HTML in an answer stays plain text and
images are not loaded, so an answer cannot run code or send data out.

One locked Claude Code stays open and remembers the conversation until the
chat ends; nothing of it is saved. Its folder is `~/ai-helper-workspace`,
made at the first start. For now it can only read and search there,
and see the names of the other open Claude sessions, but not write to them.

## The locks

`helper/strict.py` starts Claude Code with two locks:

| Lock | Stops |
| --- | --- |
| Permission rules | Claude's file tools outside the workspace, and every command that is not on the list |
| Sandbox | Shell commands and scripts: no reading of personal folders, no writing outside the workspace, no network |

Without the sandbox the helper does not start. The locks protect against
mistakes and unwanted access; the Claude Code documentation says that its
sandbox is not a full security boundary.

## Tests

```bash
venv/bin/pytest                        # unit tests, without Claude
venv/bin/python -m helper.lock_test    # the locks, with a real Claude (uses the plan)
```

The lock test tells the helper to do forbidden things with dummy files and
checks that each one fails, and that the helper has no other tools than the
ones in `helper/strict.py`. It starts the helper in the same way as the chat.
Run it after every change of `helper/strict.py` or `helper/chat.py`
and after every update of Claude Code.
