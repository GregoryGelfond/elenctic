"""What the pager tests share: the examples they run and a pager that records what it is shown."""

import shlex
from pathlib import Path

EXAMPLES = Path(__file__).resolve().parent.parent / "docs" / "examples"
CHAIN = str(EXAMPLES / "chain.lp")
MISSING = str(EXAMPLES / "missing.lp")

SCRIPT = """\
import os, sys
out = sys.argv[1]
with open(out, "w", encoding="utf-8") as shown:
    shown.write(sys.stdin.read())
with open(out + ".less", "w", encoding="utf-8") as less:
    less.write(os.environ.get("LESS", "<unset>"))
"""


def command(*argv: object) -> str:
    return shlex.join(map(str, argv))
