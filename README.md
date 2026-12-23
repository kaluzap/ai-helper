# ai-helper

A chat window that is always open, with Claude Code behind it: the model
decides, Python and the Linux tools of this computer do the work. It can do the
same as Claude Code in the terminal, and asks before risky actions.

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
venv/bin/python -m helper.window ~/some/project    # a normal Claude Code in this folder
venv/bin/python -m helper.window --locked          # the locked helper
venv/bin/python -m helper.chat                     # the locked helper, in the terminal
```

Without a folder it opens the current one. Claude Code uses the settings, the
`CLAUDE.md` and the memory of the folder. The window does not ask if you trust
the folder: start `claude` there once in the terminal first. In a new folder,
where that was not done, the `CLAUDE.md` was not loaded.

When Claude wants to do something that needs your permission, the window shows
what exactly, with "Allow" and "Refuse". What your Claude Code settings allow
already runs without a question, as in the terminal. Unlike there, it also asks
before each message to another Claude session. Their replies appear in the chat.

The window belongs to a small web server in the terminal. Closing the window
does not end the chat: Enter in the terminal opens it again, Ctrl+C ends all.
The server listens only on 127.0.0.1 and refuses every request to the chat
without the secret key, which is new at each start. The command that opens the
browser holds only a ticket that works once, because other programs can read it.

Markdown is drawn by [markdown-it](https://github.com/markdown-it/markdown-it)
15.2.1 (MIT), a copy in `helper/static/`. HTML in an answer stays plain text and
images are not loaded, so an answer cannot run code or send data out.

### Notes

"Save as note" asks Claude to write the result of the chat as a plain text file;
you see the whole text and allow it. "Notes" shows them by day, with search, copy
and delete (a deleted note is only moved to the subfolder `deleted`). Claude can
read the notes of the open project without asking, and is told to look there
before it researches something again.

Each project has its own folder, `~/ai-notes/<name of the project folder>`; two
projects with the same folder name share it. If a project has notes of its own,
they are not mixed with these. The locked helper has no notes.

### The conversation

One Claude Code stays open and remembers the conversation. "Chats" shows the saved
chats of the project, to read them, go on with them or delete them. The name of a
chat is its first question; click it at the top of the window to change it.

A chat is saved in two parts: what the window showed in
`~/.local/share/ai-helper/chats`, and the memory of Claude Code in `~/.claude`, as
for a chat in the terminal. Claude Code deletes its part when the chat was not used
for 30 days (its setting `cleanupPeriodDays`); then the chat can be read, but not
continued. "Delete" erases both parts. The locked helper saves nothing.

The locked helper lives in `~/ai-helper-workspace`, made at the first start. It
can only read and search there, and see the names of the other open Claude sessions, but not write to them.

## The locks

Only for `--locked` and the chat in the terminal: `helper/strict.py` starts Claude Code with two locks:

| Lock | Stops |
| --- | --- |
| Permission rules | Claude's file tools outside the workspace, and every command that is not on the list, except simple reading ones such as `date` |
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
