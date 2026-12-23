"""KiCad S-expression parser that remembers where each node sits in the file.

Edits replace exact character ranges, so everything else stays byte-identical.
"""
import re

_TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|[()]|[^\s()"]+', re.S)
_ESC = {"n": "\n", "t": "\t", "r": "\r"}


class Node(list):
    """[name, arg, ...]; children are Nodes, atoms are str."""
    __slots__ = ("start", "end")

    @property
    def name(self):
        return self[0] if self and isinstance(self[0], str) else ""

    def all(self, name):
        return [c for c in self if isinstance(c, Node) and c.name == name]

    def get(self, name):
        for c in self:
            if isinstance(c, Node) and c.name == name:
                return c
        return None

    def value(self, name, default=None):
        c = self.get(name)
        return c[1] if c is not None and len(c) > 1 else default

    def floats(self, name):
        c = self.get(name)
        out = []
        for a in (c[1:] if c is not None else []):
            try:
                out.append(float(a))
            except (TypeError, ValueError):
                pass
        return out


def _unquote(tok):
    if "\\" not in tok:
        return tok[1:-1]
    return re.sub(r"\\(.)", lambda m: _ESC.get(m[1], m[1]), tok[1:-1], flags=re.S)


def parse(text):
    stack, root = [], None
    for m in _TOKEN.finditer(text):
        tok = m[0]
        slip = tok == "filter_ratio" and text[m.start() - 1] == ")"      # some KiCad versions leave out this one bracket, and KiCad still opens the file
        if tok == "(" or slip:
            n = Node([tok] if slip else [])
            n.start = m.start()
            if stack:
                stack[-1].append(n)
            elif root is not None:
                raise ValueError("more than one top-level expression")
            stack.append(n)
        elif tok == ")":
            if not stack:
                raise ValueError(f"unexpected ')' at character {m.start()}")
            n = stack.pop()
            n.end = m.end()
            if not stack:
                root = n
        elif not stack:
            raise ValueError("not a KiCad file")
        else:
            stack[-1].append(_unquote(tok) if tok[0] == '"' else tok)
    if stack or root is None:
        raise ValueError("file is incomplete")
    return root


def splice(text, edits):
    """edits: [(start, end, new_text)], non-overlapping."""
    for s, e, new in sorted(edits, reverse=True):
        text = text[:s] + new + text[e:]
    return text
