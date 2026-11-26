"""SDC rules. Every rule is deterministic: same input, same findings."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from .sdc import SdcModel

SEVERITY_ORDER = {"info": 0, "warn": 1, "error": 2}

_RESET_RE = re.compile(r"(?<![a-z])(rst|reset)", re.I)


@dataclass
class Finding:
    rule: str
    severity: str  # error | warn | info
    line: int
    message: str
    why: str = ""
    fix: str = ""
    snippet: str = ""
    where: str = ""  # input file the finding is about (set by multi-file checkers)

    def to_dict(self) -> dict:
        d = asdict(self)
        if not d["where"]:
            del d["where"]  # keep single-file (SDC) reports unchanged
        return d


def _pairs_text(pairs, limit: int = 4) -> str:
    shown = ", ".join(f"{a} -> {b}" for a, b in pairs[:limit])
    return shown + (f" (+{len(pairs) - limit} more)" if len(pairs) > limit else "")


def check(model: SdcModel) -> list:
    out: list = []

    # SDC001 / SDC002: clock-to-clock false paths --------------------------
    directed: set = set()
    group_covered = model.group_pairs()
    for fp in model.false_paths:
        a = model.clock_names(fp.from_)
        b = model.clock_names(fp.to)
        if not (a and b) or fp.through:
            continue
        related, other = [], []
        for x in a:
            for y in b:
                directed.add((x, y))
                (related if model.root_of(x) == model.root_of(y) else other).append((x, y))
        if related:
            out.append(Finding(
                "SDC001", "error", fp.line,
                f"False path between related (same-source) clocks: {_pairs_text(related)}",
                "These clocks share a source, so their phase relationship is fixed and the paths are real "
                "synchronous paths. Removing them hides genuine setup and hold violations; STA reports clean.",
                "Delete the false path. If the paths are intentionally relaxed, use set_multicycle_path "
                "(setup N and hold N-1) instead.",
                fp.raw))
        if other:
            out.append(Finding(
                "SDC001", "warn", fp.line,
                f"Blanket clock-to-clock false path: {_pairs_text(other)}",
                "Every path between these clocks is no longer timed, including any that do not go through a "
                "proper synchroniser and any that need a bounded delay (e.g. gray-coded FIFO pointers).",
                "Use set_clock_groups for genuinely asynchronous domains, and bound required crossings with "
                "set_max_delay. Keep a written justification next to the constraint.",
                fp.raw))

    for fp in model.false_paths:
        a = model.clock_names(fp.from_)
        b = model.clock_names(fp.to)
        if not (a and b) or fp.through:
            continue
        missing = [
            (x, y) for x in a for y in b
            if model.root_of(x) != model.root_of(y)
            and (y, x) not in directed
            and frozenset((x, y)) not in group_covered
        ]
        if missing:
            out.append(Finding(
                "SDC002", "warn", fp.line,
                f"False path covers one direction only: {_pairs_text(missing)}",
                "Crossings between two asynchronous domains normally exist in both directions. The reverse "
                "direction stays timed against an unrelated clock edge, which is usually unintended.",
                "If the crossing really is one-way, ignore this. Otherwise use set_clock_groups -asynchronous "
                "to cover both directions explicitly.",
                fp.raw))

    # SDC003 / SDC004: what the false path actually selects ------------------
    for fp in model.false_paths:
        wild = [(k, n) for ep in (fp.from_, fp.to) for k, n in zip(ep.kinds, ep.names) if n == "*"]
        bare = [k for k, n in wild if k == "unknown"]
        scoped = sorted({k for k, n in wild if k != "unknown"})
        if bare:
            out.append(Finding(
                "SDC004", "error", fp.line,
                "False path uses a bare '*' wildcard on -from/-to",
                "A bare wildcard selects every start or end point in the design. OpenSTA removed all "
                "register-to-register paths and gave no warning for '-to *'.",
                "Name the specific ports, pins or clocks.",
                fp.raw))
        elif scoped:
            out.append(Finding(
                "SDC004", "warn", fp.line,
                f"False path selects every {'/'.join(scoped)} with a '*' pattern",
                "Every object of that kind becomes an exempt start or end point. Broad, rarely intended, and "
                "OpenSTA reports nothing about it.",
                "Name the specific objects, or add a filter.",
                fp.raw))
        hits = []
        for label, ep in (("-from", fp.from_), ("-through", None), ("-to", fp.to)):
            eps = [e for e in fp.through] if ep is None else [ep]
            for e in eps:
                for kind, name in zip(e.kinds, e.names):
                    if kind != "clock" and _RESET_RE.search(name):
                        hits.append(f"{label} {name}")
        if hits:
            out.append(Finding(
                "SDC003", "warn", fp.line,
                f"False path touches a reset-like object: {', '.join(hits[:4])}",
                "Reset de-assertion must still meet recovery/removal at every flop. False-pathing a reset "
                "hides metastability on reset release, which silicon will not forgive.",
                "Synchronise reset release per domain and time it. Only exempt a reset that is provably static "
                "(for example a test-mode strap) and say so in a comment.",
                fp.raw))

    # SDC005: a second clock on the same source silently replaces the first -----
    for new, old in model.overwrites:
        out.append(Finding(
            "SDC005", "error", new.line,
            f"Clock '{new.name}' replaces clock '{old.name}' on the same source (no -add)",
            "Without -add, defining a clock on an existing clock source removes the earlier clock. Everything "
            "constrained against it is silently dropped, with no error from most tools.",
            "Add -add (and -name) if both clocks are meant to exist on that source, or remove the duplicate.",
            f"line {old.line} defined '{old.name}', line {new.line} redefined the source"))

    # SDC006 / SDC007 / SDC009: set_clock_groups ----------------------------
    for cg in model.groups:
        resolved, unknown = [], []
        for g in cg.groups:
            matched, unmatched = model.expand(g)
            resolved.append(matched)
            unknown.extend(unmatched)
        if unknown:
            out.append(Finding(
                "SDC009", "warn", cg.line,
                f"set_clock_groups names undefined clock(s): {', '.join(unknown[:4])}",
                "OpenSTA warns (STA-0351) but still applies the command. The empty group is dropped and a "
                "lone remaining group makes its clock asynchronous to every other clock, so the effect is "
                "wider than the typo suggests.",
                "Check the clock name, and that the clock is defined before this command.",
                cg.raw))
        if len(cg.groups) == 1:
            out.append(Finding(
                "SDC011", "warn", cg.line,
                f"set_clock_groups -{cg.mode} has only one -group",
                "With a single group the tool treats that group's clocks as unrelated to every other clock "
                "in the design (OpenSTA: all paths between them and any other clock disappeared, for "
                "-asynchronous and -logically_exclusive alike, with no warning). That is rarely what a "
                "missing second -group meant.",
                "Add the other -group, or list the clocks you really intend to separate.",
                cg.raw))
        sync, nested = [], []
        for i in range(len(resolved)):
            for j in range(i + 1, len(resolved)):
                for x in resolved[i]:
                    for y in resolved[j]:
                        if model.root_of(x) == model.root_of(y):
                            sync.append((x, y))
                        if y in model.chain(x) or x in model.chain(y):
                            nested.append((x, y))
        if cg.mode == "asynchronous" and sync:
            out.append(Finding(
                "SDC006", "error", cg.line,
                f"Related (same-source) clocks declared asynchronous: {_pairs_text(sync)}",
                "Clocks derived from one source have a fixed phase relationship. Declaring them asynchronous "
                "deletes all setup and hold checks between them, so a real hold violation passes.",
                "Remove them from separate groups. Only genuinely independent sources (separate oscillators) "
                "belong in different -asynchronous groups.",
                cg.raw))
        elif cg.mode != "asynchronous" and nested:
            out.append(Finding(
                "SDC007", "error", cg.line,
                f"A clock and its own generated clock declared exclusive: {_pairs_text(nested)}",
                "A clock and the clock divided/derived from it are active together, so they cannot be "
                "mutually exclusive.",
                "Exclusive groups are for alternative sources, such as the inputs of a clock mux.",
                cg.raw))
        if cg.mode == "physically_exclusive" and not nested:
            out.append(Finding(
                "SDC007", "warn", cg.line,
                "-physically_exclusive removes these clocks' paths and, by definition, their crosstalk",
                "OpenSTA times it exactly like -logically_exclusive (verified). Physically exclusive clocks are "
                "defined as never on the die together, so tools with signal-integrity analysis also drop "
                "crosstalk between them (not verifiable in OpenSTA).",
                "Use -logically_exclusive unless the clocks genuinely can never coexist.",
                cg.raw))

    # SDC008: multicycle setup without a matching hold --------------------
    def key(mc):
        return (mc.from_.names, mc.to.names, tuple(t.names for t in mc.through))

    holds = {key(mc) for mc in model.multicycles if mc.kind == "hold"}
    setups = {key(mc) for mc in model.multicycles if mc.kind == "setup"}
    for mc in model.multicycles:
        if mc.kind == "setup" and mc.value and mc.value > 1 and key(mc) not in holds:
            out.append(Finding(
                "SDC008", "warn", mc.line,
                f"Multicycle setup {mc.value} has no matching -hold {mc.value - 1} for the same path",
                "Moving the setup check out N cycles also moves the default hold check out with it, so the "
                "tool demands the data stay stable for N-1 extra cycles. In our OpenSTA experiment this "
                "produced a fake -9.6 ns hold violation on a path with +0.38 ns real slack, which tempts "
                "people into waiving hold and losing the genuine cycle-0 check.",
                f"set_multicycle_path {mc.value - 1} -hold <same -from/-to/-through as above>",
                mc.raw))
        elif mc.kind == "hold" and key(mc) not in setups:
            out.append(Finding(
                "SDC008", "info", mc.line,
                "Multicycle -hold with no multicycle setup on the same path",
                "A hold multicycle normally accompanies a setup multicycle on the same path.",
                "Check that the matching set_multicycle_path -setup exists.",
                mc.raw))

    # SDC010: coverage note -----------------------------------------------
    for clk in model.clocks.values():
        if clk.kind == "generated" and clk.master is None:
            out.append(Finding(
                "SDC010", "info", clk.line,
                f"Could not resolve the master clock of generated clock '{clk.name}'",
                "Without a master, clock-relationship rules (SDC001, SDC006, SDC007) cannot judge this clock, "
                "so it was treated as an independent root.",
                "Pass -master_clock, or make -source match the master clock's source object.",
                ""))

    out.sort(key=lambda f: (-SEVERITY_ORDER[f.severity], f.line, f.rule))
    return out
