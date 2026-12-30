#!/usr/bin/env python3
"""judge.py - find the smallest input that proves a solution wrong, then catch a
solution that is correct and too slow.

    python judge.py check  problems/pair_sum --solution solutions/pair_sum_dups.py
    python judge.py check  specs/pair_sum --stub stubs/pair_sum --solution solutions/pair_sum_dups.py
    python judge.py assets specs/pair_sum --out problems/pair_sum_gen --stub stubs/pair_sum
    python judge.py timing problems/pair_sum --solution solutions/pair_sum_quadratic.py
    python judge.py plan   problems/pair_sum
    python judge.py problems
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from judgekit import dotenv
from judgekit.cli import main

# A .env next to this file is read first, so a key can live in a file rather
# than in the shell. A real environment variable still wins over the file.
dotenv.load_env()

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
