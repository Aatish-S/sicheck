# expect: none
set p 10.0
set pct 0.2
create_clock -name c -period $p [get_ports clk]
set_input_delay [expr {$p * $pct}] -clock c [all_inputs -no_clocks]
set_output_delay [expr $p * $pct] -clock c [all_outputs]
