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
| bidir_fp_one | `set_false_path -from clk_a -to clk_b` with a second crossing clk_b to clk_a | Forward: `No paths found.` Reverse still timed (setup +0.62 ns). Nothing printed by `check_setup` | **Confirmed silent**, and directional as the rule assumes (SDC002) |
| bidir_fp_both | false path in both directions | Both `No paths found.` | the fix SDC002 suggests works |
| rst_fp_from | `set_false_path -from [get_ports rst_n]` on an async-reset flop | Recovery (+9.23 ns before) and removal (+0.70 ns before) both become `No paths found.`; nothing printed | **Confirmed silent** (SDC003) |
| async_fp_star_to | `set_false_path -to *` | All paths gone, `check_setup` prints nothing | **Confirmed silent** (SDC004, bare `*`) |
| async_fp_star_from | `set_false_path -from *` | All paths gone. `check_setup` lists q, ra/D, rb/D as unconstrained endpoints, which is a symptom you must trace back | **Confirmed** (SDC004); only an indirect hint |
| async_fp_star_ports | `set_false_path -from [get_ports *]` | Warning `STA-1554` "q is not a valid start point"; reg-to-reg ra to rb is **still timed** | Narrower than bare `*`: SDC004 is now an error only for bare `*`, a warning for `get_ports *` |
| sync_logically_excl | `set_clock_groups -logically_exclusive` on clk_a and its divided clock | `No paths found.` Silent | **Confirmed silent** (SDC007, error variant) |
| sync_physically_excl | same with `-physically_exclusive` | Identical to logically exclusive: `No paths found.` | Timing behaviour identical. The crosstalk part of SDC007 **cannot be tested** in OpenSTA and stays a definition-based warning |
| async_group_unknown_getclocks / _string | `-group clk_a -group clk_nope` | `[WARNING STA-0351] clock 'clk_nope' not found.` and ra to rb is **`No paths found`** | Not silent, but the effect is wider than the typo suggests (SDC009 text corrected) |
| async_group_single | `set_clock_groups -asynchronous -group clk_a` (one group) | ra to rb `No paths found.` | **Explains the row above**: a lone group makes its clock asynchronous to every other clock |
| sync_logically_single | `set_clock_groups -logically_exclusive -group clk_a` (one group) | `No paths found.` for clk_a to its divided clock, no warning | Same effect as the asynchronous case (SDC011 covers every mode) |

## Consequences

* Silent in OpenSTA, so worth a separate check: SDC001, SDC002, SDC003, SDC004, SDC005, SDC006, SDC007 (paths).
* SDC008 is loud but misleading (fake hold violation). SDC009 is a warning, but the real effect is larger than it says.
* Untestable here: the crosstalk half of SDC007 (no signal-integrity analysis in this OpenSTA run).
* Single-group `set_clock_groups` silently removes paths in every mode tested: now rule SDC011.
* Not tested at all: Gemini's catalogue row #15 (wrong divide ratio vs RTL). It needs a netlist-aware check.

## Netlist pin mistakes (for `sicheck pins`)

Same method, small Sky130 flop netlists in `experiments/opensta/pins/` (`bash run.sh` in WSL), 2026-11-27.

| Case | Mistake | What OpenROAD did | Verdict |
|---|---|---|---|
| clean | none | links, `check_setup` silent, path to q +8.74 ns | baseline |
| badpin | `.DX(d)` instead of `.D(d)` | `[WARNING STA-0201] ... port DX not found.` Link succeeds. `check_setup` later lists `r/D` as unconstrained | **Weak**: one warning line, no explanation (PIN011) |
| unknown | cell `nope_1` | `[ERROR ORD-2013] ... LEF master ... not found.` Link fails | **Loud**: PIN010 adds little but is faster and clearer |
| floating | `.D` not connected at all | Nothing at link. `check_setup` lists `r/D` as unconstrained | **Silent** (PIN012) |
