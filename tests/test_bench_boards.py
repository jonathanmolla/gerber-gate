"""The list of base boards: what it refuses, how boards are fetched and which ones stay hidden. No network."""
import hashlib
import io
import json
import os
import tempfile
import unittest
from http.client import HTTPResponse, IncompleteRead
from pathlib import Path
from unittest import mock

from bench import boards

BOARD = b"(kicad_pcb (made up))"
EXAMPLE = '''# frozen = "<64 hex digits>"      # added once, before the first score; see 2.5
[[board]]
id = "demo-buck"
family = "demo-buck"
licence = "CERN-OHL-P-2.0"
commit = "0123456789abcdef0123456789abcdef01234567"
pcb = "demo/buck.kicad_pcb"
hidden = false
copper_mm = 0.035
copper_basis = "https://example.com/demo-manual.pdf p. 2"
[[board.files]]
path = "demo/buck.kicad_pcb"
url = "https://raw.githubusercontent.com/example/demo/0123456789abcdef0123456789abcdef01234567/hw/buck.kicad_pcb"
sha256 = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
[[board.rails]]
net = "+5V"
source = ["U1.3"]
load = ["J2.1"]
amps = 3.0
outer = true
volts = 5.0
volts_min = 4.75
volts_min_basis = "https://example.com/load.pdf p. 3"
basis = "https://example.com/demo-manual.pdf p. 4"
[[board.regulators]]
ref = "U2"
watts = 0.85
theta_ja = 90.0
tj_max = 125.0
basis = "https://example.com/ldo.pdf p. 5, table 6.4"
'''.replace("a" * 64, hashlib.sha256(BOARD).hexdigest())
RAILS, REGS = EXAMPLE.index("[[board.rails]]"), EXAMPLE.index("[[board.regulators]]")


def changed(old, new, text=EXAMPLE):
    assert old in text, old
    return text.replace(old, new, 1)


def line(key, text=EXAMPLE):
    """The first line that sets `key`."""
    return next(l for l in text.splitlines(True) if l.startswith(f"{key} = "))


def family(name, hidden=False):
    text = changed('id = "demo-buck"\nfamily = "demo-buck"', f'id = "{name}"\nfamily = "{name}"')
    return changed("hidden = false", f"hidden = {str(hidden).lower()}", text)


class Temp(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)

    def load(self, text, **kw):
        p = self.dir / "boards.toml"
        p.write_text(text, encoding="utf-8")
        return boards.load(p, **kw)


class Load(Temp):
    def refused(self, text, message):
        with self.subTest(message=message):
            with self.assertRaises(ValueError) as e:
                self.load(text)
            self.assertEqual(str(e.exception), message)

    def test_the_example(self):
        [b] = self.load(changed("amps = 3.0", "amps = 3", changed("volts = 5.0", "volts = 5")))
        self.assertEqual((b.id, b.family, b.pcb, b.hidden, b.copper_mm), ("demo-buck", "demo-buck", "demo/buck.kicad_pcb", False, 0.035))
        self.assertEqual((repr(b.rails[0]["amps"]), repr(b.rails[0]["volts"])), ("3.0", "5.0"))
        self.assertEqual((b.rails[0]["source"], b.regulators[0]["tj_max"], len(b.files)), (["U1.3"], 125.0, 1))

    def test_optional_parts(self):
        [b] = self.load(EXAMPLE[:RAILS].replace(line("copper_mm"), "").replace(line("copper_basis"), "") + EXAMPLE[REGS:])
        self.assertEqual((b.rails, b.copper_mm, b.copper_basis, len(b.regulators)), ([], None, None, 1))
        self.assertEqual(self.load(EXAMPLE[:REGS])[0].regulators, [])
        self.assertEqual(self.load("# nothing yet\n"), [])

    def test_missing_keys(self):
        for key in ("family", "licence", "commit", "pcb", "hidden"):
            self.refused(changed(line(key), ""), f"board 'demo-buck': {key} is missing")
        self.refused(changed(line("id"), ""), "board 1: id is missing")
        self.refused(changed(line("copper_mm"), ""), "board 'demo-buck': copper_mm is missing")
        self.refused(changed(line("copper_basis"), ""), "board 'demo-buck': copper_basis is missing")
        start = EXAMPLE.index("[[board.files]]")
        self.refused(EXAMPLE[:start] + EXAMPLE[RAILS:], "board 'demo-buck': files is missing")
        for table, at, keys in (("files", start, ("path", "url", "sha256")),
                                ("rails", RAILS, ("net", "source", "load", "amps", "outer", "volts", "basis")),
                                ("regulators", REGS, ("ref", "watts", "theta_ja", "tj_max", "basis"))):
            for key in keys:
                tail = EXAMPLE[at:]
                self.refused(EXAMPLE[:at] + tail.replace(line(key, tail), "", 1), f"board 'demo-buck': {table}[1].{key} is missing")

    def test_the_minimum_voltage_is_optional(self):
        [b] = self.load(changed(line("volts_min"), "", changed(line("volts_min_basis"), "")))
        self.assertNotIn("volts_min", b.rails[0])
        self.assertNotIn("volts_min_basis", b.rails[0])
        [b] = self.load(EXAMPLE)
        self.assertEqual((b.rails[0]["volts_min"], b.rails[0]["volts_min_basis"]), (4.75, "https://example.com/load.pdf p. 3"))

    def test_the_minimum_voltage_and_its_basis_go_together(self):
        for given, missing in (("volts_min", "volts_min_basis"), ("volts_min_basis", "volts_min")):
            self.refused(changed(line(missing), ""), f"board 'demo-buck': rails[1].{missing} is missing (net '+5V')")

    def test_a_minimum_equal_to_the_supply_is_accepted(self):
        [b] = self.load(changed("volts_min = 4.75", "volts_min = 5.0"))
        self.assertEqual(b.rails[0]["volts_min"], 5.0)

    def test_unknown_keys(self):
        self.refused(changed("licence =", "licens ="), "board 'demo-buck': unknown key 'licens'")
        self.refused(changed("net =", "nett = 1\nnet ="), "board 'demo-buck': unknown key 'rails[1].nett'")
        self.refused("colour = 1\n" + EXAMPLE, "boards.toml: unknown key 'colour'")

    def test_wrong_values(self):
        for key, value, field in (
                ("family", '"Demo"', "family"), ("family", '"-x"', "family"), ("family", f'"{"a" * 41}"', "family"),
                ("licence", '"  "', "licence"), ("licence", "3", "licence"), ("commit", f'"{"A" * 40}"', "commit"),
                ("pcb", '"demo/buck.txt"', "pcb"), ("hidden", "0", "hidden"),
                ("copper_mm", "0.2", "copper_mm"), ("copper_mm", "0.014", "copper_mm"), ("copper_basis", '"p. 2"', "copper_basis"),
                ("url", '"http://x/0123456789abcdef0123456789abcdef01234567"', "files[1].url"),
                ("url", '"https://example.com/main/buck.kicad_pcb"', "files[1].url"), ("sha256", '"abc"', "files[1].sha256"),
                ("path", "5", "files[1].path"), ("net", '""', "rails[1].net"), ("source", "[]", "rails[1].source"),
                ("source", '"U1.3"', "rails[1].source"), ("load", '["J2"]', "rails[1].load"),
                ("amps", "0", "rails[1].amps"), ("amps", "35.1", "rails[1].amps"), ("amps", "nan", "rails[1].amps"),
                ("amps", "inf", "rails[1].amps"), ("amps", "true", "rails[1].amps"), ("amps", '"3"', "rails[1].amps"),
                ("amps", "1" + "0" * 400, "rails[1].amps"), ("outer", "1", "rails[1].outer"), ("volts", "0", "rails[1].volts"),
                ("volts_min", "0", "rails[1].volts_min"), ("volts_min", "5.1", "rails[1].volts_min"),
                ("basis", '"https://example.com/demo-manual.pdf"', "rails[1].basis"),
                ("volts_min_basis", '"p. 3"', "rails[1].volts_min_basis"),
                ("ref", "[]", "regulators[1].ref"), ("watts", "0", "regulators[1].watts"),
                ("theta_ja", "-1", "regulators[1].theta_ja"), ("tj_max", "25", "regulators[1].tj_max")):
            at = REGS if field.startswith("regulators") else 0
            text = EXAMPLE[:at] + EXAMPLE[at:].replace(line(key, EXAMPLE[at:]), f"{key} = {value}\n", 1)
            with self.subTest(field=field, value=value[:20]):
                self.assertRaisesRegex(ValueError, rf"^board 'demo-buck': {field.replace('[1]', chr(92) + '[1' + chr(92) + ']')} must be .+, got ",
                                       self.load, text)
        self.refused(changed('id = "demo-buck"', 'id = "A B"'), "board 1: id must be 1 to 40 of a-z, 0-9 and -, not starting with -, got 'A B'")

    def test_wrong_shapes(self):
        self.refused("board = 1\n", "boards.toml: board must be a list of tables, got 1")
        self.refused("board = [1]\n", "boards.toml: board must be a list of tables, got [1]")
        self.refused(EXAMPLE[:RAILS].replace("[[board.files]]", "[board.files]"),
                     "board 'demo-buck': files must be a list of tables, got " + repr(
                         {k: line(k).split('"')[1] for k in ("path", "url", "sha256")}))
        start = EXAMPLE.index("[[board.files]]")
        self.refused(EXAMPLE[:start] + "files = []\n" + EXAMPLE[RAILS:], "board 'demo-buck': files must be at least one file, got []")

    def test_unsafe_paths(self):
        for path in ("../x", "/x", "C:/x", "a\\b", "a//b", "a/../b", ".hidden", "a/.git", "", "a.", "a ", "a./b", "CON", "con.txt",
                     "a/Lpt9.kicad_pcb", "COM1", "nul", "é", "a\n", "a*b", "x" * 121):
            self.refused(changed('path = "demo/buck.kicad_pcb"', f"path = {json.dumps(path)}"),
                         f"board 'demo-buck': files[1].path leaves the board's folder or is not a safe name: {path!r}")
        for path in ("a/b c(1)+_-.kicad_pcb", "CONSOLE.kicad_pcb", "COM10.kicad_pcb", "x" * 110 + ".kicad_pcb"):
            with self.subTest(path=path):
                self.load(EXAMPLE.replace('"demo/buck.kicad_pcb"', f'"{path}"'))

    def test_the_board_as_a_whole(self):
        self.refused(EXAMPLE + EXAMPLE, "board 'demo-buck': this id is used twice")
        second = EXAMPLE[EXAMPLE.index("[[board.files]]"):RAILS].replace("demo/buck", "DEMO/Buck", 1)
        self.refused(EXAMPLE + second, "board 'demo-buck': files[2].path is used twice: 'DEMO/Buck.kicad_pcb'")
        self.refused(changed('pcb = "demo/buck.kicad_pcb"', 'pcb = "x.kicad_pcb"'),
                     "board 'demo-buck': pcb is not one of the files: 'x.kicad_pcb'")
        self.refused(EXAMPLE[:RAILS], "board 'demo-buck': needs at least one rail or regulator")

    def test_hidden(self):
        ten = [f"family-{i:02}" for i in range(1, 11)]
        three = {"family-08", "family-03", "family-05"}
        self.assertEqual(boards.hidden(ten), three)
        self.assertEqual(boards.hidden(ten[::-1] + ten[:4]), three)
        self.assertEqual(boards.hidden(["a", "b", "a", "b"]), set())
        self.assertEqual(len(self.load("".join(family(n, n in three) for n in ten))), 10)
        self.refused("".join(family(n, n in three - {"family-03"}) for n in ten),
                     "board 'family-03': hidden must be true, by the rule in hidden()")
        self.refused(changed("hidden = false", "hidden = true"), "board 'demo-buck': hidden must be false, by the rule in hidden()")

    def test_hidden_goes_by_family_not_by_id(self):
        families = [f"family-{i:02}" for i in range(1, 11)]
        ids = [f"board-{i:02}" for i in range(10, 0, -1)]      # in the opposite order to the families
        secret = {"family-08", "family-03", "family-05"}
        under_secret = {i for i, f in zip(ids, families) if f in secret}
        self.assertNotEqual(under_secret, boards.hidden(ids))  # or this test could not tell the two apart
        text = "".join(changed('id = "demo-buck"\nfamily = "demo-buck"', f'id = "{i}"\nfamily = "{f}"',
                               changed("hidden = false", f"hidden = {str(f in secret).lower()}")) for i, f in zip(ids, families))
        self.assertEqual({b.id for b in self.load(text) if b.hidden}, under_secret)

    def test_frozen(self):
        seal = boards.fingerprint(self.load(EXAMPLE))
        self.assertRegex(seal, "^[0-9a-f]{64}$")
        sealed = f'frozen = "{seal}"\n' + EXAMPLE
        self.assertEqual(len(self.load(sealed, frozen=True)), 1)
        other = changed("amps = 3.0", "amps = 2.0", sealed)
        found = boards.fingerprint(self.load(changed("amps = 3.0", "amps = 2.0")))
        self.refused(other, f"boards.toml changed after it was frozen: it says {seal}, the boards give {found}")
        with self.assertRaises(ValueError) as e:
            self.load(EXAMPLE, frozen=True)
        self.assertEqual(str(e.exception), f'boards.toml is not frozen; add frozen = "{seal}" before scoring')
        two = self.load(family("b") + family("a"))
        self.assertEqual(boards.fingerprint(two), boards.fingerprint(two[::-1]))

    def test_healthy_boards(self):
        p = self.dir / "healthy.toml"
        plain = EXAMPLE[:RAILS].replace("hidden = false\n", "")
        p.write_text(plain, encoding="utf-8")
        self.assertEqual([(b.id, b.hidden, b.rails) for b in boards.healthy(p)], [("demo-buck", False, [])])
        for text in (plain + plain, EXAMPLE[:RAILS]):          # the same board twice; one marked as hidden or not
            p.write_text(text, encoding="utf-8")
            with self.assertRaises(ValueError):
                boards.healthy(p)

    def test_the_real_lists(self):
        planted = {b.family for b in boards.load(Path(boards.__file__).with_name("boards.toml"))}
        self.assertFalse(planted & {b.family for b in boards.healthy(Path(boards.__file__).with_name("healthy.toml"))})

    def test_the_real_list(self):
        boards.load(Path(boards.__file__).with_name("boards.toml"))


class Cut(io.BytesIO):
    def read(self, *a):
        raise IncompleteRead(b"(ki")


def reply(headers, body):
    """What urlopen gives back when the server sends `body` and then closes the connection."""
    sock = mock.Mock()
    sock.makefile.return_value = io.BytesIO(b"HTTP/1.1 200 OK\r\n" + headers + b"\r\n\r\n" + body)
    r = HTTPResponse(sock)
    r.begin()
    return r


class Fetch(Temp):
    def setUp(self):
        super().setUp()
        [self.base] = self.load(EXAMPLE)
        self.cache = self.dir / "cache"
        f = self.base.files[0]
        key = hashlib.sha256(f"{f['path']} {f['sha256']}\n".encode()).hexdigest()[:16]
        self.folder = self.cache / f"demo-buck-{key}"
        self.dest = self.folder / "demo" / "buck.kicad_pcb"
        self.calls = []
        self.answer = lambda: io.BytesIO(BOARD)
        for name, value in (("CACHE", self.cache), ("urlopen", self.open)):
            p = mock.patch.object(boards, name, value)
            p.start()
            self.addCleanup(p.stop)

    def open(self, url, timeout):
        self.calls.append((url, timeout))
        return self.answer()

    def fails(self, message):
        with self.assertRaises(OSError) as e:
            boards.fetch(self.base)
        self.assertEqual(str(e.exception), f"board 'demo-buck': {message}")
        return e.exception

    def parts(self):
        return list(self.cache.glob("part-*"))

    def test_fetch_then_reuse(self):
        self.assertEqual(boards.fetch(self.base), self.dest)
        self.assertEqual(self.dest.read_bytes(), BOARD)
        self.assertEqual(boards.fetch(self.base), self.dest)
        self.assertEqual(self.calls, [(self.base.files[0]["url"], 60)])
        self.assertEqual(self.parts(), [])

    def test_failures_leave_nothing_and_can_be_retried(self):
        def timeout():
            raise TimeoutError("timed out")

        def bad_url():
            raise ValueError("Invalid IPv6 URL")

        start = f"could not download demo/buck.kicad_pcb from {self.base.files[0]['url']}: "
        for answer, message in ((lambda: io.BytesIO(b"other"), "demo/buck.kicad_pcb does not match its recorded hash"),
                                (Cut, start + "IncompleteRead(3 bytes read)"), (timeout, start + "timed out"),
                                (bad_url, start + "Invalid IPv6 URL")):
            with self.subTest(message=message):
                self.answer = answer
                self.fails(message)
                self.assertFalse(self.dest.exists())
                self.assertEqual(self.parts(), [])
        self.answer = lambda: io.BytesIO(BOARD)
        self.assertEqual(boards.fetch(self.base), self.dest)

    def test_a_cut_off_download(self):
        start = f"could not download demo/buck.kicad_pcb from {self.base.files[0]['url']}: IncompleteRead("
        sized = b"Content-Length: %d" % len(BOARD)
        for name, answer in (("shorter than announced", lambda: reply(sized, BOARD[:5])),
                             ("nothing at all", lambda: reply(sized, b"")),
                             ("in chunks", lambda: reply(b"Transfer-Encoding: chunked", b"%x\r\n" % len(BOARD) + BOARD[:5]))):
            with self.subTest(name):
                self.answer = answer
                with self.assertRaises(OSError) as e:
                    boards.fetch(self.base)
                self.assertIn(start, str(e.exception))
                self.assertEqual((self.dest.exists(), self.parts()), (False, []))
                self.assertEqual([p for p in self.cache.rglob("*") if p.is_file()], [])
        self.answer = lambda: reply(sized, BOARD)
        self.assertEqual(boards.fetch(self.base), self.dest)

    def test_too_large(self):
        with mock.patch.object(boards, "MAX_BYTES", len(BOARD) - 1):
            self.fails("demo/buck.kicad_pcb is larger than 100 MB")
        self.assertEqual((self.dest.exists(), self.parts()), (False, []))

    def test_a_changed_file_is_refused_and_kept(self):
        boards.fetch(self.base)
        self.dest.write_bytes(b"edited")
        self.fails(f"{self.dest} was changed; delete it and run again")
        self.assertEqual(self.dest.read_bytes(), b"edited")

    def other_process(self, data):
        def answer():
            self.dest.parent.mkdir(parents=True, exist_ok=True)
            self.dest.write_bytes(data)
            return io.BytesIO(BOARD)
        self.answer = answer

    def test_another_process_finished_first(self):
        self.other_process(BOARD)
        self.assertEqual(boards.fetch(self.base), self.dest)
        self.assertEqual(self.parts(), [])

    @unittest.skipUnless(os.name == "nt", "only Windows refuses to rename onto a file")
    def test_another_process_left_the_wrong_file(self):
        self.other_process(b"other")
        self.fails(f"{self.dest} was changed; delete it and run again")
        self.assertEqual((self.dest.read_bytes(), self.parts()), (b"other", []))

    def test_new_file_versions_get_a_new_folder(self):
        first = boards.fetch(self.base)
        self.base.files[0]["sha256"] = hashlib.sha256(b"new").hexdigest()
        self.answer = lambda: io.BytesIO(b"new")
        second = boards.fetch(self.base)
        self.assertNotEqual(first.parent, second.parent)
        self.assertEqual((first.read_bytes(), second.read_bytes()), (BOARD, b"new"))

    def link(self, at, to):
        at.parent.mkdir(parents=True, exist_ok=True)
        to.mkdir()
        try:
            os.symlink(to, at, target_is_directory=True)
        except OSError as e:
            if os.name != "nt":
                self.skipTest(f"cannot create a symbolic link here: {e}")
            try:   # a junction needs no special right and leads out of the folder just the same
                import _winapi
                _winapi.CreateJunction(str(to), str(at))
            except OSError as e:
                self.skipTest(f"cannot create a symbolic link or junction here: {e}")

    def test_a_link_planted_as_the_board_folder(self):
        self.link(self.folder, self.dir / "outside")
        self.fails("demo/buck.kicad_pcb leaves the board's folder")
        self.assertEqual((self.calls, list((self.dir / "outside").iterdir())), ([], []))

    def test_a_link_planted_inside_the_board_folder(self):
        self.link(self.folder / "demo", self.dir / "outside")
        self.fails("demo/buck.kicad_pcb leaves the board's folder")
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
