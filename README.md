# sicheck

Deterministic pre-signoff checks for silicon design collateral. Version 0.1 audits **SDC** files for constraints
that STA tools accept silently but that hide real timing problems.

No AI is involved in any verdict: same input, same findings. No runtime dependencies (Python 3.10+).

## Run it

```powershell
$env:PYTHONPATH = "src"
python -m sicheck sdc path\to\design.sdc            # human-readable
python -m sicheck sdc a.sdc b.sdc --json            # machine-readable, with sha256 provenance
python -m sicheck sdc design.sdc --fail-on warn     # exit 1 on warnings too (CI)

# Do the Liberty, LEF and gate-level Verilog agree on cells and pins?
python -m sicheck pins --lib x.lib --lef x.lef --netlist design.v

# Benchmark an AI on 30 verified cases (see benchmark/README.md)
python -m sicheck bench export benchmark\export

# Harder v2: no menu, real-size netlists (see benchmark_v2/README.md)
python -m sicheck bench2 export benchmark_v2\export
python -m sicheck bench score answers.json --label "model name"
```

Every report starts with the input's sha256 and a **coverage** line (commands evaluated, rule-checked,
dynamic Tcl skipped, evaluation errors) so a clean result is never mistaken for full coverage.

## Test it

```powershell
python -m unittest discover -s tests -v
```

* `tests/corpus/*.sdc`: one small file per rule. The first line (`# expect: SDC006`) is the contract.
* `tests/corpus/real/`: SDC files from a real OpenROAD-flow-scripts Ibex / sky130hd run. Must stay free of errors.
* `tests/pins/`: miniature good and bad Liberty/LEF/Verilog sets, one per pin rule.
* Optional real-data tests (large files, skipped by default): set `SICHECK_REAL_PINS` to a folder holding the
  sky130hd `.lib`, `.lef` and the Ibex `1_2_yosys.v`.
* `experiments/opensta/`: reproducible OpenSTA experiments (run in WSL) that check each claim before it
  becomes a rule. Results: `docs/OPENSTA_VERIFICATION.md`.

## Layout

| Path | Purpose |
|---|---|
| `src/sicheck/tclish.py` | Tcl-subset reader (variables, `expr`, `get_*`), never executes dynamic Tcl |
| `src/sicheck/sdc.py` | Clocks, generated-clock masters, groups, false paths, multicycles |
| `src/sicheck/rules.py` | The rules (see `docs/RULES.md`) |
| `src/sicheck/libparse.py` | Pin facts from Liberty and LEF (names, directions, power pins) |
| `src/sicheck/vparse.py` | Structural-Verilog reader: modules, ports, instances, named connections |
| `src/sicheck/pins.py` | Pin-consistency rules PIN001-PIN015 |
| `src/sicheck/bench.py` | AI benchmark harness: prompts, answer parsing, scoring, baselines |
| `src/sicheck/bench2.py` | Benchmark v2 harness: no menu, location scoring, scale cases |
| `benchmark_v2/` | 30 open-world cases + 8 real-Ibex slices (80-800 instances) with injected bugs; key checked against sicheck |
| `benchmark/` | 30 cases with a verified answer key (`build.py` generates them and checks them against sicheck) |
| `src/sicheck/core.py` | Analysis entry point and report provenance |
| `src/sicheck/cli.py` | Command line |

## Roadmap

1. ~~Verify the rules against OpenSTA~~ done 2026-11-27 (see `docs/OPENSTA_VERIFICATION.md`). Open: SDC007 crosstalk needs an SI-capable tool.
2. Netlist-aware SDC checks (divide ratio vs RTL, unconstrained endpoints) using Yosys JSON or OpenSTA output.
3. ~~`.lib` / `.lef` / `.v` pin-consistency checker~~ v1 done (`sicheck pins`). Next: net connectivity (driver and direction checks).
4. Provenance runner around ORFS (tool versions, seeds, input and output hashes per run).
5. AI layer: benchmarks done (v1 saturated at 100% by one model; v2 harder: one model scored 92% exact, 8 of 8 on real-netlist slices up to 800 instances, 88% recall open-world; see `results/`); next a tutor mode (`sicheck explain`) and an AI-proposes / tools-verify loop.
6. Address-map overlap (PeakRDL), CDC listing (pyslang), UPF isolation.

## Principles

* AI proposes, deterministic checks decide. Nothing here generates or loosens a constraint.
* Never claim coverage you do not have. Unsupported constructs are reported, not skipped quietly.
* Every rule is justified by a test against a real tool before it ships.

## Licence

The code is MIT licensed (`LICENSE`). The Ibex and SKY130 derived test data is Apache 2.0;
`NOTICE` lists what came from where.
