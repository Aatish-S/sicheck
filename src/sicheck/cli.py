"""Command line: ``sicheck sdc FILE [--json] [--fail-on error|warn|info|never]``."""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .core import Result, analyze_file
from .rules import SEVERITY_ORDER


def format_text(r: Result, verbose: bool = True) -> str:
    c = r.counts()
    lines = [
        f"sicheck {__version__}   {r.path}",
        f"sha256 {r.sha256}  ({r.size} bytes)",
        f"coverage: {r.commands} commands evaluated, {r.modelled} checked by rules, "
        f"{r.skipped} dynamic constructs skipped, {r.errors} evaluation errors",
        "",
    ]
    for f in r.findings:
        lines.append(f"{f.severity.upper():5}  {f.rule}  line {f.line}: {f.message}")
        if verbose and f.snippet:
            lines.append(f"         > {f.snippet[:160]}")
        if verbose and f.why:
            lines.append(f"         why: {f.why}")
        if verbose and f.fix:
            lines.append(f"         fix: {f.fix}")
    if not r.findings:
        lines.append("No findings.")
    lines.append("")
    lines.append(f"summary: {c['error']} error(s), {c['warn']} warning(s), {c['info']} info")
    return "\n".join(lines)


def format_pins_text(r, verbose: bool = True) -> str:
    c = r.counts()
    lines = [f"sicheck {__version__}   pin consistency"]
    for i in r.inputs:
        lines.append(f"  {i['kind']:8} {i['path']}  sha256 {i['sha256']}  ({i['bytes']} bytes)")
    cov = r.coverage
    lines.append("coverage: " + ", ".join(f"{v} {k.replace('_', ' ')}" for k, v in cov.items()))
    lines.append("")
    for f in r.findings:
        lines.append(f"{f.severity.upper():5}  {f.rule}  {f.where}:{f.line}: {f.message}")
        if verbose and f.why:
            lines.append(f"         why: {f.why}")
        if verbose and f.fix:
            lines.append(f"         fix: {f.fix}")
    if not r.findings:
        lines.append("No findings.")
    lines.append("")
    lines.append(f"summary: {c['error']} error(s), {c['warn']} warning(s), {c['info']} info")
    return "\n".join(lines)


def _run_pins(args) -> int:
    from .pins import analyze

    if not (args.lib or args.lef or args.netlist):
        print("sicheck pins: give at least one of --lib, --lef, --netlist", file=sys.stderr)
        return 2
    try:
        r = analyze(args.lib, args.lef, args.netlist)
    except OSError as e:
        print(f"sicheck: cannot read input: {e}", file=sys.stderr)
        return 2
    print(json.dumps(r.to_dict(), indent=2) if args.json else format_pins_text(r, not args.brief))
    if args.fail_on == "never":
        return 0
    limit = SEVERITY_ORDER[args.fail_on]
    return 1 if any(SEVERITY_ORDER[f.severity] >= limit for f in r.findings) else 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="sicheck", description="Deterministic pre-signoff checks.")
    p.add_argument("--version", action="version", version=f"sicheck {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)
    q = sub.add_parser("pins", help="check Liberty, LEF and gate-level Verilog agree on cells and pins")
    q.add_argument("--lib", action="append", default=[], metavar="FILE", help="Liberty file (repeatable)")
    q.add_argument("--lef", action="append", default=[], metavar="FILE", help="LEF file (repeatable)")
    q.add_argument("--netlist", action="append", default=[], metavar="FILE", help="gate-level Verilog (repeatable)")
    q.add_argument("--json", action="store_true", help="machine-readable output")
    q.add_argument("--brief", action="store_true", help="one line per finding")
    q.add_argument("--fail-on", choices=["error", "warn", "info", "never"], default="error",
                   help="exit 1 if any finding is at least this severe (default: error)")
    s = sub.add_parser("sdc", help="audit one or more SDC files")
    s.add_argument("files", nargs="+")
    s.add_argument("--json", action="store_true", help="machine-readable output")
    s.add_argument("--brief", action="store_true", help="one line per finding")
    s.add_argument(
        "--fail-on", choices=["error", "warn", "info", "never"], default="error",
        help="exit 1 if any finding is at least this severe (default: error)",
    )
    args = p.parse_args(argv)
    if args.cmd == "pins":
        return _run_pins(args)

    results = []
    for path in args.files:
        try:
            results.append(analyze_file(path))
        except OSError as e:
            print(f"sicheck: cannot read {path}: {e}", file=sys.stderr)
            return 2

    if args.json:
        print(json.dumps([r.to_dict() for r in results], indent=2))
    else:
        print("\n\n".join(format_text(r, verbose=not args.brief) for r in results))

    if args.fail_on == "never":
        return 0
    limit = SEVERITY_ORDER[args.fail_on]
    bad = any(SEVERITY_ORDER[f.severity] >= limit for r in results for f in r.findings)
    return 1 if bad else 0
