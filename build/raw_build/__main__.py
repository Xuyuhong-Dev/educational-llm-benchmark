# -*- coding: utf-8 -*-
"""让 `python -m raw_build` 与 `python run.py` 等价。"""
from __future__ import annotations

import sys

from raw_build.pipeline import main

if __name__ == "__main__":
    sys.exit(main())
