"""cli.py — 指令版 mangaget-cli 的進入點。做事的在 core/cli.py"""

from __future__ import annotations

import sys
from pathlib import Path


def base_dir() -> Path:
    return Path(sys.executable if getattr(sys, "frozen", False) else __file__).resolve().parent


if __name__ == "__main__":
    from core.cli import main
    from core.spawn import tidy_linux
    tidy_linux()
    sys.exit(main(base_dir()))
