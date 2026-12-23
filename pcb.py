"""Starts any of the board checks from any folder: python pcb.py <app|analyse|check|import|ir|spice|si|rf|bom|gate> ..."""
import importlib
import os
import sys
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "2")       # several solvers run side by side; more threads each only costs memory

sys.path.insert(0, str(Path(__file__).resolve().parent))
NAMES = ("app", "analyse", "check", "import", "ir", "spice", "si", "rf", "bom", "gate")


def start():
    if len(sys.argv) < 2 or sys.argv[1] not in NAMES:
        print(f"usage: pcb.py <{'|'.join(NAMES)}> ...   (add --help after the name)")
        return 3
    name = sys.argv.pop(1)
    try:
        if name == "app":
            from pcbverify.app import main
            return main(sys.argv[1:])
        if name == "check":
            from pcbverify.cli import main
            return main(sys.argv[1:])
        from pcbverify.gates.common import main
        if name == "analyse":
            return main(importlib.import_module("pcbverify.analyse").cli)
        return main(importlib.import_module(f"pcbverify.gates.{'convert' if name == 'import' else name}").cli)
    except ModuleNotFoundError as e:
        if e.name != "numpy":
            raise
        print("REFUSED: this Python has no numpy. Use another Python 3.11+, such as the python.exe in KiCad's bin folder.", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(start())
