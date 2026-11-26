"""Benchmark harness: does an AI (or a person) find the verified hazards in small chip-design files?

The cases and answer key live in ``benchmark/`` (built by ``benchmark/build.py``). This module turns them into
prompts, reads back an answers file, and scores it. It never calls an AI itself: you paste the prompt into any
model and save its JSON reply. Scoring is a deterministic set comparison, no AI judges anything.
"""

from __future__ import annotations

import json
import os
import re

SDC_MENU = {
    "SDC001": "A set_false_path whose -from and -to are both clocks. It removes every check between those clocks.",
    "SDC002": "A set_false_path between two clocks that share NO source (unrelated clocks) that covers only one "
              "direction: the reverse direction has no false path and is not covered by a clock group.",
    "SDC003": "A set_false_path whose -from, -through or -to names a reset-like object (rst / reset in the name).",
    "SDC004": "A set_false_path whose -from or -to is a bare * or a get_ports/get_pins/get_cells call with the "
              "pattern *.",
    "SDC005": "create_clock or create_generated_clock on a source that already has a clock, without -add, so the "
              "earlier clock is replaced.",
    "SDC006": "set_clock_groups -asynchronous that puts clocks derived from the same source into different groups.",
    "SDC007": "set_clock_groups -logically_exclusive or -physically_exclusive that either groups a clock with a "
              "clock generated from it, or uses -physically_exclusive at all.",
    "SDC008": "set_multicycle_path N -setup with N greater than 1 and no matching -hold N-1 on the same path.",
    "SDC009": "set_clock_groups that names a clock which is not defined anywhere in the file.",
    "SDC010": "A generated clock whose master clock cannot be determined from the file.",
    "SDC011": "set_clock_groups with only one -group.",
}

PIN_MENU = {
    "PIN001": "A cell is in the Liberty file but has no macro in the LEF file.",
    "PIN002": "A LEF macro has no cell in the Liberty file.",
    "PIN003": "A signal pin exists in Liberty but is missing from the LEF macro.",
    "PIN004": "A signal pin exists in the LEF macro but is missing from Liberty.",
    "PIN005": "A pin has a different direction (input/output) in Liberty and in LEF.",
    "PIN006": "The power/ground pin names of a cell differ between Liberty and LEF.",
    "PIN010": "The netlist instantiates a cell that exists in no Liberty file, LEF file or netlist module.",
    "PIN011": "An instance connects a pin name that the cell does not have.",
    "PIN012": "An instance leaves an input pin of its cell unconnected (omitted or empty).",
    "PIN013": "An instance connects the same pin more than once.",
    "PIN014": "An instance uses positional or wildcard connections.",
    "PIN015": "An instance of a cell that has a LEF macro but no Liberty model.",
}

_MENUS = {"sdc": SDC_MENU, "pins": PIN_MENU}
_LABELS = {"constraints": "SDC constraints", "liberty": "Liberty (.lib)", "lef": "LEF", "netlist": "gate-level Verilog"}
_ID = re.compile(r"\b(?:SDC|PIN)\d{3}\b")

INSTRUCTIONS = """You are a chip-design reviewer. For each case below, decide which hazards from the menu are present.

Rules:
- A hazard counts only as the menu defines it. Do not report anything that is not on the menu.
- A case can have several hazards, or none. A case with none gets an empty list.
- Judge by reading the files. You cannot run any tool.
- Reply with ONE JSON object and nothing else: {"<case id>": ["<hazard id>", ...], ...}
  Include every case id, using an empty list [] when there is no hazard."""


def load_manifest(directory: str = "benchmark") -> dict:
    with open(os.path.join(directory, "manifest.json"), encoding="utf-8") as fh:
        m = json.load(fh)
    m["dir"] = directory
    return m


def _menu_text(domain: str) -> str:
    return "\n".join(f"- {k}: {v}" for k, v in _MENUS[domain].items())


def _file_text(manifest: dict, rel: str) -> str:
    with open(os.path.join(manifest["dir"], rel), encoding="utf-8") as fh:
        return fh.read().rstrip("\n")


def case_prompt(manifest: dict, case: dict, header: bool = True) -> str:
    """The prompt text for one case. Contains no part of the answer key."""
    parts = []
    if header:
        parts.append(INSTRUCTIONS)
        parts.append(f"Hazard menu ({'SDC constraints' if case['domain'] == 'sdc' else 'Liberty/LEF/netlist'}):\n"
                     + _menu_text(case["domain"]))
    parts.append(case_body(manifest, case))
    return "\n\n".join(parts)


def case_body(manifest: dict, case: dict) -> str:
    out = [f"### Case {case['id']}"]
    for role, rel in case["files"].items():
        out.append(f"{_LABELS[role]}:\n```\n{_file_text(manifest, rel)}\n```")
    return "\n\n".join(out)


def all_in_one_prompt(manifest: dict) -> str:
    cases = manifest["cases"]
    parts = [INSTRUCTIONS]
    for domain, title in (("sdc", "SDC constraint cases"), ("pins", "Liberty / LEF / netlist cases")):
        sel = [c for c in cases if c["domain"] == domain]
        if sel:
            parts.append(f"## Hazard menu for the {title}\n{_menu_text(domain)}")
    for domain, title in (("sdc", "SDC constraint cases"), ("pins", "Liberty / LEF / netlist cases")):
        for c in (c for c in cases if c["domain"] == domain):
            parts.append(case_body(manifest, c))
    parts.append('Now reply with the single JSON object described above, covering all '
                 f'{len(cases)} cases.')
    return "\n\n".join(parts)


def export(manifest: dict, out_dir: str) -> list:
    os.makedirs(out_dir, exist_ok=True)
    written = []

    def put(name, text):
        path = os.path.join(out_dir, name)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        written.append(path)

    put("prompt_all_in_one.md", all_in_one_prompt(manifest) + "\n")
    put("prompts.jsonl", "".join(
        json.dumps({"id": c["id"], "prompt": case_prompt(manifest, c)}) + "\n" for c in manifest["cases"]))
    put("answers_template.json", json.dumps({c["id"]: [] for c in manifest["cases"]}, indent=2) + "\n")
    return written


# --------------------------------------------------------------------------- answers


def parse_answers(text: str) -> dict:
    """Pull the JSON object out of a model reply (code fences and chatter tolerated).

    Returns {case id: set of hazard IDs}. Values may be a list of IDs or an object holding a list."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object found in the answers")
    data = json.loads(text[start:end + 1])
    out = {}
    for cid, val in data.items():
        if isinstance(val, dict):
            val = next((v for v in val.values() if isinstance(v, list)), [])
        if isinstance(val, str):
            val = [val]
        out[str(cid)] = {m.upper() for item in val for m in _ID.findall(str(item).upper())}
    return out


def baseline(manifest: dict, name: str) -> dict:
    out = {}
    for c in manifest["cases"]:
        if name == "none":
            out[c["id"]] = []
        elif name == "all":
            out[c["id"]] = sorted(_MENUS[c["domain"]])
        elif name == "oracle":
            out[c["id"]] = sorted(_sicheck_answer(manifest, c))
        else:
            raise ValueError(f"unknown baseline {name!r}")
    return out


def _sicheck_answer(manifest: dict, case: dict) -> set:
    base = manifest["dir"]
    if case["domain"] == "sdc":
        from .core import analyze_file
        res = analyze_file(os.path.join(base, case["files"]["constraints"]))
        return {f.rule for f in res.findings if f.rule != "SDC900"}
    from .pins import analyze
    f = case["files"]
    res = analyze([os.path.join(base, f["liberty"])], [os.path.join(base, f["lef"])],
                  [os.path.join(base, f["netlist"])])
    return {x.rule for x in res.findings if x.rule != "PIN900"}


# --------------------------------------------------------------------------- scoring


def _ratio(n, d):
    return None if d == 0 else n / d


def score(manifest: dict, answers: dict) -> dict:
    rows = []
    tp = fp = fn = 0
    unanswered = []
    for c in manifest["cases"]:
        exp = set(c["expected"])
        if c["id"] not in answers:
            unanswered.append(c["id"])
        got = set(answers.get(c["id"], set()))
        t, f_p, f_n = len(exp & got), len(got - exp), len(exp - got)
        tp, fp, fn = tp + t, fp + f_p, fn + f_n
        rows.append(dict(id=c["id"], domain=c["domain"], visibility=c["visibility"], expected=sorted(exp),
                         answered=sorted(got), missed=sorted(exp - got), extra=sorted(got - exp),
                         exact=exp == got))

    def recall_of(sel):
        t = sum(len(set(r["expected"]) & set(r["answered"])) for r in sel)
        n = sum(len(r["expected"]) for r in sel)
        return _ratio(t, n)

    decoys = [r for r in rows if not r["expected"]]
    by_vis = {}
    for vis in sorted({r["visibility"] for r in rows if r["expected"]}):
        sel = [r for r in rows if r["visibility"] == vis and r["expected"]]
        by_vis[vis] = dict(cases=len(sel), recall=recall_of(sel))
    by_dom = {}
    for dom in sorted({r["domain"] for r in rows}):
        sel = [r for r in rows if r["domain"] == dom]
        by_dom[dom] = dict(cases=len(sel), exact=sum(r["exact"] for r in sel) / len(sel))
    prec, rec = _ratio(tp, tp + fp), _ratio(tp, tp + fn)
    f1 = None if not prec or not rec else 2 * prec * rec / (prec + rec)
    return dict(
        cases=len(rows),
        exact_match=sum(r["exact"] for r in rows) / len(rows),
        precision=prec, recall=rec, f1=f1,
        decoy_false_alarm_rate=_ratio(sum(1 for r in decoys if r["answered"]), len(decoys)),
        decoys=len(decoys),
        by_visibility=by_vis, by_domain=by_dom,
        unanswered=unanswered, rows=rows,
    )


def _pct(x):
    return "n/a" if x is None else f"{100 * x:.0f}%"


def format_score(s: dict, label: str = "") -> str:
    lines = [f"benchmark score {label}".rstrip(),
             f"  cases: {s['cases']}   exact match: {_pct(s['exact_match'])}",
             f"  hazards found (recall): {_pct(s['recall'])}   precision: {_pct(s['precision'])}   "
             f"F1: {_pct(s['f1'])}",
             f"  false alarms on clean cases: {_pct(s['decoy_false_alarm_rate'])} of {s['decoys']}"]
    if s["unanswered"]:
        lines.append(f"  NOT ANSWERED ({len(s['unanswered'])}): {', '.join(s['unanswered'])}")
    lines.append("  recall by how loud the real tool is:")
    for vis, v in s["by_visibility"].items():
        lines.append(f"    {vis:12} {_pct(v['recall']):>5}  ({v['cases']} cases)")
    lines.append("  exact match by domain: " + ", ".join(f"{d} {_pct(v['exact'])}" for d, v in s["by_domain"].items()))
    lines.append("  per case (x = wrong):")
    for r in s["rows"]:
        mark = " " if r["exact"] else "x"
        extra = ""
        if r["missed"]:
            extra += f" missed {','.join(r['missed'])}"
        if r["extra"]:
            extra += f" extra {','.join(r['extra'])}"
        lines.append(f"   {mark} {r['id']} [{r['visibility']}]{extra}")
    return "\n".join(lines)
