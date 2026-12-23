"""pcbverify init board.kicad_pcb   |   pcbverify check board.kicad_pcb"""
import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import __version__
from .checks import FAIL, INCONCLUSIVE, PASS, SetupError, load_setup, verify_physics
from .kicad import BoardError, read_board
from .kicad_cli import find_cli, verify_rules
from .report import overall, text, write_html
from .trial import try_fix


def template(board):
    """A setup file to fill in. It lists what is on the board and never guesses a current."""
    count = {}
    for p in board.pads:
        count.setdefault(p.net, []).append(f"{p.name} ({board.parts.get(p.ref, '')})")
    nets = sorted(count, key=lambda n: -len(count[n]))[:8]
    o = [f"# Limits for {board.path.name}. Fill in values from your design and the datasheets.",
         "# Anything left out is reported as NOT CHECKED, never as a pass.", "", "[board]",
         "# ambient_c = 40            # air temperature around the board",
         "# max_board_c = 85          # hottest allowed point on the board",
         "# max_copper_rise_c = 20    # allowed heating of a track or via by its own current", ""]
    if not board.thickness:
        o += ["# This board has no stackup, so give the finished copper thickness:", "# copper_um = 35", ""]
    o += ["# One block per supply rail. Pads are written REF.PAD.", "# [[rail]]", '# net = "+3V3"',
          '# source = "U1.2"           # where current enters: regulator output or connector',
          '# ground = "U1.1"           # its ground pad; include it to count the return path', "#",
          "# [[rail.load]]", '# at = "U2.1"', '# ground = "U2.8"', "# amps = 0.5", "# max_drop_mv = 50", "",
          "# One block per part that gets hot.", "# [[part]]", '# ref = "U1"', "# watts = 0.8",
          "# theta_jb = 15             # junction to board, from the datasheet", "# max_tj_c = 125", "",
          "# Largest nets on this board:"]
    for n in nets:
        o.append(f"#   {n}: " + ", ".join(count[n][:12]) + (" ..." if len(count[n]) > 12 else ""))
    return "\n".join(o) + "\n"


def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="pcbverify", description="Checks a KiCad board against limits you set. Never changes the design.")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, about in (("init", "write a setup file to fill in"), ("check", "check a board")):
        p = sub.add_parser(name, help=about)
        p.add_argument("board", type=Path)
        p.add_argument("--setup", type=Path, help="default: <board>.pcbverify.toml beside the board")
        if name == "check":
            p.add_argument("--report", type=Path, help="also write an HTML report here")
            p.add_argument("--no-rules", action="store_true", help="skip KiCad's ERC and DRC")
            p.add_argument("--no-trials", action="store_true", help="do not test suggested fixes")
    a = ap.parse_args(argv)
    setup_path = a.setup or a.board.with_suffix(".pcbverify.toml")
    try:
        board = read_board(a.board)
        if a.cmd == "init":
            if setup_path.exists():
                raise SetupError(f"{setup_path} already exists")
            setup_path.write_text(template(board), encoding="utf-8")
            print(f"Wrote {setup_path}. Fill it in, then run: pcbverify check \"{a.board}\"")
            return 0
        if a.setup and not setup_path.exists():
            raise SetupError(f"{setup_path} does not exist")
        have = setup_path.exists()
        setup = load_setup(setup_path, board) if have else {"board": {}, "rail": [], "part": []}
        cli = None if a.no_rules else find_cli()
        with ThreadPoolExecutor(1) as ex:
            rules = None if a.no_rules else ex.submit(verify_rules, board, cli)
            checks, maps = verify_physics(board, setup)
            if rules:
                checks = rules.result() + checks
        if not a.no_trials:
            todo = [c for c in checks if c.target and c.verdict != PASS][:3]
            for c in todo:
                try_fix(c, board, setup_path, cli)
    except (BoardError, SetupError, OSError, UnicodeDecodeError) as e:
        print(f"pcbverify: {e}", file=sys.stderr)
        return 3
    print(text(board, checks))
    if a.report:
        write_html(a.report, board, checks, maps, setup_path if have else None)
        print(f"Report: {a.report}")
    return {PASS: 0, FAIL: 1, INCONCLUSIVE: 2}[overall(checks)]
