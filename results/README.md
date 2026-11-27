# Recorded benchmark runs

Raw answer files from real model runs, kept so the scores can be reproduced. The answer key lives in
`benchmark/` and `benchmark_v2/`; these files are only what the model replied.

## Gemini ("Gemini 4 Carbon (High)", thinking mode)

Each prompt was run in its own fresh session by the user's orchestrator. Session transcripts were audited
afterwards: every session has 3 log entries, the only tool call is `finish`, no cached context, no shell or
file tools. The model's reasoning is truncated in the logs, so how it worked is not visible, only that it
used no tools. Run isolation is therefore verified from transcripts, not enforced by this repo.

| Folder | What | Result |
|---|---|---|
| `gemini/v1/run1..3.json` | benchmark v1, 30 cases, three runs | 100% exact all three, identical answers (v1 is saturated) |
| `gemini/v2_run1/` | benchmark v2, 10 prompts, run 1 | 92% exact, 94% recall, 96% precision |
| `gemini/v2_run2/` | benchmark v2, same prompts, run 2 | identical to run 1, all 10 files |

v2 detail: track T (real netlist, 80 to 800 instances) 8 of 8 exact, no false alarms on the 3 clean cases.
Track O (open world) 90% exact, 88% recall, 1 of 7 clean cases flagged.

The three track O differences are the same in both runs, so they are systematic:
`os02` (one-way false path between unrelated clocks, missed), `os15` (single `-group` with only two clocks,
missed), `os19` (correct multicycle 2 / hold 1, flagged). They are arguable intent calls. The keys were not
changed to fit the result.

An 800-instance slice cost about 115k input and 90 to 110k output tokens and 15 to 18 minutes. The full Ibex
netlist (about 13,500 instances) would be roughly 15 times larger, beyond reading by eye.

Reproduce:

```powershell
$env:PYTHONPATH = "src"
$f = @(Get-ChildItem results\gemini\v2_run1\*.json | ForEach-Object { $_.FullName })
python -m sicheck bench2 score @f --label gemini
```
