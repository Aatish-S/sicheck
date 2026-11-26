"""Structural-Verilog reader: modules, their ports, and cell instances with named pin connections.

Built for gate-level netlists (Yosys / OpenROAD output). It does not elaborate or evaluate anything;
behavioural constructs are counted in ``Netlist.behavioural`` so the report can say what was not read.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class Conn:
    pin: str
    connected: bool
    line: int


@dataclass
class Instance:
    cell: str
    name: str
    line: int
    conns: list = field(default_factory=list)  # named connections
    positional: int = 0
    wildcard: bool = False


@dataclass
class Module:
    name: str
    line: int
    ports: dict = field(default_factory=dict)  # name -> direction ('' if unknown)
    instances: list = field(default_factory=list)


@dataclass
class Netlist:
    modules: dict = field(default_factory=dict)
    behavioural: int = 0  # statements of constructs that were not read


_TOK = re.compile(
    r"""
      (?P<esc>\\\S+)
    | (?P<num>\d*'[sS]?[bBoOdDhH][0-9a-fA-F_xXzZ?]+|\d[\d_]*(?:\.\d+)?)
    | (?P<id>[A-Za-z_][\w$]*)
    | (?P<str>"(?:[^"\\]|\\.)*")
    | (?P<p>\S)
    """,
    re.X | re.S,
)
_NOISE = re.compile(r"/\*.*?\*/|//[^\n]*|\(\*.*?\*\)", re.S)

_DIRS = {"input", "output", "inout"}
_NETTYPES = {"wire", "reg", "logic", "signed", "unsigned", "tri", "wand", "wor", "var"}
_SKIP = {
    "wire", "reg", "logic", "assign", "parameter", "localparam", "supply0", "supply1", "tri", "wand", "wor",
    "genvar", "integer", "real", "defparam", "time", "event",
}
_BEHAVIOURAL = {"always", "initial", "function", "task", "generate", "specify", "primitive", "table",
                "always_comb", "always_ff", "always_latch", "endfunction", "endtask", "endgenerate",
                "endspecify", "endprimitive", "endtable", "for", "if", "else", "begin", "end", "case"}
_GATES = {"and", "or", "nand", "nor", "xor", "xnor", "not", "buf", "bufif0", "bufif1", "notif0", "notif1",
          "nmos", "pmos", "cmos", "tran", "pullup", "pulldown"}


def _blank(m) -> str:
    return "\n" * m.group(0).count("\n")


def _tokens(text: str) -> list:
    text = _NOISE.sub(_blank, text)
    out, line, last = [], 1, 0
    for m in _TOK.finditer(text):
        line += text.count("\n", last, m.start())
        last = m.start()
        kind = m.lastgroup
        s = m.group(0)
        if kind == "esc":
            out.append(("id", s[1:], line))
        else:
            out.append((kind, s, line))
    return out


def _close(toks, i) -> int:
    """toks[i] is an opener; return the index just after its matching closer."""
    pairs = {"(": ")", "[": "]", "{": "}"}
    stack = [pairs[toks[i][1]]]
    i += 1
    while i < len(toks) and stack:
        t = toks[i][1]
        if t in pairs and toks[i][0] == "p":
            stack.append(pairs[t])
        elif stack and t == stack[-1] and toks[i][0] == "p":
            stack.pop()
        i += 1
    return i


def _split_commas(toks) -> list:
    items, cur, depth = [], [], 0
    for t in toks:
        if t[0] == "p" and t[1] in "([{":
            depth += 1
        elif t[0] == "p" and t[1] in ")]}":
            depth -= 1
        if t[0] == "p" and t[1] == "," and depth == 0:
            items.append(cur)
            cur = []
        else:
            cur.append(t)
    items.append(cur)
    return items


def _parse_conns(toks, inst: Instance) -> None:
    if not toks:  # "cell u ();" has no connections at all
        return
    for item in _split_commas(toks):
        if not item:
            inst.positional += 1  # an empty positional slot is an unconnected pin
            continue
        if item[0][1] == ".":
            if len(item) > 1 and item[1][1] == "*":
                inst.wildcard = True
                continue
            if len(item) < 2:
                continue
            pin, line = item[1][1], item[1][2]
            if len(item) > 2 and item[2][1] == "(":
                inner = item[3:-1] if item[-1][1] == ")" else item[3:]
                inst.conns.append(Conn(pin, len(inner) > 0, line))
            else:
                inst.conns.append(Conn(pin, True, line))  # SystemVerilog implicit '.pin'
        else:
            inst.positional += 1


def _parse_instances(stmt) -> list | None:
    first = stmt[0]
    if first[0] != "id" or first[1] in _SKIP or first[1] in _DIRS or first[1] in _GATES \
            or first[1] in _BEHAVIOURAL:
        return None
    k = 1
    if k < len(stmt) and stmt[k][1] == "#":
        k += 1
        k = _close(stmt, k) if k < len(stmt) and stmt[k][1] == "(" else k + 1
    found = []
    while k < len(stmt):
        if stmt[k][0] != "id":
            return None if not found else found
        name, line = stmt[k][1], stmt[k][2]
        k += 1
        if k < len(stmt) and stmt[k][1] == "[":
            k = _close(stmt, k)
        if k >= len(stmt) or stmt[k][1] != "(":
            return None if not found else found
        end = _close(stmt, k)
        inst = Instance(first[1], name, line)
        _parse_conns(stmt[k + 1:end - 1], inst)
        found.append(inst)
        k = end
        if k < len(stmt) and stmt[k][1] == ",":
            k += 1
            continue
        break
    return found or None


def _decl_names(stmt, start) -> list:
    names, k = [], start
    while k < len(stmt):
        t = stmt[k]
        if t[0] == "p" and t[1] == "[":
            k = _close(stmt, k)
            continue
        if t[0] == "id" and t[1] not in _NETTYPES:
            names.append(t[1])
        k += 1
    return names


def _parse_header(toks, i, mod: Module) -> int:
    """toks[i] is '(' of the port list; fills mod.ports; returns index after ')'."""
    end = _close(toks, i)
    cur = ""
    k = i + 1
    while k < end - 1:
        t = toks[k]
        if t[0] == "p" and t[1] == "[":
            k = _close(toks, k)
            continue
        if t[0] == "id":
            if t[1] in _DIRS:
                cur = t[1]
            elif t[1] not in _NETTYPES:
                mod.ports[t[1]] = cur
        k += 1
    return end


def parse_verilog(text: str) -> Netlist:
    toks = _tokens(text)
    net = Netlist()
    n, i = len(toks), 0
    while i < n:
        if not (toks[i][0] == "id" and toks[i][1] in ("module", "macromodule")):
            i += 1
            continue
        i += 1
        if i >= n:
            break
        mod = Module(toks[i][1], toks[i][2])
        net.modules[mod.name] = mod
        i += 1
        if i < n and toks[i][1] == "#":  # parameter list
            i += 1
            i = _close(toks, i) if i < n and toks[i][1] == "(" else i
        if i < n and toks[i][1] == "(":
            i = _parse_header(toks, i, mod)
        while i < n and toks[i][1] != ";":
            i += 1
        i += 1
        while i < n and toks[i][1] != "endmodule":
            j, depth = i, 0
            while j < n:
                t = toks[j]
                if t[0] == "p" and t[1] in "([{":
                    depth += 1
                elif t[0] == "p" and t[1] in ")]}":
                    depth -= 1
                elif t[1] == "endmodule" and t[0] == "id":
                    break
                elif t[0] == "p" and t[1] == ";" and depth <= 0:
                    break
                j += 1
            stmt = toks[i:j]
            i = j + 1 if j < n and toks[j][1] == ";" else j
            if not stmt:
                continue
            head = stmt[0][1]
            if stmt[0][0] == "id" and head in _DIRS:
                for name in _decl_names(stmt, 1):
                    mod.ports[name] = head
            elif stmt[0][0] == "id" and head in _BEHAVIOURAL:
                net.behavioural += 1
            elif stmt[0][0] == "id" and head in _SKIP:
                continue
            else:
                insts = _parse_instances(stmt)
                if insts:
                    mod.instances.extend(insts)
        i += 1  # endmodule
    return net
