"""SDC semantic model: turns evaluated SDC commands into clocks, groups and exceptions."""

from __future__ import annotations

from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from typing import Optional

from .tclish import Command, ObjRef, tcl_list


class SdcError(Exception):
    pass


def _norm(p: str) -> str:
    return p.replace("\\", "")


@dataclass
class Endpoint:
    """One -from / -to / -through argument: parallel lists of object kind and name."""

    kinds: tuple = ()
    names: tuple = ()

    @property
    def present(self) -> bool:
        return bool(self.names)


def _endpoint(values) -> Endpoint:
    kinds, names = [], []
    for v in values:
        if isinstance(v, ObjRef):
            for p in v.patterns:
                kinds.append(v.kind)
                names.append(_norm(p))
        else:
            for p in tcl_list(str(v)):
                kinds.append("unknown")
                names.append(_norm(p))
    return Endpoint(tuple(kinds), tuple(names))


def _flat_patterns(values) -> list:
    out = []
    for v in values:
        if isinstance(v, ObjRef):
            out.extend(_norm(p) for p in v.patterns)
        else:
            out.extend(_norm(p) for p in tcl_list(str(v)))
    return out


def _is_number(s: str) -> bool:
    try:
        float(s)
        return True
    except ValueError:
        return False


def parse_opts(args, spec):
    """Split args into ({flag: [values]}, positional, unknown_flags). spec maps flag -> arity (0/1)."""
    opts: dict = {}
    pos: list = []
    unknown: list = []
    i = 0
    while i < len(args):
        a = args[i]
        if isinstance(a, str) and a.startswith("-") and len(a) > 1 and not _is_number(a):
            if a in spec:
                if spec[a] == 0:
                    opts.setdefault(a, []).append(True)
                    i += 1
                else:
                    if i + 1 >= len(args):
                        raise SdcError(f"option {a} needs a value")
                    opts.setdefault(a, []).append(args[i + 1])
                    i += 2
            else:
                unknown.append(a)
                i += 1
        else:
            pos.append(a)
            i += 1
    return opts, pos, unknown


def _first(opts, flag):
    v = opts.get(flag)
    return v[0] if v else None


@dataclass
class Clock:
    name: str
    kind: str  # primary | generated | virtual
    target: tuple = ()
    source: tuple = ()
    master_given: Optional[str] = None
    master: Optional[str] = None
    line: int = 0
    add: bool = False


@dataclass
class FalsePath:
    line: int
    raw: str
    from_: Endpoint
    to: Endpoint
    through: list


@dataclass
class ClockGroups:
    line: int
    raw: str
    mode: str  # asynchronous | logically_exclusive | physically_exclusive
    groups: list  # list[list[str]] of patterns


@dataclass
class Multicycle:
    line: int
    raw: str
    kind: str  # setup | hold
    value: Optional[int]
    from_: Endpoint
    to: Endpoint
    through: list


@dataclass
class SdcModel:
    defs: list = field(default_factory=list)  # every clock definition, in order
    clocks: dict = field(default_factory=dict)  # current clocks by name
    overwrites: list = field(default_factory=list)  # (new, old) pairs
    false_paths: list = field(default_factory=list)
    groups: list = field(default_factory=list)
    multicycles: list = field(default_factory=list)
    problems: list = field(default_factory=list)  # (line, message)
    n_modelled: int = 0
    n_other: int = 0

    # -- clocks
    def _define(self, clk: Clock) -> None:
        self.defs.append(clk)
        if clk.target and not clk.add:
            for old in list(self.clocks.values()):
                if old.target == clk.target and old.name != clk.name:
                    self.overwrites.append((clk, old))
                    del self.clocks[old.name]
        self.clocks[clk.name] = clk

    def _resolve_masters(self) -> None:
        for clk in self.clocks.values():
            if clk.kind != "generated":
                continue
            if clk.master_given:
                clk.master = clk.master_given if clk.master_given in self.clocks else None
                continue
            for other in self.clocks.values():
                if other is not clk and other.target and other.target == clk.source:
                    clk.master = other.name
                    break

    def root_of(self, name: str) -> str:
        seen = set()
        while True:
            c = self.clocks.get(name)
            if c is None or c.master is None or name in seen:
                return name
            seen.add(name)
            name = c.master

    def chain(self, name: str) -> list:
        """name and all of its masters, nearest first."""
        out, seen = [name], {name}
        while True:
            c = self.clocks.get(out[-1])
            if c is None or c.master is None or c.master in seen:
                return out
            out.append(c.master)
            seen.add(c.master)

    def expand(self, patterns):
        """Match patterns against defined clocks -> (matched names, unmatched patterns)."""
        matched, unmatched = [], []
        for p in patterns:
            hits = [n for n in self.clocks if fnmatchcase(n, p)]
            if hits:
                matched.extend(h for h in hits if h not in matched)
            else:
                unmatched.append(p)
        return matched, unmatched

    def clock_names(self, ep: Endpoint):
        """Clock names if the endpoint consists purely of clock references, else None."""
        if not ep.present:
            return None
        out = []
        for kind, name in zip(ep.kinds, ep.names):
            if kind not in ("clock", "unknown"):
                return None
            matched, unmatched = self.expand([name])
            if kind == "unknown" and not matched:
                return None
            out.extend(matched if matched else [name])
        return out

    def group_pairs(self) -> set:
        pairs = set()
        for cg in self.groups:
            resolved = [self.expand(g)[0] for g in cg.groups]
            for i in range(len(resolved)):
                for j in range(i + 1, len(resolved)):
                    for x in resolved[i]:
                        for y in resolved[j]:
                            pairs.add(frozenset((x, y)))
        return pairs


# ----------------------------------------------------------------- handlers

_CREATE_CLOCK = {"-name": 1, "-period": 1, "-waveform": 1, "-add": 0, "-comment": 1}
_GEN_CLOCK = {
    "-name": 1, "-source": 1, "-master_clock": 1, "-divide_by": 1, "-multiply_by": 1,
    "-duty_cycle": 1, "-edges": 1, "-edge_shift": 1, "-invert": 0, "-combinational": 0,
    "-add": 0, "-pll_output": 1, "-pll_feedback": 1, "-comment": 1,
}
_GROUPS = {
    "-name": 1, "-logically_exclusive": 0, "-physically_exclusive": 0,
    "-asynchronous": 0, "-allow_paths": 0, "-group": 1, "-comment": 1,
}
_PATH_ENDS = {
    "-from": 1, "-rise_from": 1, "-fall_from": 1, "-to": 1, "-rise_to": 1, "-fall_to": 1,
    "-through": 1, "-rise_through": 1, "-fall_through": 1,
}
_FALSE_PATH = {"-setup": 0, "-hold": 0, "-rise": 0, "-fall": 0, "-reset_path": 0, "-comment": 1, **_PATH_ENDS}
_MULTICYCLE = {
    "-setup": 0, "-hold": 0, "-rise": 0, "-fall": 0, "-start": 0, "-end": 0, "-comment": 1, **_PATH_ENDS,
}


def _ends(opts):
    frm = _endpoint(opts.get("-from", []) + opts.get("-rise_from", []) + opts.get("-fall_from", []))
    to = _endpoint(opts.get("-to", []) + opts.get("-rise_to", []) + opts.get("-fall_to", []))
    through = [
        _endpoint([v])
        for flag in ("-through", "-rise_through", "-fall_through")
        for v in opts.get(flag, [])
    ]
    return frm, to, through


def _h_create_clock(m: SdcModel, c: Command) -> None:
    opts, pos, _ = parse_opts(c.args, _CREATE_CLOCK)
    targets = _flat_patterns(pos)
    name = _first(opts, "-name")
    if name is None:
        if not targets:
            raise SdcError("create_clock needs -name or a source object")
        name = targets[0]
    m._define(
        Clock(
            name=str(name),
            kind="primary" if targets else "virtual",
            target=tuple(targets),
            line=c.line,
            add="-add" in opts,
        )
    )


def _h_create_generated_clock(m: SdcModel, c: Command) -> None:
    opts, pos, _ = parse_opts(c.args, _GEN_CLOCK)
    targets = _flat_patterns(pos)
    name = _first(opts, "-name")
    if name is None:
        if not targets:
            raise SdcError("create_generated_clock needs -name or a target pin")
        name = targets[0]
    src = _first(opts, "-source")
    mg = _first(opts, "-master_clock")
    m._define(
        Clock(
            name=str(name),
            kind="generated",
            target=tuple(targets),
            source=tuple(_flat_patterns([src])) if src is not None else (),
            master_given=_flat_patterns([mg])[0] if mg is not None and _flat_patterns([mg]) else None,
            line=c.line,
            add="-add" in opts,
        )
    )


def _h_set_clock_groups(m: SdcModel, c: Command) -> None:
    opts, _, _ = parse_opts(c.args, _GROUPS)
    modes = [f for f in ("-asynchronous", "-logically_exclusive", "-physically_exclusive") if f in opts]
    if not modes:
        raise SdcError("set_clock_groups needs -asynchronous, -logically_exclusive or -physically_exclusive")
    groups = [_flat_patterns([g]) for g in opts.get("-group", [])]
    m.groups.append(ClockGroups(c.line, c.raw, modes[0].lstrip("-"), groups))


def _h_set_false_path(m: SdcModel, c: Command) -> None:
    opts, _, _ = parse_opts(c.args, _FALSE_PATH)
    frm, to, through = _ends(opts)
    if not (frm.present or to.present or through):
        raise SdcError("set_false_path needs -from, -through or -to")
    m.false_paths.append(FalsePath(c.line, c.raw, frm, to, through))


def _h_set_multicycle_path(m: SdcModel, c: Command) -> None:
    opts, pos, _ = parse_opts(c.args, _MULTICYCLE)
    value = None
    if pos:
        try:
            value = int(str(pos[0]))
        except ValueError:
            raise SdcError(f"multicycle value '{pos[0]}' is not an integer")
    frm, to, through = _ends(opts)
    kind = "hold" if "-hold" in opts else "setup"
    m.multicycles.append(Multicycle(c.line, c.raw, kind, value, frm, to, through))


_HANDLERS = {
    "create_clock": _h_create_clock,
    "create_generated_clock": _h_create_generated_clock,
    "set_clock_groups": _h_set_clock_groups,
    "set_false_path": _h_set_false_path,
    "set_multicycle_path": _h_set_multicycle_path,
}


def build_model(commands) -> SdcModel:
    m = SdcModel()
    for c in commands:
        handler = _HANDLERS.get(c.name)
        if handler is None:
            m.n_other += 1
            continue
        m.n_modelled += 1
        try:
            handler(m, c)
        except SdcError as e:
            m.problems.append((c.line, f"{c.name}: {e}"))
    m._resolve_masters()
    return m
