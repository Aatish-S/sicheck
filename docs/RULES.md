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
