"""Glue: text -> findings, plus the provenance block every report carries."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from . import __version__
from .rules import Finding, check
from .sdc import build_model
from .tclish import Interp


@dataclass
class Result:
    path: str
    sha256: str
    size: int
    findings: list = field(default_factory=list)
    commands: int = 0  # SDC commands evaluated
    modelled: int = 0  # of which understood by a rule-relevant handler
    skipped: int = 0  # dynamic constructs not analysed
    errors: int = 0  # unparseable / unevaluable commands

    def counts(self) -> dict:
        c = {"error": 0, "warn": 0, "info": 0}
        for f in self.findings:
            c[f.severity] += 1
        return c

    def to_dict(self) -> dict:
        return {
            "tool": {"name": "sicheck", "version": __version__},
            "input": {"path": self.path, "sha256": self.sha256, "bytes": self.size},
            "coverage": {
                "commands": self.commands,
                "modelled": self.modelled,
                "skipped_constructs": self.skipped,
                "evaluation_errors": self.errors,
            },
            "summary": self.counts(),
            "findings": [f.to_dict() for f in self.findings],
        }


def analyze_bytes(data: bytes, path: str = "<memory>") -> Result:
    text = data.decode("utf-8-sig", errors="replace")  # tolerate a BOM
    interp = Interp()
    interp.run(text)
    model = build_model(interp.commands)
    findings = check(model)

    skipped = [d for d in interp.diags if d.kind == "skipped"]
    errors = [d for d in interp.diags if d.kind == "error"]
    for d in skipped:
        findings.append(Finding(
            "SDC900", "info", d.line, d.message,
            "Dynamic Tcl is not executed, so constraints produced inside it were not checked.",
            "Expand the loop/conditional (for example by running the file through write_sdc) and check that.",
            ""))
    for d in errors:
        findings.append(Finding(
            "SDC900", "warn", d.line, f"Could not evaluate: {d.message}",
            "This command was skipped, so any constraint it carried was not checked.",
            "Fix the command, or check the flattened SDC written by the tool.",
            ""))
    for line, msg in model.problems:
        findings.append(Finding(
            "SDC900", "warn", line, f"Could not model: {msg}",
            "This command was skipped, so any constraint it carried was not checked.", "", ""))

    order = {"error": 2, "warn": 1, "info": 0}
    findings.sort(key=lambda f: (-order[f.severity], f.line, f.rule))
    return Result(
        path=path,
        sha256=hashlib.sha256(data).hexdigest(),
        size=len(data),
        findings=findings,
        commands=len(interp.commands),
        modelled=model.n_modelled,
        skipped=len(skipped),
        errors=len(errors) + len(model.problems),
    )


def analyze_file(path: str) -> Result:
    with open(path, "rb") as fh:
        return analyze_bytes(fh.read(), path)
