# CLAUDE.md

A chat window with Claude Code behind it: a normal one that asks the user
before risky actions, or a locked one (`--locked`). Read
[README.md](README.md) first.

## Commands

```bash
venv/bin/pytest                        # unit tests, without Claude
venv/bin/python -m helper.lock_test    # the locks, with a real Claude (uses the plan)
```

Formatting is black, line length 100, checked by pre-commit on `git commit`.

## Safety first

- The normal helper asks the user before risky actions, and only a click of
  the user answers. The window shows everything that Claude wants to do.
  Anything that would allow more without asking is a decision of the user, not
  a fix for something that fails.
- The locked helper (`--locked`) has no access outside its own folder.
- A change of `helper/strict.py` is done only when the lock test passes.
- The lock test uses dummy files only, never real data.
- The local web server: only on 127.0.0.1, checks the origin
  of every request, and needs a secret key made at each start.

## Working agreement

- **Talk first** about a new feature or its design; build only when the user
  says so.
- Never push and never open PRs: the user does that.
- **Commits**: one subject line, `Area: what changed`, in plain English.
- Say plainly what was and wasn't tested.
