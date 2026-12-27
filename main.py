#!/usr/bin/env python3
"""Sandbox entrypoint for predicted-stocks-week-01 (program/v1).

The make.fun grading sandbox runs offline with env_secrets: false, so this
entrypoint only copies the bind-by-receipt file PREDICTED.json from the
repository root to /output/PREDICTED.json. The live paper-trading bot is
bot.py, run on the entrant's own machine against api.predicted.gg.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def main() -> int:
    bot_dir = Path(os.environ.get("MAKEFUN_BOT_DIR", "/bot"))
    output_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    output_dir.mkdir(parents=True, exist_ok=True)
    src = bot_dir / "PREDICTED.json"
    if not src.exists():
        src = Path(__file__).resolve().parent / "PREDICTED.json"
    try:
        shutil.copyfile(src, output_dir / "PREDICTED.json")
    except OSError as exc:
        print(f"PREDICTED.json could not be copied: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
