"""pcbverify: checks a finished PCB against limits you set. Never modifies the design."""
__version__ = "0.1.0"

import sys
from pathlib import Path

# SciPy lies beside the installed app, so that KiCad's own Python stays as it is. Last on the path: anything that Python has itself comes first.
for _lib in (Path(__file__).resolve().parent.parent / "lib", Path.home() / ".claude" / "pcb-tools" / "lib"):
    if (_lib / "scipy").is_dir():
        if str(_lib) not in sys.path:
            sys.path.append(str(_lib))
        break
