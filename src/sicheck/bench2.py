"""Benchmark v2: no hazard menu, location-based scoring, real-size netlists.

Cases and key live in ``benchmark_v2/`` (built by ``benchmark_v2/build.py``). Like v1, this module only makes
prompts and scores answers; it never calls an AI.

Track O (open world): the v1 cases without the menu. The model points at the problem.
  SDC cases   -> answer is a list of line numbers of the offending commands
  pin cases   -> answer is a list of instance names (netlist problems) or cell names (Liberty/LEF problems)
Track T (scale): slices of a real netlist, 80-800 instances, bugs injected by script. Answer is the same
  list of instance and cell names.

A case's key is a list of *units*. A unit is one hazard (its accepted lines, or a single subject name). A unit is
found when the answer names any of its locations. Anything named that is not in some unit is a false alarm.
"""

from __future__ import annotations

import json
import os
import re

from .bench import load_manifest as _load

_RULE_ID = re.compile(r"\b(?:SDC|PIN)\d{3}\b")

INSTR_SDC = """You are a chip-design reviewer. Below is an SDC constraint file (timing constraints for static timing \
analysis). Line numbers are shown on the left; they are not part of the file.

Find the commands that would make timing analysis silently wrong or misleading: constraints that remove or \
weaken checks that should exist, constraints that do not mean what they appear to say, or constraints that \
refer to things that do not exist. Do not report style, naming, or choices that are merely unusual but correct. \
A file can have several problems or none.

Reply with ONE JSON object and nothing else: {"<case id>": [<line number>, ...]}
Give the line number of each offending command (for a loop, any line inside it). Use [] when the file is fine."""

INSTR_PINS = """You are a chip-design reviewer. Below are a Liberty file, a LEF file and a gate-level Verilog netlist \
for the same cells. Line numbers are shown on the left; they are not part of the files.

Find places where the three disagree about the cells: an instance of a cell that no file defines, an instance \
connecting a pin the cell does not have, an instance leaving an input pin unconnected, the same pin connected \
twice in one instance, or a cell whose pins or pin directions differ between the Liberty and the LEF. \
Notes: power and ground pins (VPWR, VGND, VPB, VNB) are not connected in the netlist and that is normal; Liberty \
pins whose direction is "internal" are not connectable and are not in the LEF; nets used but not declared are \
fine. Report only real disagreements. A case can have several problems or none.

Reply with ONE JSON object and nothing else: {"<case id>": ["<name>", ...]}
Name each offender: the instance name for a netlist problem, the cell name for a Liberty/LEF problem. \
Use [] when everything agrees."""

_LABELS = {"constraints": "SDC constraints", "liberty": "Liberty (.lib)", "lef": "LEF", "netlist": "gate-level Verilog"}


def load_manifest(directory: str = "benchmark_v2") -> dict:
    m = _load(directory)
    if m.get("version") != 2:
        raise ValueError(f"{directory} is not a v2 benchmark")
    return m


def _read(manifest: dict, rel: str) -> str:
    with open(os.path.join(manifest["dir"], rel), encoding="utf-8") as fh:
        return fh.read().rstrip("\n")


def _numbered(text: str) -> str:
    return "\n".join(f"{i:>5}| {ln}" for i, ln in enumerate(text.split("\n"), 1))


def case_body(manifest: dict, case: dict) -> str:
    out = [f"### Case {case['id']}"]
    for role, rel in case["files"].items():
        out.append(f"{_LABELS[role]}:\n```\n{_numbered(_read(manifest, rel))}\n```")
    return "\n\n".join(out)


def instructions(case: dict) -> str:
    return INSTR_SDC if case["domain"] == "sdc" else INSTR_PINS


def case_prompt(manifest: dict, case: dict) -> str:
    return instructions(case) + "\n\n" + case_body(manifest, case)


def export(manifest: dict, out_dir: str) -> list:
    """prompt_open_sdc.md, prompt_open_pins.md, prompt_<id>.md for each scale case, prompts.jsonl, template."""
    os.makedirs(out_dir, exist_ok=True)
    written = []

    def put(name, text):
        path = os.path.join(out_dir, name)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        written.append(path)

    cases = manifest["cases"]
    for dom, fname in (("sdc", "prompt_open_sdc.md"), ("pins", "prompt_open_pins.md")):
        sel = [c for c in cases if c["track"] == "O" and c["domain"] == dom]
        if sel:
            instr = INSTR_SDC if dom == "sdc" else INSTR_PINS
            parts = [instr] + [case_body(manifest, c) for c in sel]
            parts.append(f"Now reply with the single JSON object described above, covering all {len(sel)} cases.")
            put(fname, "\n\n".join(parts) + "\n")
    for c in (c for c in cases if c["track"] == "T"):
        put(f"prompt_{c['id']}.md", case_prompt(manifest, c) + "\n")
    put("prompts.jsonl", "".join(json.dumps({"id": c["id"], "prompt": case_prompt(manifest, c)}) + "\n"
                                  for c in cases))
    put("answers_template.json", json.dumps({c["id"]: [] for c in cases}, indent=2) + "\n")
    return written


# --------------------------------------------------------------------------- answers


def _norm_name(s) -> str:
    return str(s).strip().strip("`'\" ").lstrip("\\").strip()


def parse_answers(text: str) -> dict:
    """{case id: list of raw items}. Fences and chatter tolerated; dict items are reduced to one value."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object found in the answers")
    data = json.loads(text[start:end + 1])
    out = {}
    for cid, val in data.items():
        if isinstance(val, dict):
            val = next((v for v in val.values() if isinstance(v, list)), [])
        if not isinstance(val, list):
            val = [val]
        items = []
        for it in val:
            if isinstance(it, dict):
                it = next((it[k] for k in ("line", "instance", "cell", "name", "subject", "where") if k in it),
                          "")
            items.append(it)
        out[str(cid)] = items
    return out


def merge_answers(texts: list) -> dict:
    out: dict = {}
    for t in texts:
        out.update(parse_answers(t))
    return out


def _flagged(case: dict, items: list) -> set:
    if case["domain"] == "sdc":
        lines = set()
        for it in items:
            m = re.search(r"\d+", str(it))
            if m:
                lines.add(int(m.group()))
        return lines
    return {_norm_name(i) for i in items if _norm_name(i)}


def units(case: dict) -> list:
    """The key as a list of sets of accepted locations."""
    if case["domain"] == "sdc":
        return [set(h["lines"]) for h in case.get("hazards", [])]
    return [{_norm_name(s)} for s in case.get("expected", [])]


# --------------------------------------------------------------------------- scoring


def _ratio(n, d):
    return None if d == 0 else n / d


def score(manifest: dict, answers: dict) -> dict:
    rows = []
    for c in manifest["cases"]:
        us = units(c)
        got = _flagged(c, answers.get(c["id"], []))
        union = set().union(*us) if us else set()
        found = sum(1 for u in us if u & got)
        good, bad = got & union, got - union
        rows.append(dict(
            id=c["id"], track=c["track"], domain=c["domain"], visibility=c["visibility"],
            size=c.get("instances"), units=len(us), found=found, flagged=len(got), good=len(good),
            false_alarms=sorted(bad, key=str), answered=c["id"] in answers,
            exact=found == len(us) and not bad))

    def agg(sel):
        u, f = sum(r["units"] for r in sel), sum(r["found"] for r in sel)
        g, fl = sum(r["good"] for r in sel), sum(r["flagged"] for r in sel)
        decoys = [r for r in sel if r["units"] == 0]
        return dict(cases=len(sel), exact=_ratio(sum(r["exact"] for r in sel), len(sel)),
                    recall=_ratio(f, u), precision=_ratio(g, fl), hazards=u,
                    false_alarm_objects=sum(len(r["false_alarms"]) for r in sel),
                    decoy_false_alarm_rate=_ratio(sum(1 for r in decoys if r["flagged"]), len(decoys)),
                    decoys=len(decoys))

    by_track = {t: agg([r for r in rows if r["track"] == t]) for t in sorted({r["track"] for r in rows})}
    by_size = {}
    for r in rows:
        if r["size"]:
            by_size.setdefault(r["size"], []).append(r)
    return dict(overall=agg(rows), by_track=by_track,
                by_size={k: agg(v) for k, v in sorted(by_size.items())},
                unanswered=[r["id"] for r in rows if not r["answered"]], rows=rows)


def _pct(x):
    return "n/a" if x is None else f"{100 * x:.0f}%"


def _line(name, a):
    return (f"  {name:14} cases {a['cases']:>2}  exact {_pct(a['exact']):>4}  recall {_pct(a['recall']):>4}  "
            f"precision {_pct(a['precision']):>4}  false-alarm cases {_pct(a['decoy_false_alarm_rate']):>4} "
            f"of {a['decoys']}  stray objects {a['false_alarm_objects']}")


def format_score(s: dict, label: str = "") -> str:
    out = [f"benchmark v2 score {label}".rstrip(), _line("overall", s["overall"])]
    for t, a in s["by_track"].items():
        out.append(_line({"O": "O open-world", "T": "T scale"}.get(t, t), a))
    for size, a in s["by_size"].items():
        out.append(_line(f"T {size} inst", a))
    if s["unanswered"]:
        out.append(f"  NOT ANSWERED ({len(s['unanswered'])}): {', '.join(s['unanswered'])}")
    out.append("  per case (x = wrong):")
    for r in s["rows"]:
        if not r["answered"]:
            continue
        extra = f" found {r['found']}/{r['units']}" if r["units"] else ""
        if r["false_alarms"]:
            shown = ", ".join(str(x) for x in r["false_alarms"][:6])
            extra += f" stray {len(r['false_alarms'])}: {shown}" + (" ..." if len(r["false_alarms"]) > 6 else "")
        out.append(f"   {' ' if r['exact'] else 'x'} {r['id']} [{r['visibility']}]{extra}")
    return "\n".join(out)


# --------------------------------------------------------------------------- baselines


def _all_locations(manifest: dict, case: dict) -> list:
    base = manifest["dir"]
    if case["domain"] == "sdc":
        text = _read(manifest, case["files"]["constraints"])
        return [i for i, ln in enumerate(text.split("\n"), 1) if ln.strip()]
    from .vparse import parse_verilog
    names = set()
    for mod in parse_verilog(_read(manifest, case["files"]["netlist"])).modules.values():
        names.update(_norm_name(i.name) for i in mod.instances)
    for m in re.finditer(r'cell \("([^"]+)"\)', _read(manifest, case["files"]["liberty"])):
        names.add(m.group(1))
    return sorted(names)


def _sicheck_locations(manifest: dict, case: dict) -> list:
    base = manifest["dir"]
    if case["domain"] == "sdc":
        from .core import analyze_file
        res = analyze_file(os.path.join(base, case["files"]["constraints"]))
        return sorted({f.line for f in res.findings if f.rule != "SDC900"})
    from .pins import analyze
    f = case["files"]
    res = analyze([os.path.join(base, f["liberty"])], [os.path.join(base, f["lef"])],
                  [os.path.join(base, f["netlist"])])
    return sorted({x["subject"] for x in res.detail})


def baseline(manifest: dict, name: str) -> dict:
    out = {}
    for c in manifest["cases"]:
        if name == "none":
            out[c["id"]] = []
        elif name == "all":
            out[c["id"]] = _all_locations(manifest, c)
        elif name == "sicheck":
            out[c["id"]] = _sicheck_locations(manifest, c)
        else:
            raise ValueError(f"unknown baseline {name!r} (none, all, sicheck)")
    return out
