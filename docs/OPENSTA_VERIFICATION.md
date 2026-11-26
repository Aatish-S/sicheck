# OpenSTA verification of the "silent pass" claims

Gemini's round-2 SDC catalogue said certain risky constructs are accepted by OpenSTA with no warning.
That is the whole reason a separate checker is worth building, so we tested it instead of trusting it.

* Tool: the `openroad` binary from the local ORFS install (OpenSTA is built in), Sky130 HD tt_025C_1v80.
* Reproduce: `wsl -d orfs`, `cd experiments/opensta`, `bash run.sh`. Outputs land in `out/<case>.txt`.
* Designs: `t_async.v` (two unrelated clocks), `t_sync.v` (clk_a and a flop-divided clock), `t_same.v` (one clock).
* Date: 2026-11-26. Single run per case; the numbers below are copied from `out/`.

| Case | Construct | What OpenSTA did | Verdict on Gemini's claim |
|---|---|---|---|
| async_base | none | setup slack +0.55 ns, hold +0.38 ns, `check_setup` silent | baseline |
| async_false_path | `set_false_path -from clk_a -to clk_b` | `No paths found.` (setup and hold). `check_setup -verbose` prints nothing about it | **Confirmed silent** (SDC001) |
| sync_base | clk_a and its /2 clock, no exceptions | setup +9.55 ns, hold +0.38 ns | baseline |
| sync_async_groups | `set_clock_groups -asynchronous` between clk_a and its own divided clock | `No paths found.` Only an unrelated port warning from `check_setup` | **Confirmed silent** (SDC006) |
| sync_false_path | false path from clk_a to its divided clock | `No paths found.` | **Confirmed silent** (SDC001, error variant) |
| async_overwrite | second `create_clock -name clk_x` on the same port, no `-add` | `all_clocks` afterwards lists `clk_b`, `clk_x`: **clk_a is gone**. No warning when it happened. Later `check_setup` reports `d` missing input delay and `ra/D` unconstrained, which is a downstream symptom, not an explanation | **Confirmed silent at the point of the mistake** (SDC005); only visible if you run `check_setup` and work backwards |
| mcp_base | none | setup +9.55 ns, hold +0.38 ns | baseline |
| mcp_setup2 | `set_multicycle_path 2 -setup` only | setup +19.55 ns, **hold -9.62 ns VIOLATED** | **Gemini was wrong.** Not silent: a loud false hold violation (SDC008) |
| mcp_setup2_hold1 | setup 2 plus `-hold 1` | setup +19.55 ns, hold +0.38 ns | correct form |

## Consequences

* SDC001, SDC005 and SDC006 are real gaps: OpenSTA will not tell you.
* SDC008 is still useful (it explains the cause and the fix), but its message must say "fake violation", not "hidden".
* Not tested yet: SDC003 (reset false path), SDC004 (bare wildcard), SDC007 (physically exclusive and crosstalk). SDC007's crosstalk claim needs an SI-enabled run.
* Not tested at all: Gemini's catalogue row #15 (wrong divide ratio vs RTL). It needs a netlist-aware check, planned for a later version.
