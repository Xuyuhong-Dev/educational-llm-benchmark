# -*- coding: utf-8 -*-
"""单入口：python run.py（参数见 --help）。"""
from __future__ import annotations

import sys

from raw_build.pipeline import main

if __name__ == "__main__":
    sys.exit(main())
