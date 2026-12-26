# ai-helper

[![Tests](https://github.com/kaluzap/ai-helper/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/kaluzap/ai-helper/actions/workflows/tests.yml)

A chat window for [Claude Code](https://code.claude.com/docs) on Linux. It can do
the same work as Claude Code in the terminal, and shows you every action that
needs your permission before it happens.

![The chat window: a permission card for a download, and the image in the answer](docs/example01.png)

- **Chat** with Markdown, tables and code, and a button to stop an answer
- **Images**: paste a screenshot into the question with Ctrl+V
- **Permission cards**: you see exactly what Claude wants to do, then "Allow" or
  "Refuse"
- **Saved chats** with names, to read them again or go on with them
- **Notes**: results of the chats as plain text files, which Claude also uses as a
  memory
- **Other Claude sessions** on the same computer: Claude can ask them something,
  after your click
- **A locked helper** as an option, closed into a folder of its own

The model runs at Anthropic; the tools and the files are on your computer. What
Claude reads is sent to the model.

**Status:** an early version of a personal project, used so far on one Linux computer.
It can run commands and change files, so read the permission cards before you click
"Allow". It is not made or supported by Anthropic.

## Installation

You need Linux, Python 3.10 or newer, Claude Code (signed in), and Google Chrome
or Chromium.

```bash
git clone https://github.com/kaluzap/ai-helper.git
cd ai-helper
python3 -m venv venv
venv/bin/pip install -e .
```

## Use

```bash
venv/bin/python -m helper.window ~/some/project
```

Claude works in this folder, with its settings, its `CLAUDE.md` and its memory.
Without a folder it is the current one. Only one helper can run at a time.

- **Another project:** click the project name at the top of the window. The list has the
  folders you opened here and those where you used Claude Code; for any other one,
  type its path. The chat is saved and a new one begins there, with the memory, the
  notes and the chats of that folder.
- **Trust:** the window asks once before it opens a folder that you have not trusted
  here or in Claude Code. The settings of a folder can hold hooks, commands that
  Claude Code runs without asking. A folder that you give at the start in the terminal
  counts as trusted.

- **Closing the window** does not end the helper, and Claude goes on with its work.
  Start the helper again to get the window back, or press Enter in its terminal.
- **"Quit"** in the window ends the helper, like Ctrl+C in the terminal.
- **Rules that allow actions** in the settings of a folder count only after you have
  also trusted it in Claude Code itself: start `claude` there once in the terminal.
  Until then you are asked more often.
- **Python:** the commands of Claude do not use the `venv` of this program. Write in the
  `CLAUDE.md` of a project which one to use, e.g. `venv/bin/python`.

### Model and context

After each answer, the line under the buttons shows the model and how much of its
context is used. The context is all that Claude can see at once: the chat, the files it
has read and its instructions, so it never begins at 0%. From 80% the bar is orange.
When it is almost full, Claude Code makes a summary of the chat and can lose details; a
new chat begins with a nearly empty one. Hold the mouse over the line for the exact numbers.

### Images

Ctrl+V in the question box adds an image from the clipboard: PNG, JPEG, GIF or
WebP, up to 5 in one question, each up to 3.75 MB and 7 MB together. The chat
shows them small, a click makes one larger. They are saved with the chat until you
delete it; Claude Code also keeps them in its own part. Chats from before this was
built show only "[1 image]".

Claude can also show images in its answers: PNG, JPEG, GIF or WebP files that it saves
in the subfolder `images` of the notes. Saving one asks for your permission as usual.
An image from the web is never loaded by the window, only shown as a link. The files
stay until you delete them.

### Permissions

Claude asks before risky actions. What your Claude Code settings allow already
runs without a question, as in the terminal. Unlike there, the helper also asks
before each message to another Claude session. There is no auto mode.

The colour of a card says how carefully to look:

| Colour | When |
| --- | --- |
| Blue | A file in the project, or a note |
| Orange | Commands, files outside the project, the internet, messages to other sessions, and everything unknown |
| Red | Known dangerous parts, such as `rm`, `sudo` or `git push`, and sensitive files such as `~/.ssh` |

Fixed rules in `helper/risk.py` decide this, not Claude. They miss what they do not
know, for example a script that deletes files: orange does not mean harmless. On a
red card, "Refuse" is the first button.

If a command contains web addresses, the card also names the websites, for example
"Internet: wikimedia.org". The window reads them from the command, not from what Claude
says about it. "Address not clear" means: read the command. It is also shown for downloads with
options that the window does not know. This line is only a help
too: a script can use other websites, and a website can lead to another one.

### Chats

"Chats" lists the saved chats of the project. The name of a chat is its first
question; click the name at the top of the window to change it.

Claude Code deletes its own part of a chat when it was not used for 30 days (its
setting `cleanupPeriodDays`). Such a chat can be read, but not continued. "Delete"
erases a chat completely, also its pasted images.

### Notes

"Save as note" asks Claude to write down the result of the chat. You see the whole
text before it is saved. "Notes" shows the notes of the project by day, with
search, copy and delete; a deleted note is only moved to the subfolder `deleted`.
Claude can read these notes without asking.

### Where the data is

| What | Where |
| --- | --- |
| Notes | `~/ai-notes/<name of the project folder>/` |
| Images in the answers | `~/ai-notes/<name of the project folder>/images/` |
| Chats, as the window showed them, with the pasted images | `~/.local/share/ai-helper/chats/` |
| The folders you opened | `~/.local/share/ai-helper/folders.json` |
| Chats, the memory of Claude Code | `~/.claude/projects/` |

Projects with the same folder name share their notes and images.

## The locked helper

```bash
venv/bin/python -m helper.window --locked    # in the window
venv/bin/python -m helper.chat               # in the terminal
```

It lives in `~/ai-helper-workspace`. It can read and search there, and see the
names of the other open Claude sessions, but not write to them. It has no notes
and saves no chats. Two locks hold it:

| Lock | Stops |
| --- | --- |
| Permission rules | File tools outside the workspace, and every command except simple reading ones such as `date` |
| Sandbox | Shell commands and scripts: no reading of personal folders, no writing outside the workspace, no network |

It needs `bubblewrap` and `socat` (`sudo apt install bubblewrap socat`) and does
not start without them. Ubuntu 24.04 also needs an AppArmor profile, see
[sandbox troubleshooting](https://code.claude.com/docs/en/sandbox-troubleshooting).

The locks protect against mistakes and unwanted access. The Claude Code
documentation says that its sandbox is not a full security boundary.

## How it works

```
Chrome window  <->  local web server (Flask)  <->  Claude Code
                    helper/window.py               one process, stays open
```

| File | Content |
| --- | --- |
| `helper/window.py` | The web server and the conversation |
| `helper/running.py` | Lets a second start open the window of the first |
| `helper/chat.py` | Talks to the Claude Code process |
| `helper/normal.py`, `helper/strict.py` | How the normal and the locked Claude Code are started |
| `helper/context.py` | The model and how full its context is |
| `helper/risk.py` | The colour of a permission card |
| `helper/notes.py`, `helper/chats.py` | The files of the notes and the saved chats |
| `helper/folders.py` | The folders to change to, and trust |
| `helper/images.py` | The images in the answers |
| `helper/static/` | The page |

Other programs and websites could also send requests to a local server. So it
listens only on 127.0.0.1, checks the address and the origin of each request, and
needs a secret key, new at each start. The browser gets the key for a ticket that
works once. The page shows HTML in an answer as plain text and loads no images from the
web, so an answer cannot run code in the window or send data out with an image.

## Development

```bash
venv/bin/pip install -e ".[dev]"
venv/bin/pre-commit install            # black, on every commit
venv/bin/pytest                        # unit tests, without Claude
venv/bin/python -m helper.lock_test    # the locks, with a real Claude (uses your plan)
```

GitHub Actions runs the unit tests and the format check on every push to `main` and
every pull request, but not the lock test, which needs a signed-in Claude.

The lock test tells the locked helper to do forbidden things with dummy files and
checks that each one fails. Run it after every change of `helper/strict.py` or
`helper/chat.py`, and after every update of Claude Code.

## License

[MIT](LICENSE). The copy of [markdown-it](https://github.com/markdown-it/markdown-it)
15.2.1 in `helper/static/` is also under MIT, with
[its own license file](helper/static/markdown-it.LICENSE.txt). The penguin Tux in the
screenshot was made by Larry Ewing with The GIMP.
