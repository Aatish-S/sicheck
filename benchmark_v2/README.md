# sicheck benchmark v2: no menu, real-size files

v1 (`../benchmark`) was saturated: three runs of one strong model scored 100% on all 30 cases. The reason is in
the design. v1 hands the model the rule definitions as a menu, the files are 5 to 80 lines, and the model only
has to match text against the menu. That measures reading comprehension, not whether a model can find problems.

v2 removes the three things that made v1 easy.

| v1 property | v2 change |
|---|---|
| Hazard menu given in the prompt | **Track O**: no menu. The model says *where* the problem is (SDC line numbers, instance or cell names). Scoring is by location. |
| Tiny files | **Track T**: slices of the real Ibex gate-level netlist (80, 300 and 800 instances, up to 185 KB per prompt) with a Liberty and LEF cut down to the cells the slice uses. |
| Bugs the author thought of | Track T bugs are injected by a seeded script into real data, and clean slices of the same size are included, so a model that flags things at random is punished. |

## Tracks

**O (open world), 30 cases.** The v1 files again, same hazards, but the prompt only says "find commands that make
timing analysis silently wrong" (SDC) or "find places where Liberty, LEF and netlist disagree" (pins). Reading the
prompt tells you nothing about which hazards exist. A hazard is *found* if the answer names a line inside it; any
other line named is a false alarm. 7 cases are clean.

**T (scale), 8 cases.** Each case is a Liberty file, a LEF file and a netlist slice. Bugs are one of eight kinds:
misspelt input pin, misspelt output pin, omitted input, pin connected twice, instance of a cell that exists in no
library (a plausible wrong drive strength), LEF pin direction flipped, LEF pin missing, LEF pin with no Liberty pin.
The answer is the instance name (netlist bug) or cell name (Liberty/LEF bug).

| Case | Instances | Bugs |
|---|---|---|
| t01 | 80 | none |
| t02 | 80 | 3 |
| t03 | 300 | none |
| t04 | 300 | 5 |
| t05 | 300 | 4 (all in the LEF) |
| t06 | 800 | 6 |
| t07 | 800 | none |
| t08 | 800 | 6 (3 netlist, 3 LEF) |

The task wording does name the kinds of disagreement (a model must know what to look for), so T tests scale and
cross-referencing, not discovery of unknown bug types. Track O is the discovery test.

## Run it on any AI

```powershell
$env:PYTHONPATH = "src"
python -m sicheck bench2 export benchmark_v2\export
```

* `prompt_open_sdc.md` (10 KB) and `prompt_open_pins.md` (22 KB): paste each into a fresh chat. Track O.
* `prompt_t01.md` ... `prompt_t08.md` (23 KB to 184 KB): one chat per file, each reply is a JSON object for that case.
  The biggest are about 60k tokens. A model that cannot take that much is itself a result: record it as unanswered.
* Save every reply as its own file, then score them together:

```powershell
python -m sicheck bench2 score answers_a.json answers_b.json ... --label "<model>"
```

Cases without an answer count as wrong and are listed. `prompts.jsonl` holds one prompt per case for API runs.
Run each prompt more than once; a single run is an anecdote.

## Read the score against the baselines

```powershell
python -m sicheck bench2 baseline none    > n.json ; python -m sicheck bench2 score n.json --label none
python -m sicheck bench2 baseline all     > a.json ; python -m sicheck bench2 score a.json --label all
python -m sicheck bench2 baseline sicheck > s.json ; python -m sicheck bench2 score s.json --label sicheck
```

| Baseline | Meaning |
|---|---|
| `none` | answers nothing: 0% recall, but the 10 clean cases are free points, so exact match alone flatters it |
| `all` | names every line or every instance: 100% recall, ~1% precision |
| `sicheck` | the deterministic checker: 100% exact on track T, one miss on track O (a hazard inside a Tcl loop, by design) |

Numbers that matter: **recall**, **precision** (stray objects named), **false-alarm cases** (clean cases where the
model named anything), and how each moves with size (80 -> 800 instances).

## How the key is made

* Track T: `build.py` injects the bugs with a fixed seed, writes the files, runs sicheck, and **refuses to write
  anything unless sicheck's per-object findings equal the injection list exactly.** So the key is both what was
  injected and what the deterministic tool finds.
* Track O: lines come from sicheck's own findings (verified against OpenSTA in `docs/OPENSTA_VERIFICATION.md`);
  for the Tcl-loop case the whole `foreach` block is accepted.
* Rebuilding needs the real sky130hd Liberty and LEF and the Ibex `1_2_yosys.v` (see `build.py`). The generated
  cases are committed, so you do not need them to run the benchmark.

## What this still does NOT show

* **The Liberty and LEF are reduced.** Timing tables, power tables and geometry are removed; only cells, pins and
  directions remain. A real flow reads far larger files. The netlist lines are real, unmodified Yosys output.
* **Track T names the kinds of disagreement.** It tests scale and cross-checking, not unknown unknowns.
* **Not tested here: cross-file clock reasoning.** Tracing a generated clock through gates in the netlist to see
  whether the SDC is right needs netlist-aware SDC checks, which sicheck does not have yet, and a key verified in
  OpenSTA. Do not claim this benchmark covers it.
* Track O's cases are still the v1 cases, so a model may have met them. Scores for O from a model that also saw v1
  are not independent.
* The injected bugs are mechanical edits. Real mistakes are often subtler or come in correlated groups.
* "Found" in track O means naming a line, not explaining it. Replies are not read for reasoning.
* Clean cases are clean for the rules sicheck knows. A model that reports a real problem outside those rules is
  scored as a false alarm.
* Run isolation (no tool access, no repo access) is on whoever runs the model. The key sits in this repo.
