# SDC rules (v0.1)

All rules are deterministic. Severity: **error** = almost certainly a bug, **warn** = needs a written justification,
**info** = coverage note.

| ID | Sev | What it flags | Why it matters | OpenSTA behaviour (tested?) |
|---|---|---|---|---|
| SDC001 | error / warn | `set_false_path` between two clocks. Error if the clocks share a source (synchronous), warn otherwise | Deletes every check between the clocks, including non-synchroniser paths and bounded crossings | Silent, tested |
| SDC002 | warn | Clock-to-clock false path in one direction only (reverse missing, not covered by a clock group) | Reverse direction stays timed against an unrelated edge | Silent, tested |
| SDC003 | warn | False path touching a reset-like name (`rst`, `reset`) | Hides reset recovery/removal | Silent, tested |
| SDC004 | error / warn | Bare `*` as `-from` / `-to` of a false path (error); `get_ports *` and similar (warn) | Bare `*` removes timing for every start/end point; `get_ports *` only port-origin paths | Silent, tested |
| SDC005 | error | `create_clock` / `create_generated_clock` on an existing clock source without `-add` | Earlier clock is silently dropped | Silent at definition, tested |
| SDC006 | error | `set_clock_groups -asynchronous` separating clocks that share a source | Deletes setup and hold between synchronous clocks | Silent, tested |
| SDC007 | error / warn | Exclusive group containing a clock and its own generated clock (error); any `-physically_exclusive` (warn, also drops crosstalk analysis) | A clock and its divided clock coexist; physical exclusivity changes SI analysis | Paths: silent, tested. Crosstalk part: not testable in OpenSTA |
| SDC008 | warn / info | `set_multicycle_path N -setup` with N>1 and no `-hold N-1` on the same path | Fake hold violation, tempts people to waive hold | **Loud, not silent**, tested |
| SDC009 | warn | `set_clock_groups` naming a clock that is not defined | OpenSTA warns (STA-0351) but applies it; the surviving lone group goes async to all other clocks | Warned, effect wider, tested |
| SDC010 | info | Generated clock whose master could not be resolved | Relationship rules treat it as an independent root | n/a |
| SDC011 | warn | `set_clock_groups` with only one `-group` (any mode) | The lone group's clocks become unrelated to every other clock; a forgotten second `-group` silently removes their paths | Silent, tested (async and logically exclusive) |
| SDC900 | warn / info | Command or dynamic Tcl that could not be evaluated | Constraints in it were NOT checked. Coverage is reported on every run | n/a |

## Known limits (v0.1)

* No netlist is read, so object names are compared as written. Wildcards are matched only against clock names.
* A generated clock's master is found by matching `-source` to another clock's source object, or `-master_clock`.
* Dynamic Tcl (`foreach`, `if`, `proc`, `source`, ...) is not executed. It is reported as SDC900 so a clean report
  is never mistaken for full coverage. Check the flattened SDC (`write_sdc` output) instead.
* Not yet modelled: `set_input_delay` / `set_output_delay`, `set_clock_uncertainty`, `set_max_delay`,
  `set_case_analysis`, `set_disable_timing`, multi-mode constraints.
* Catalogue row #15 (declared divide ratio vs the real divider in RTL) needs the netlist and is planned for v0.2.

# Pin-consistency rules (`sicheck pins`)

Compares what the Liberty (`.lib`), LEF and gate-level Verilog files say about the same cells and pins.
Signal pins only for the pin-set rules; `internal` Liberty nodes (latch nodes such as `M0`) are not pins.

| ID | Sev | What it flags | Why it matters | Real-tool behaviour |
|---|---|---|---|---|
| PIN001 | error | Cell in Liberty but no LEF macro | Timing model with no physical abstract | not tested |
| PIN002 | info | LEF macro with no Liberty cell (one summary line) | Normal for fill, tap, decap. A cell that should be timed would be missed | not tested |
| PIN003 | error | Liberty signal pin missing from the LEF macro | Pin has timing but no shape to route | not tested |
| PIN004 | error | LEF signal pin missing from Liberty | Pin has shape but no timing or direction | not tested |
| PIN005 | error | Pin direction differs between Liberty and LEF | Opposite views of one pin | not tested |
| PIN006 | warn | Power/ground pin names differ | Power connection and UPF checks need matching names | not tested |
| PIN007 | error | Two Liberty files give one cell different pins | Corners must expose the same pins | not tested |
| PIN010 | error | Instance of a cell found in no Liberty, LEF or netlist module | Unknown cell | OpenROAD errors (ORD-2013): redundant but earlier and clearer |
| PIN011 | error | Instance connects a pin the cell does not have | Misspelt pin | **Only one warning line (STA-0201)**; link succeeds, the real pin ends up floating |
| PIN012 | warn | Library or module input pin not connected (missing or `.A()`) | Floating input | **Silent at link**; later only "unconstrained endpoint r/D" with no cause |
| PIN013 | error | Same pin connected twice in one instance | Only one can be right | not tested |
| PIN014 | warn | Positional or `.*` connections (pins not checked) | Names not visible, so nothing can be verified | n/a |
| PIN015 | warn | Instance of a cell with a LEF macro but no Liberty model | STA cannot time through it | not tested |
| PIN900 | info / warn | Behavioural statements not read; no library given | Coverage statement | n/a |

Verification so far: the real sky130hd Liberty + LEF and the real Ibex synthesis netlist (15,660 instances) give
no findings except one PIN002 line (13 fill/tap/decap macros). Two test mutations of that netlist (a renamed pin,
an unknown cell) are found. The two OpenROAD behaviours above are in `docs/OPENSTA_VERIFICATION.md`.

Known limits: bus ports are matched by base name (`.d(x)` covers `d[0]`, `d[1]`); a netlist module and a
library cell with the same name resolve to the library cell; no net connectivity (so no driver or
direction-versus-net checks yet); Liberty is read for names and directions only, not timing.
