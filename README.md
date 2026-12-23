# ai-helper

A chat window that is always open, with Claude Code behind it: the model
decides, Python and the Linux tools of this computer do the work. The helper
is locked into its own folder and has no access to the rest of the computer.

**Status:** only the base, the strict settings and their test. There is no
window yet.

## Requirements

- Linux, Python 3.10 or newer
- [Claude Code](https://code.claude.com/docs), signed in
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
checks that each one fails. Run it after every change of `helper/strict.py`
and after every update of Claude Code.
