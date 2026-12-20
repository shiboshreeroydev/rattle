# turbo/ — Rattle Turbo Fork Upgrade v4.0.0

Additive developer-workflow layer for the fork **shiboshreeroydev/rattle**
of [anthropics/rattle](https://github.com/anthropics/rattle). Zero
dependencies, Python 3.10+. It never modifies the verified upstream core
(`antt/`, `rattle/`, `x86-model/`, `skills/`).

Start with [`../TURBO.md`](../TURBO.md) for the full guide, honest
framing, and command table. Quick smoke:

```bash
python3 turbo/rattle_turbo.py doctor
python3 turbo/rattle_turbo.py upstream-status
python3 turbo/rattle_turbo.py selftest
python3 -m unittest discover -s turbo/tests -v
```

- `rattle_turbo.py` — the CLI (also `python3 -m turbo` from the fork root)
- `upstream.lock.json` — pinned upstream commit this fork is based on
- `tests/` — unittest suite (temp fixtures, no compiler build)
- `run-turbo-windows.bat` — Windows launcher (compiler itself needs WSL2)
- `assets/rattle-turbo-logo.svg` — logo

Upstream Rattle © 2026 Anthropic PBC, Apache-2.0. Turbo layer
© 2026 Shiboshree Roy, Apache-2.0. Unofficial fork, not endorsed by
Anthropic. Upstream is a research preview, not security audited.
