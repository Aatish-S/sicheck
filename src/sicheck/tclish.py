"""A tiny Tcl-subset reader/evaluator, just enough for SDC files.

It understands words (bare, "quoted", {braced}), ``$var``, ``[command]``
substitution, ``set``, ``expr`` and the SDC object queries (get_ports,
get_clocks, all_inputs, ...).  Anything dynamic (foreach, if, proc, ...) is
NOT executed: it is recorded as a diagnostic so a report can say honestly how
much of the file was analysed.
"""

from __future__ import annotations

import ast
import bisect
import operator
import re
from dataclasses import dataclass


class TclError(Exception):
    pass


@dataclass(frozen=True)
class ObjRef:
    """Result of get_ports / get_clocks / all_inputs ... (names are not resolved)."""

    kind: str  # port | pin | cell | net | clock | other
    patterns: tuple
    note: str = ""

    def __str__(self) -> str:
        return " ".join(self.patterns)


@dataclass
class Command:
    name: str
    args: list
    line: int
    raw: str


@dataclass
class Diagnostic:
    line: int
    kind: str  # "skipped" | "error"
    message: str


# ---------------------------------------------------------------- scanning


def _match(t: str, i: int) -> int:
    """t[i] is '{', '[' or '"'; return the index of the matching closer."""
    o = t[i]
    n = len(t)
    if o == "{":
        depth = 0
        j = i
        while j < n:
            c = t[j]
            if c == "\\":
                j += 2
                continue
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    return j
            j += 1
        raise TclError("unmatched {")
    if o == '"':
        j = i + 1
        while j < n:
            c = t[j]
            if c == "\\":
                j += 2
                continue
            if c == "[":
                j = _match(t, j) + 1
                continue
            if c == '"':
                return j
            j += 1
        raise TclError('unmatched "')
    j = i + 1
    while j < n:
        c = t[j]
        if c == "\\":
            j += 2
            continue
        if c in '{"[':
            j = _match(t, j) + 1
            continue
        if c == "]":
            return j
        j += 1
    raise TclError("unmatched [")


def _read_word(t: str, i: int):
    c = t[i]
    if c == "{":
        j = _match(t, i)
        return "brace", t[i + 1 : j], j + 1
    if c == '"':
        j = _match(t, i)
        return "quote", t[i + 1 : j], j + 1
    n = len(t)
    j = i
    while j < n:
        c = t[j]
        if c in " \t\r\n;":
            break
        if c == "\\":
            if j + 1 < n and t[j + 1] == "\n":
                break
            j += 2
            continue
        if c == "[":
            j = _match(t, j) + 1
            continue
        j += 1
    return "bare", t[i:j], j


def parse_script(t: str):
    """Split a script into (start, raw, [(kind, source), ...]) commands."""
    cmds = []
    i = 0
    n = len(t)
    while i < n:
        while i < n and t[i] in " \t\r\n;":
            i += 1
        if i >= n:
            break
        if t[i] == "#":
            while i < n and t[i] != "\n":
                i += 2 if t[i] == "\\" else 1
            continue
        start = i
        words = []
        while i < n:
            while i < n and (t[i] in " \t\r" or (t[i] == "\\" and i + 1 < n and t[i + 1] == "\n")):
                i += 2 if t[i] == "\\" else 1
            if i >= n or t[i] in "\n;":
                break
            kind, src, i = _read_word(t, i)
            words.append((kind, src))
        cmds.append((start, t[start:i], words))
    return cmds


def tcl_list(s: str) -> list:
    """Split a Tcl list string into elements."""
    out = []
    i = 0
    n = len(s)
    while i < n:
        while i < n and s[i].isspace():
            i += 1
        if i >= n:
            break
        if s[i] in '{"':
            j = _match(s, i)
            out.append(s[i + 1 : j])
            i = j + 1
        else:
            j = i
            while j < n and not s[j].isspace():
                j += 2 if s[j] == "\\" else 1
            out.append(s[i:j])
            i = j
    return out


# -------------------------------------------------------------- expressions

_BIN = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Mod: operator.mod,
}


def _eval_node(n):
    if isinstance(n, ast.Expression):
        return _eval_node(n.body)
    if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
        return n.value
    if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
        v = _eval_node(n.operand)
        return -v if isinstance(n.op, ast.USub) else v
    if isinstance(n, ast.BinOp):
        left = _eval_node(n.left)
        right = _eval_node(n.right)
        if isinstance(n.op, ast.Div):
            if right == 0:
                raise TclError("divide by zero")
            if isinstance(left, int) and isinstance(right, int):
                return left // right
            return left / right
        if isinstance(n.op, ast.Pow):
            if abs(right) > 64:
                raise TclError("exponent too large")
            return left**right
        op = _BIN.get(type(n.op))
        if op is None:
            raise TclError("unsupported operator in expr")
        return op(left, right)
    raise TclError("unsupported construct in expr")


def eval_expr(text: str):
    try:
        return _eval_node(ast.parse(text.strip(), mode="eval"))
    except SyntaxError as e:
        raise TclError(f"cannot evaluate expr '{text.strip()}'") from e


def _fmt(v) -> str:
    return str(v) if isinstance(v, int) else repr(v)


# ----------------------------------------------------------------- interpreter

_GET_FLAGS = {
    "-filter": 1,
    "-of_objects": 1,
    "-hsc": 1,
    "-regexp": 0,
    "-quiet": 0,
    "-nocase": 0,
    "-hierarchical": 0,
    "-exact": 0,
}

_QUERY_KIND = {
    "get_ports": "port",
    "get_pins": "pin",
    "get_cells": "cell",
    "get_nets": "net",
    "get_clocks": "clock",
    "get_lib_cells": "other",
    "get_lib_pins": "other",
    "get_libs": "other",
}

# Dynamic Tcl we deliberately do not execute.
_UNSUPPORTED = {
    "foreach", "for", "while", "if", "switch", "proc", "source", "eval", "catch",
    "puts", "lappend", "incr", "string", "lindex", "llength", "lrange", "array",
    "dict", "regexp", "regsub", "format", "append", "return", "uplevel", "namespace",
}

_VAR_RE = re.compile(r"\$(?:\{([^}]*)\}|([A-Za-z_][A-Za-z0-9_:]*))")


def _to_str(v) -> str:
    return str(v)


class Interp:
    def __init__(self):
        self.vars: dict = {}
        self.commands: list = []
        self.diags: list = []
        self._text = ""
        self._nl: list = []

    # -- entry point
    def run(self, text: str) -> None:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        self._text = text
        self._nl = [i for i, c in enumerate(text) if c == "\n"]
        try:
            self._exec(text, None)
        except TclError as e:
            self.diags.append(Diagnostic(1, "error", str(e)))

    def _line_at(self, pos: int) -> int:
        return bisect.bisect_left(self._nl, pos) + 1

    def _exec(self, script: str, fixed_line, nested: bool = False):
        last = ""
        for start, raw, words in parse_script(script):
            line = fixed_line or self._line_at(start)
            if nested:
                # An error inside [...] must abort the enclosing command, never
                # silently turn into an empty argument.
                last = self._run(words, line, raw)
                continue
            try:
                last = self._run(words, line, raw)
            except TclError as e:
                self.diags.append(Diagnostic(line, "error", f"{e}  [{raw.strip()[:80]}]"))
                last = ""
        return last

    # -- word evaluation
    def _word(self, kind: str, src: str, line: int):
        if kind == "brace":
            return src
        out: list = []
        buf: list = []

        def flush():
            if buf:
                out.append("".join(buf))
                buf.clear()

        i = 0
        n = len(src)
        while i < n:
            c = src[i]
            if c == "\\":
                if i + 1 < n:
                    buf.append({"n": "\n", "t": "\t"}.get(src[i + 1], src[i + 1]))
                    i += 2
                else:
                    buf.append("\\")
                    i += 1
            elif c == "$":
                m = _VAR_RE.match(src, i)
                if not m:
                    buf.append("$")
                    i += 1
                    continue
                name = m.group(1) or m.group(2)
                if name not in self.vars:
                    raise TclError(f'can\'t read "{name}": no such variable')
                flush()
                out.append(self.vars[name])
                i = m.end()
            elif c == "[":
                j = _match(src, i)
                flush()
                out.append(self._exec(src[i + 1 : j], line, nested=True))
                i = j + 1
            else:
                buf.append(c)
                i += 1
        flush()
        if len(out) == 1:
            return out[0]
        return "".join(_to_str(p) for p in out)

    # -- command dispatch
    def _run(self, words, line: int, raw: str):
        if not words:
            return ""
        vals = [self._word(k, s, line) for k, s in words]
        name = vals[0]
        args = vals[1:]
        if not isinstance(name, str):
            raise TclError("command name is not a string")
        if name == "set":
            return self._set(args)
        if name == "expr":
            return self._expr(args)
        if name == "list":
            return " ".join("{%s}" % a if " " in _to_str(a) else _to_str(a) for a in args)
        if name in _QUERY_KIND:
            return self._query(_QUERY_KIND[name], args)
        if name == "all_inputs":
            return ObjRef("port", ("<all_inputs>",), " ".join(map(_to_str, args)))
        if name == "all_outputs":
            return ObjRef("port", ("<all_outputs>",), " ".join(map(_to_str, args)))
        if name == "all_clocks":
            return ObjRef("clock", ("*",))
        if name == "all_registers":
            return ObjRef("cell", ("<all_registers>",), " ".join(map(_to_str, args)))
        if name in ("all_fanin", "all_fanout"):
            return ObjRef("other", (f"<{name}>",))
        if name in _UNSUPPORTED:
            self.diags.append(Diagnostic(line, "skipped", f"'{name}' is dynamic Tcl and was not analysed"))
            return ""
        self.commands.append(Command(name, args, line, raw.strip()))
        return ""

    def _set(self, args):
        if len(args) == 1:
            key = _to_str(args[0])
            if key not in self.vars:
                raise TclError(f'can\'t read "{key}": no such variable')
            return self.vars[key]
        if len(args) == 2:
            self.vars[_to_str(args[0])] = args[1]
            return args[1]
        raise TclError("wrong # args: set varName ?newValue?")

    def _expr(self, args):
        text = " ".join(_to_str(a) for a in args)

        def sub(m):
            name = m.group(1) or m.group(2)
            if name not in self.vars:
                raise TclError(f'can\'t read "{name}": no such variable')
            return _to_str(self.vars[name])

        return _fmt(eval_expr(_VAR_RE.sub(sub, text)))

    def _query(self, kind: str, args):
        patterns: list = []
        notes: list = []
        i = 0
        while i < len(args):
            a = args[i]
            if isinstance(a, str) and a in _GET_FLAGS:
                if _GET_FLAGS[a]:
                    notes.append(f"{a} {args[i + 1] if i + 1 < len(args) else ''}")
                    i += 2
                else:
                    notes.append(a)
                    i += 1
            elif isinstance(a, ObjRef):
                patterns.extend(a.patterns)
                i += 1
            else:
                patterns.extend(p.replace("\\", "") for p in tcl_list(_to_str(a)))
                i += 1
        if kind == "clock" and not patterns:
            patterns = ["*"]
        return ObjRef(kind, tuple(patterns), " ".join(notes))
