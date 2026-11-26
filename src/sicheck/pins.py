"""Pin-consistency checks across Liberty, LEF and gate-level Verilog.

Each file type describes the same cells from a different angle. If they disagree, tools fail late (or, worse,
treat a pin as floating or untimed). Every rule is deterministic and reports where it looked.
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from dataclasses import dataclass, field

from . import __version__
from .libparse import scan_lef, scan_liberty
from .rules import SEVERITY_ORDER, Finding
from .vparse import parse_verilog

_MAX_EXAMPLES = 3


@dataclass
class PinResult:
    inputs: list = field(default_factory=list)  # {path, kind, sha256, bytes}
    findings: list = field(default_factory=list)
    coverage: dict = field(default_factory=dict)
    detail: list = field(default_factory=list)  # per offending object, see check(); not part of the JSON report

    def counts(self) -> dict:
        c = {"error": 0, "warn": 0, "info": 0}
        for f in self.findings:
            c[f.severity] += 1
        return c

    def to_dict(self) -> dict:
        return {
            "tool": {"name": "sicheck", "version": __version__},
            "inputs": self.inputs,
            "coverage": self.coverage,
            "summary": self.counts(),
            "findings": [f.to_dict() for f in self.findings],
        }


def _read(path: str):
    with open(path, "rb") as fh:
        data = fh.read()
    return data, data.decode("utf-8-sig", errors="replace")


def _norm_dir(d: str) -> str:
    d = (d or "").lower()
    return {"feedthru": "inout"}.get(d, d)


@dataclass
class _Cell:
    kind: str  # lib | lef | module
    pins: dict  # signal pin -> direction
    buses: set = field(default_factory=set)
    power: set = field(default_factory=set)

    def has_pin(self, name: str) -> bool:
        if name in self.pins or name in self.buses or name in self.power:
            return True
        return any(p.startswith(name + "[") for p in self.pins)


def _lib_cell(c) -> _Cell:
    return _Cell(
        "lib",
        # direction "internal" marks a latch node inside the cell, not a pin anyone can connect
        {p.name: _norm_dir(p.direction) for p in c.pins.values() if not p.power and p.direction != "internal"},
        set(c.buses),
        {p.name for p in c.pins.values() if p.power},
    )


def _lef_cell(m) -> _Cell:
    return _Cell(
        "lef",
        {p.name: _norm_dir(p.direction) for p in m.pins.values() if not p.power},
        set(),
        {p.name for p in m.pins.values() if p.power},
    )


def check(libs: dict, lefs: dict, nets: list, detail: list | None = None) -> tuple:
    """libs/lefs: {path: {cell: obj}}; nets: [(path, Netlist)]. Returns (findings, coverage).

    If ``detail`` is a list, one dict {rule, subject, pin} is appended per offending object (an instance name for
    netlist rules, a cell name for Liberty/LEF rules). Findings stay aggregated; this is for benchmark checking."""
    out: list = []

    def note(rule, subject, pin=""):
        if detail is not None:
            detail.append({"rule": rule, "subject": subject, "pin": pin})

    def add(rule, sev, where, line, msg, why="", fix="", snip=""):
        out.append(Finding(rule, sev, line, msg, why, fix, snip, where))

    # Merge the libraries; disagreement between them is its own finding (PIN007).
    lib_cells: dict = {}
    lib_src: dict = {}
    for path, cells in libs.items():
        for name, c in cells.items():
            cur = _lib_cell(c)
            if name in lib_cells:
                if set(cur.pins) != set(lib_cells[name].pins):
                    diff = sorted(set(cur.pins) ^ set(lib_cells[name].pins))
                    add("PIN007", "error", path, c.line,
                        f"Cell {name} has different pins in {lib_src[name]} and {path}: {', '.join(diff[:6])}",
                        "Corner libraries of one cell must expose the same pins, or analysis differs per corner.",
                        "Regenerate the libraries from the same source.")
                continue
            lib_cells[name], lib_src[name] = cur, path
    lef_cells: dict = {}
    lef_src: dict = {}
    lef_line: dict = {}
    for path, macros in lefs.items():
        for name, m in macros.items():
            if name not in lef_cells:
                lef_cells[name], lef_src[name], lef_line[name] = _lef_cell(m), path, m.line

    # ---- Liberty <-> LEF -------------------------------------------------
    if libs and lefs:
        for name in sorted(lib_cells):
            lc = lib_cells[name]
            lib_line = libs[lib_src[name]][name].line
            if name not in lef_cells:
                add("PIN001", "error", lib_src[name], lib_line,
                    f"Cell {name} is in the Liberty file but has no LEF macro",
                    "Placement and routing cannot use a cell with a timing model but no physical abstract.",
                    "Add the macro to the LEF, or remove the cell from the library.")
                note("PIN001", name)
                continue
            ec = lef_cells[name]
            where = lef_src[name]
            for p in sorted(set(lc.pins) - set(ec.pins)):
                if p in lc.buses:
                    continue
                note("PIN003", name, p)
                add("PIN003", "error", where, lef_line[name],
                    f"{name}: Liberty pin {p} ({lc.pins[p] or '?'}) is missing from the LEF macro",
                    "The pin has timing but no physical shape, so it cannot be routed.",
                    "Fix the LEF abstract or the Liberty pin name.")
            for p in sorted(set(ec.pins) - set(lc.pins)):
                if any(q.startswith(p + "[") for q in lc.pins) or p in lc.buses:
                    continue
                note("PIN004", name, p)
                add("PIN004", "error", where, lef_line[name],
                    f"{name}: LEF pin {p} ({ec.pins[p] or '?'}) has no Liberty pin",
                    "The pin exists physically but the timer has no arc or direction for it.",
                    "Fix the Liberty pin name or the LEF abstract.")
            for p in sorted(set(lc.pins) & set(ec.pins)):
                a, b = lc.pins[p], ec.pins[p]
                if a and b and a != "internal" and a != b:
                    note("PIN005", name, p)
                    add("PIN005", "error", where, lef_line[name],
                        f"{name}: pin {p} is {a} in Liberty but {b} in LEF",
                        "Opposite views of one pin: tools may connect or time it the wrong way round.",
                        "Correct whichever file is wrong.")
            if lc.power != ec.power:
                diff = sorted(lc.power ^ ec.power)
                note("PIN006", name)
                add("PIN006", "warn", where, lef_line[name],
                    f"{name}: power/ground pins differ between Liberty and LEF: {', '.join(diff)}",
                    "Power-pin names must match for power connection and UPF checks.",
                    "Align the pg_pin names with the LEF POWER/GROUND pins.")
        phys = sorted(set(lef_cells) - set(lib_cells))
        if phys:
            shown = ", ".join(phys[:_MAX_EXAMPLES + 2])
            more = f" (+{len(phys) - _MAX_EXAMPLES - 2} more)" if len(phys) > _MAX_EXAMPLES + 2 else ""
            add("PIN002", "info", lef_src[phys[0]], lef_line[phys[0]],
                f"{len(phys)} LEF macro(s) have no Liberty cell: {shown}{more}",
                "Normal for physical-only cells (fill, tap, decap). A macro that should be timed would be missed.",
                "Check the list for anything that should have a timing model.")

    # ---- netlist -> cells --------------------------------------------------
    n_inst = n_checked = n_unchecked = 0
    modules: dict = {}
    for path, nl in nets:
        for name, m in nl.modules.items():
            modules[name] = (path, m)
    agg: dict = defaultdict(list)  # (rule, cell, pin) -> [(path, line, inst)]

    def resolve(cell: str):
        if cell in lib_cells:
            return lib_cells[cell]
        if cell in lef_cells:
            return lef_cells[cell]
        if cell in modules:
            m = modules[cell][1]
            return _Cell("module", {k: _norm_dir(v) for k, v in m.ports.items()})
        return None

    for path, nl in nets:
        for mod in nl.modules.values():
            for inst in mod.instances:
                n_inst += 1
                cell = resolve(inst.cell)
                if cell is None:
                    if libs or lefs:
                        agg[("PIN010", inst.cell, "")].append((path, inst.line, inst.name))
                    else:
                        n_unchecked += 1
                    continue
                if cell.kind == "lef" and libs:
                    agg[("PIN015", inst.cell, "")].append((path, inst.line, inst.name))
                if inst.wildcard or inst.positional:
                    n_unchecked += 1
                    agg[("PIN014", inst.cell, "")].append((path, inst.line, inst.name))
                    continue
                n_checked += 1
                seen = set()
                for c in inst.conns:
                    if not cell.has_pin(c.pin):
                        agg[("PIN011", inst.cell, c.pin)].append((path, c.line, inst.name))
                    if c.pin in seen:
                        agg[("PIN013", inst.cell, c.pin)].append((path, c.line, inst.name))
                    seen.add(c.pin)
                connected = {c.pin for c in inst.conns if c.connected}
                for pin, d in cell.pins.items():
                    # a whole-bus connection (.d(x)) covers every member d[0], d[1], ...
                    if d == "input" and pin not in connected and pin.split("[", 1)[0] not in connected:
                        agg[("PIN012", inst.cell, pin)].append((path, inst.line, inst.name))

    text = {
        "PIN010": ("error", "Instance of cell {cell}, which is in no Liberty, LEF or netlist module",
                   "The tool cannot place or time an unknown cell.", "Check the cell name and the library set."),
        "PIN011": ("error", "{cell} has no pin {pin}, but an instance connects it",
                   "A misspelt pin is dropped by some tools and rejected by others.",
                   "Use the pin names from the Liberty file."),
        "PIN012": ("warn", "{cell} input pin {pin} is not connected",
                   "A floating input gives an undefined value and an untimed or pessimistic path.",
                   "Tie it to a constant or a driver."),
        "PIN013": ("error", "Pin {pin} of {cell} is connected twice in one instance",
                   "Only one connection can be right.", "Remove the duplicate."),
        "PIN014": ("warn", "Instance of {cell} uses positional or wildcard connections, so its pins were not checked",
                   "Pin names are not visible, so mismatches cannot be found.",
                   "Use named connections (.PIN(net))."),
        "PIN015": ("warn", "Instance of {cell}, which has a LEF macro but no Liberty model",
                   "STA cannot time through a cell with no Liberty model.", "Add the Liberty file for it."),
    }
    for (rule, cell, pin), hits in sorted(agg.items()):
        for _, _, inst_name in hits:
            note(rule, inst_name, pin)
        sev, msg, why, fix = text[rule]
        where, line, _ = hits[0]
        ex = ", ".join(i for _, _, i in hits[:_MAX_EXAMPLES])
        more = f" (+{len(hits) - _MAX_EXAMPLES} more)" if len(hits) > _MAX_EXAMPLES else ""
        add(rule, sev, where, line, f"{msg.format(cell=cell, pin=pin)}: {len(hits)} instance(s): {ex}{more}",
            why, fix)

    behavioural = sum(nl.behavioural for _, nl in nets)
    if behavioural:
        add("PIN900", "info", nets[0][0], 0,
            f"{behavioural} behavioural statement(s) in the netlist were not read",
            "Only structural instances are checked.", "Check the synthesised gate-level netlist instead.")
    if n_unchecked and not (libs or lefs):
        add("PIN900", "warn", nets[0][0], 0,
            "No Liberty or LEF given, so instances were only checked against modules in the netlist",
            "Library cells could not be resolved.", "Pass --lib and --lef.")

    cov = {
        "liberty_cells": len(lib_cells),
        "lef_macros": len(lef_cells),
        "netlist_modules": len(modules),
        "instances": n_inst,
        "instances_pin_checked": n_checked,
        "instances_not_pin_checked": n_unchecked,
        "behavioural_statements_not_read": behavioural,
    }
    out.sort(key=lambda f: (-SEVERITY_ORDER[f.severity], f.rule, f.where, f.line))
    return out, cov


def analyze(lib_paths=(), lef_paths=(), netlist_paths=()) -> PinResult:
    res = PinResult()
    libs, lefs, nets = {}, {}, []
    for kind, paths in (("liberty", lib_paths), ("lef", lef_paths), ("netlist", netlist_paths)):
        for p in paths:
            data, text = _read(p)
            res.inputs.append({"path": p, "kind": kind, "sha256": hashlib.sha256(data).hexdigest(),
                               "bytes": len(data)})
            if kind == "liberty":
                libs[p] = scan_liberty(text)
            elif kind == "lef":
                lefs[p] = scan_lef(text)
            else:
                nets.append((p, parse_verilog(text)))
    res.findings, res.coverage = check(libs, lefs, nets, res.detail)
    return res
