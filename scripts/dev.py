#!/usr/bin/env python3
"""Developer alias for scripts/start.py — identical behaviour and flags.

Kept as a thin wrapper so `python scripts/dev.py` and
`python scripts/start.py` can never drift apart.
"""

import runpy
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.argv[0] = str(Path(__file__).with_name("start.py"))
    runpy.run_path(sys.argv[0], run_name="__main__")
