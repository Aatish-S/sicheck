"""Minimal extractors for the *pin facts* in Liberty (.lib) and LEF files.

Not general parsers: they read only cell/macro names, pin names, directions and power/ground flags.
Strings and comments are consumed first so braces or keywords inside them are never misread.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# --------------------------------------------------------------------------- Liberty


@dataclass
class LibPin:
    name: str
    direction: str = ""
    line: int = 0
    power: bool = False  # pg_pin


@dataclass
class LibCell:
    name: str
    line: int = 0
    pins: dict = field(default_factory=dict)  # name -> LibPin
    buses: set = field(default_factory=set)


_LIB_TOKEN = re.compile(
    r"""
      (?P<comment>/\*.*?\*/|//[^\n]*)
    | (?P<string>"(?:[^"\\]|\\.)*")
    | (?P<group>[A-Za-z_][\w$]*)\s*\((?P<args>[^()]*)\)\s*\{
    | \bdirection\b\s*:\s*"?(?P<dirv>\w+)"?\s*;
    | (?P<open>\{)
    | (?P<close>\})
    """,
    re.X | re.S,
)

_PIN_KINDS = ("pin", "pg_pin", "bus", "bundle")


def _clean(name: str) -> str:
    return name.strip().strip('"').strip()


def scan_liberty(text: str) -> dict:
    """Return {cell name: LibCell}."""
    cells: dict = {}
    stack: list = []  # entries: (kind, obj)
    line = 1
    last = 0
    for m in _LIB_TOKEN.finditer(text):
        line += text.count("\n", last, m.start())
        last = m.start()
        if m.group("comment") is not None or m.group("string") is not None:
            continue
        if m.group("group") is not None:
            kind, name = m.group("group"), _clean(m.group("args"))
            obj = None
            parent = stack[-1] if stack else (None, None)
            if kind == "cell":
                obj = LibCell(name, line)
                cells[name] = obj
            elif kind in _PIN_KINDS and parent[0] in ("cell", "bus", "bundle"):
                cell = parent[1] if parent[0] == "cell" else _owner_cell(stack)
                if kind in ("bus", "bundle"):
                    cell.buses.add(name)
                    obj = LibPin(name, "", line)  # carries the default direction for members only
                else:
                    obj = LibPin(name, "inout" if kind == "pg_pin" else "", line, kind == "pg_pin")
                    if parent[0] in ("bus", "bundle"):
                        obj.direction = parent[1].direction
                    cell.pins[name] = obj
            stack.append((kind, obj))
        elif m.group("dirv") is not None:
            if stack and stack[-1][0] in _PIN_KINDS and stack[-1][1] is not None:
                stack[-1][1].direction = m.group("dirv").lower()
        elif m.group("open") is not None:
            stack.append(("", None))
        elif m.group("close") is not None and stack:
            stack.pop()
    return cells


def _owner_cell(stack):
    for kind, obj in reversed(stack):
        if kind == "cell":
            return obj
    raise ValueError("pin outside cell")  # unreachable: callers check the parent chain


# --------------------------------------------------------------------------- LEF


@dataclass
class LefPin:
    name: str
    direction: str = ""
    use: str = "SIGNAL"
    line: int = 0

    @property
    def power(self) -> bool:
        return self.use in ("POWER", "GROUND")


@dataclass
class LefMacro:
    name: str
    line: int = 0
    pins: dict = field(default_factory=dict)  # name -> LefPin


_LEF_WORD = re.compile(r"[^\s;]+|;")


def scan_lef(text: str) -> dict:
    """Return {macro name: LefMacro}."""
    macros: dict = {}
    macro = None
    pin = None
    for no, raw in enumerate(text.splitlines(), 1):
        body = raw.split("#", 1)[0]
        w = _LEF_WORD.findall(body)
        if not w:
            continue
        key = w[0]
        if key == "MACRO" and len(w) > 1:
            macro = LefMacro(w[1], no)
            macros[w[1]] = macro
            pin = None
        elif key == "PIN" and macro is not None and pin is None and len(w) > 1:
            pin = LefPin(w[1], line=no)
            macro.pins[w[1]] = pin
        elif key == "DIRECTION" and pin is not None and len(w) > 1:
            pin.direction = w[1].lower()
        elif key == "USE" and pin is not None and len(w) > 1:
            pin.use = w[1].upper()
        elif key == "END" and len(w) > 1:
            if pin is not None and w[1] == pin.name:
                pin = None
            elif macro is not None and w[1] == macro.name:
                macro, pin = None, None
    return macros
