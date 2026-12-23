# CLAUDE.md

A chat window with a locked-in Claude Code behind it. Read
[README.md](README.md) first.

## Commands

```bash
venv/bin/pytest                        # unit tests, without Claude
venv/bin/python -m helper.lock_test    # the locks, with a real Claude (uses the plan)
```

Formatting is black, line length 100, checked by pre-commit on `git commit`.

## Safety first

- The helper must never have access to the whole computer. Every new
  permission is a decision of the user, not a fix for something that fails.
- A change of `helper/strict.py` is done only when the lock test passes.
- The lock test uses dummy files only, never real data.
- The local web server, when it exists: only on 127.0.0.1, checks the origin
  of every request, and needs a secret key made at each start.

## Working agreement

- **Talk first** about a new feature or its design; build only when the user
  says so.
- Never push and never open PRs: the user does that.
- **Commits**: one subject line, `Area: what changed`, in plain English.
- Say plainly what was and wasn't tested.
