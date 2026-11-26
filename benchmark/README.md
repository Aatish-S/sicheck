# sicheck benchmark: can an AI find real chip-design hazards?

30 small cases. Each is an SDC constraint file, or a Liberty + LEF + gate-level Verilog set, that contains
zero or more hazards from a fixed menu. The answer key comes from the rules in `docs/RULES.md`, which were
checked against real OpenSTA / OpenROAD behaviour (`docs/OPENSTA_VERIFICATION.md`).

Why it exists: most claims that "AI understands chip design" cannot be checked. Here the question has a
verified answer, the scoring is a set comparison (no AI judges anything), and the baselines tell you what a
score is worth.

## Run it on any AI

```powershell
$env:PYTHONPATH = "src"
python -m sicheck bench export benchmark\export        # writes the prompts
```

1. Paste `benchmark\export\prompt_all_in_one.md` into the model (about 27 KB, fits one message).
2. Save its reply (JSON, code fences and chatter are fine) as `answers_<model>.json`.
3. Score it:

```powershell
python -m sicheck bench score answers_<model>.json --label "<model name>"
```

`prompts.jsonl` holds one prompt per case if you want to call a model through an API instead.
Always report the number of runs. A single run of one model is an anecdote.

## Read the score against the baselines

```powershell
python -m sicheck bench baseline none   > a.json ; python -m sicheck bench score a.json --label none
python -m sicheck bench baseline all    > a.json ; python -m sicheck bench score a.json --label all
python -m sicheck bench baseline oracle > a.json ; python -m sicheck bench score a.json --label sicheck
```

| Baseline | Exact match | Hazards found | Meaning |
|---|---|---|---|
| answer nothing | 23% | 0% | the 7 clean cases are free points, so exact match alone flatters a lazy answerer |
| answer everything | 0% | 100% (precision 8%) | finding everything means nothing without precision |
| sicheck itself | 97% | 96% | only misses the hazard hidden in a Tcl loop (s20), by design |

Metrics: **recall** (hazards found), **precision**, **false alarms on clean cases**, and recall split by how
loud the real tool is about the hazard (`silent` = OpenSTA says nothing, `weak` = one easy-to-miss line,
`loud`, `beyond_tool` = needs reading Tcl control flow). The interesting number is recall on `silent` cases:
those are the ones tools do not catch.

## What this does NOT show

* It is a small, public set. A model may have seen similar material, and the answer key is in this repo.
  Treat it as a smoke test and a teaching tool, not a leaderboard.
* The model chooses from a menu. That makes scoring deterministic but is easier than finding unknown bug
  types in open-ended review.
* "Correct" means "the hazards sicheck's verified rules define". Real designs have many other problems.
* sicheck scoring 97% against its own key is not a result. It proves the key and the tool agree
  (`tests/test_bench.py` enforces that, and the build refuses to write a manifest if they drift).
* The cases were written by the same author as the checker, so they test the hazards the author thought of.

## Extend it

Add a case in `build.py` (SDC text or a Liberty/LEF/Verilog set plus the expected hazard IDs), then:

```powershell
python benchmark\build.py     # rebuilds cases + manifest, refuses if sicheck disagrees with your key
python -m unittest discover -s tests
```

A new case is only trustworthy if the underlying rule was first confirmed in a real tool. Add that experiment
under `experiments/opensta/` before the case.
