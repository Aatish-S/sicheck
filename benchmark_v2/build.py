"""Build benchmark v2 (see README.md in this folder).

Run from the repo root:   python benchmark_v2/build.py <folder holding the real sky130hd files>
The folder must contain  sky130_fd_sc_hd__tt_025C_1v80.lib, sky130_fd_sc_hd_merged.lef, 1_2_yosys.v
(the ORFS sky130hd + Ibex run described in docs/OPENSTA_VERIFICATION.md). The generated cases are committed, so
only people who want to regenerate or extend the benchmark need those files.

Two tracks
  O  open world   the 30 v1 cases again, but the model gets NO hazard menu and must point at where the problem is
                  (SDC: line numbers; pins: instance or cell names). Scored by location.
  T  scale        real Ibex gate-level netlist slices (80 to 800 instances) with a Liberty and LEF reduced to the
                  cells the slice uses. Bugs are injected by a seeded script, then sicheck must find exactly the
                  injected set. The model gets a plain-words task, no rule IDs. Scored by subject (instance or cell).

The answer key for track T comes from the injection script. The build then runs sicheck and refuses to write
anything unless sicheck's per-object findings equal the key, so the key and the tool cannot drift apart.
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from sicheck.libparse import scan_lef, scan_liberty  # noqa: E402
from sicheck.pins import analyze  # noqa: E402

LIB_NAME = "sky130_fd_sc_hd__tt_025C_1v80.lib"
LEF_NAME = "sky130_fd_sc_hd_merged.lef"
NET_NAME = "1_2_yosys.v"

# id, number of instances in the slice, injected bugs (kind -> count), seed. Kinds are defined in inject().
SCALE = [
    ("t01", 80, {}, 11),
    ("t02", 80, {"rename_input": 1, "omit_input": 1, "dup_pin": 1}, 12),
    ("t03", 300, {}, 13),
    ("t04", 300, {"rename_input": 1, "rename_output": 1, "omit_input": 1, "dup_pin": 1, "unknown_cell": 1}, 14),
    ("t05", 300, {"lef_dir": 2, "lef_missing_pin": 1, "lef_extra_pin": 1}, 15),
    ("t06", 800, {"rename_input": 2, "omit_input": 2, "dup_pin": 1, "unknown_cell": 1}, 16),
    ("t07", 800, {}, 17),
    ("t08", 800, {"rename_input": 1, "omit_input": 1, "unknown_cell": 1, "lef_dir": 1, "lef_missing_pin": 1,
                  "lef_extra_pin": 1}, 18),
]

# --------------------------------------------------------------------------- slicing the real netlist

_INST = re.compile(r"^  (sky130_fd_sc_hd__\w+) (\S+) \(\n(?:    \..*\n)+?  \);\n", re.M)


def real_instances(net_text: str) -> list:
    """Every library-cell instance of module ibex_core, as (cell, name, text)."""
    start = net_text.index("module ibex_core(")
    body = net_text[start:]
    return [(m.group(1), m.group(2), m.group(0)) for m in _INST.finditer(body)]


def slice_instances(insts: list, n: int, rng: random.Random) -> list:
    """A contiguous run of n instances, so neighbouring cells look like real logic."""
    start = rng.randrange(0, len(insts) - n)
    return insts[start:start + n]


# --------------------------------------------------------------------------- reduced Liberty / LEF


def _pg_type(name: str) -> str:
    return {"VPWR": "primary_power", "VGND": "primary_ground", "VPB": "backup_power", "VNB": "backup_ground"}.get(
        name, "primary_power")


def lib_text(cells: dict) -> str:
    """Liberty reduced to pin declarations of the given {name: LibCell}. Timing and power tables are dropped."""
    out = ['library ("sky130_fd_sc_hd__tt_025C_1v80__pins_only") {\n']
    for name in sorted(cells):
        c = cells[name]
        out.append(f'  cell ("{name}") {{\n')
        for p in c.pins.values():
            if p.power:
                out.append(f'    pg_pin ("{p.name}") {{ pg_type : "{_pg_type(p.name)}"; }}\n')
        for p in c.pins.values():
            if not p.power:
                out.append(f'    pin ("{p.name}") {{ direction : "{p.direction}"; }}\n')
        out.append("  }\n")
    out.append("}\n")
    return "".join(out)


def lef_text(macros: dict) -> str:
    """LEF reduced to MACRO / PIN / DIRECTION / USE of the given {name: LefMacro}. Geometry is dropped."""
    out = ["VERSION 5.7 ;\n"]
    for name in sorted(macros):
        m = macros[name]
        out.append(f"MACRO {name}\n  CLASS CORE ;\n")
        for p in m.pins.values():
            out.append(f"  PIN {p.name}\n    DIRECTION {p.direction.upper()} ;\n    USE {p.use} ;\n  END {p.name}\n")
        out.append(f"END {name}\n")
    out.append("END LIBRARY\n")
    return "".join(out)


# --------------------------------------------------------------------------- bug injection


def _pins_of(inst_text: str) -> list:
    return re.findall(r"^    \.(\S+?)\(", inst_text, re.M)


def inject(kind: str, insts: list, lib: dict, lef: dict, rng: random.Random, taken: set) -> tuple:
    """Apply one bug. Returns (rules expected, subject). Mutates insts (list of [cell, name, text]) or lef (dict)."""
    if kind.startswith("lef_"):
        used = sorted({i[0] for i in insts})
        for _ in range(500):
            cell = rng.choice(used)
            if cell in taken or cell not in lef:
                continue
            sig = [p for p in lef[cell].pins.values() if not p.power]
            if kind == "lef_dir":
                # flip the direction of a pin that has the same direction in both files
                cands = [p for p in sig if p.direction in ("input", "output")
                         and p.name in lib[cell].pins and lib[cell].pins[p.name].direction == p.direction]
                if not cands:
                    continue
                p = rng.choice(cands)
                p.direction = "output" if p.direction == "input" else "input"
                taken.add(cell)
                return ["PIN005"], cell
            if kind == "lef_missing_pin":
                cands = [p for p in sig if p.name in lib[cell].pins]
                if len(cands) < 2:
                    continue
                p = rng.choice(cands)
                del lef[cell].pins[p.name]
                taken.add(cell)
                return ["PIN003"], cell
            if kind == "lef_extra_pin":
                from sicheck.libparse import LefPin
                lef[cell].pins["EN_TEST"] = LefPin("EN_TEST", "input", "SIGNAL", 0)
                taken.add(cell)
                return ["PIN004"], cell
        raise RuntimeError(f"could not place {kind}")

    for _ in range(2000):
        k = rng.randrange(len(insts))
        cell, name, text = insts[k]
        if name in taken:
            continue
        pins = _pins_of(text)
        lib_pins = lib[cell].pins
        ins = [p for p in pins if p in lib_pins and lib_pins[p].direction == "input"]
        outs = [p for p in pins if p in lib_pins and lib_pins[p].direction == "output"]
        if kind == "rename_input" and ins:
            p = rng.choice(ins)
            # a plausible typo, not a random string: A1 -> A11 style or lower-case
            new = p.lower() if p != p.lower() else p + "1"
            if new in lib_pins:
                continue
            insts[k][2] = text.replace(f"    .{p}(", f"    .{new}(", 1)
            taken.add(name)
            return ["PIN011", "PIN012"], name
        if kind == "rename_output" and outs:
            p = rng.choice(outs)
            new = p + "N"
            if new in lib_pins:
                continue
            insts[k][2] = text.replace(f"    .{p}(", f"    .{new}(", 1)
            taken.add(name)
            return ["PIN011"], name
        if kind == "omit_input" and len(ins) >= 2:
            p = rng.choice(ins)
            lines = text.split("\n")
            idx = next(i for i, ln in enumerate(lines) if ln.startswith(f"    .{p}("))
            del lines[idx]
            # keep the commas valid: the last remaining connection must not end with a comma
            conn = [i for i, ln in enumerate(lines) if ln.startswith("    .")]
            for i in conn[:-1]:
                if not lines[i].endswith(","):
                    lines[i] += ","
            lines[conn[-1]] = lines[conn[-1]].rstrip(",")
            insts[k][2] = "\n".join(lines)
            taken.add(name)
            return ["PIN012"], name
        if kind == "dup_pin" and ins:
            p = rng.choice(ins)
            lines = text.split("\n")
            idx = next(i for i, ln in enumerate(lines) if ln.startswith(f"    .{p}("))
            dup = lines[idx].rstrip(",")
            lines.insert(idx + 1, dup + ",")
            conn = [i for i, ln in enumerate(lines) if ln.startswith("    .")]
            lines[conn[-1]] = lines[conn[-1]].rstrip(",")
            insts[k][2] = "\n".join(lines)
            taken.add(name)
            return ["PIN013"], name
        if kind == "unknown_cell":
            m = re.match(r"(.*__\w+?)_(\d+)$", cell)
            if not m:
                continue
            for drive in ("3", "5", "7", "9", "11", "13"):
                new = f"{m.group(1)}_{drive}"
                if new not in lib and new not in lef:
                    insts[k][0] = new
                    insts[k][2] = text.replace(f"  {cell} {name} (", f"  {new} {name} (", 1)
                    taken.add(name)
                    return ["PIN010"], name
    raise RuntimeError(f"could not place {kind}")


# --------------------------------------------------------------------------- build


def build_scale(src: str, out_dir: str) -> list:
    lib_all = scan_liberty(open(os.path.join(src, LIB_NAME), encoding="utf-8").read())
    lef_all = scan_lef(open(os.path.join(src, LEF_NAME), encoding="utf-8").read())
    net_text = open(os.path.join(src, NET_NAME), encoding="utf-8").read()
    real = real_instances(net_text)
    print(f"real netlist: {len(real)} library-cell instances in ibex_core")

    cases = []
    for cid, n, bugs, seed in SCALE:
        rng = random.Random(seed)
        insts = [list(i) for i in slice_instances(real, n, rng)]
        cells_used = sorted({i[0] for i in insts})
        lib = {c: lib_all[c] for c in cells_used}
        lef = {c: lef_all[c] for c in cells_used}
        # LEF objects are mutated by the injector, so work on copies
        import copy
        lef = copy.deepcopy(lef)
        taken: set = set()
        expected = []  # (rule, subject)
        for kind, count in bugs.items():
            for _ in range(count):
                rules, subject = inject(kind, insts, lib, lef, rng, taken)
                expected += [(r, subject) for r in rules]
        header = (f"// Slice of {len(insts)} consecutive gate instances cut from a larger synthesised design.\n"
                  "// Nets used here but not declared were declared in the rest of the design; that is normal.\n")
        # lib/lef hold the original cell names only, so an injected unknown cell stays unknown
        text_net = header + f"module slice_{cid} ();\n" + "".join(i[2] for i in insts) + "endmodule\n"
        text_lib = lib_text(lib)
        text_lef = lef_text(lef)

        d = os.path.join(out_dir, "cases", cid)
        os.makedirs(d, exist_ok=True)
        for fn, t in (("cells.lib", text_lib), ("cells.lef", text_lef), ("netlist.v", text_net)):
            with open(os.path.join(d, fn), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(t)

        # verify: sicheck must find exactly the injected objects
        res = analyze([os.path.join(d, "cells.lib")], [os.path.join(d, "cells.lef")],
                      [os.path.join(d, "netlist.v")])
        got = {(x["rule"], x["subject"]) for x in res.detail}
        want = set(expected)
        # PIN002 / PIN014 / PIN015 style noise is not part of the key; nothing else may differ
        if got != want:
            raise SystemExit(f"{cid}: sicheck disagrees with the injection key\n"
                             f"  only sicheck: {sorted(got - want)}\n  only key: {sorted(want - got)}")
        subjects = sorted({s for _, s in expected})
        cases.append(dict(id=cid, track="T", domain="pins", instances=n, bugs=bugs,
                          files={"liberty": f"cases/{cid}/cells.lib", "lef": f"cases/{cid}/cells.lef",
                                 "netlist": f"cases/{cid}/netlist.v"},
                          expected=subjects, expected_rules=sorted({r for r, _ in expected}),
                          visibility="decoy" if not expected else "injected"))
        print(f"{cid}: {n} instances, {len(subjects)} injected subject(s), sicheck agrees")
    return cases


def build_open(v1_dir: str, out_dir: str) -> list:
    """Track O reuses the v1 case files; locations come from sicheck and the v1 answer key."""
    from sicheck.core import analyze_file

    with open(os.path.join(v1_dir, "manifest.json"), encoding="utf-8") as fh:
        v1 = json.load(fh)
    cases = []
    for c in v1["cases"]:
        entry = dict(id="o" + c["id"], v1_id=c["id"], track="O", domain=c["domain"],
                     visibility=c["visibility"], expected_rules=c["expected"])
        if c["domain"] == "sdc":
            rel = c["files"]["constraints"]
            src = os.path.join(v1_dir, rel)
            dst_rel = f"cases/o{c['id']}/constraints.sdc"
            os.makedirs(os.path.join(out_dir, "cases", f"o{c['id']}"), exist_ok=True)
            shutil.copyfile(src, os.path.join(out_dir, dst_rel))
            res = analyze_file(src)
            groups = {}
            for f in res.findings:
                if f.rule != "SDC900":
                    groups.setdefault(f.rule, set()).add(f.line)
            if c["visibility"] == "beyond_tool":
                # sicheck cannot see these; lines come from reading the file (the whole foreach block)
                lines = open(src, encoding="utf-8").read().split("\n")
                first = next(i for i, ln in enumerate(lines, 1) if ln.startswith("foreach"))
                last = next(i for i in range(first, len(lines) + 1) if lines[i - 1].startswith("}"))
                groups = {r: set(range(first, last + 1)) for r in c["expected"]}
            entry["files"] = {"constraints": dst_rel}
            entry["hazards"] = [{"rule": r, "lines": sorted(groups[r])} for r in sorted(c["expected"])]
            missing = set(c["expected"]) - set(groups)
            if missing:
                raise SystemExit(f"{c['id']}: no location for {missing}")
        else:
            d = os.path.join("cases", "o" + c["id"])
            os.makedirs(os.path.join(out_dir, d), exist_ok=True)
            files = {}
            for role, rel in c["files"].items():
                ext = {"liberty": "lib", "lef": "lef", "netlist": "v"}[role]
                dst = f"{d}/{'cells' if role != 'netlist' else 'netlist'}.{ext}"
                shutil.copyfile(os.path.join(v1_dir, rel), os.path.join(out_dir, dst))
                files[role] = dst
            res = analyze([os.path.join(out_dir, files["liberty"])], [os.path.join(out_dir, files["lef"])],
                          [os.path.join(out_dir, files["netlist"])])
            subj = sorted({x["subject"] for x in res.detail})
            entry["files"] = files
            entry["expected"] = subj
            if bool(subj) != bool(c["expected"]):
                raise SystemExit(f"{c['id']}: pins subjects disagree with the v1 key")
        cases.append(entry)
    return cases


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    src = sys.argv[1]
    out = HERE
    v1 = os.path.join(HERE, "..", "benchmark")
    shutil.rmtree(os.path.join(out, "cases"), ignore_errors=True)
    cases = build_open(v1, out) + build_scale(src, out)
    manifest = dict(version=2, cases=cases)
    with open(os.path.join(out, "manifest.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(manifest, fh, indent=2)
        fh.write("\n")
    digest = hashlib.sha256(open(os.path.join(out, "manifest.json"), "rb").read()).hexdigest()[:12]
    print(f"wrote {len(cases)} cases, manifest {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
