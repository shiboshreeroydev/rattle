#!/usr/bin/env python3
# Copyright 2026 Shiboshree Roy
# SPDX-License-Identifier: Apache-2.0
"""Allow `python3 -m turbo <command>` from the fork root."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rattle_turbo import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
