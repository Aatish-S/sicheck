# CASE=<badpin|unknown|floating|clean>: what does OpenROAD/OpenSTA say about a netlist pin mistake?
set case $::env(CASE)
read_lef $::env(TLEF)
read_lef $::env(CLEF)
read_liberty $::env(LIB)
read_verilog t_$case.v
puts "=== CASE $case"
if {[catch {link_design t} err]} { puts "LINK-ERROR: $err" } else {
  puts "linked ok"
  create_clock -name clk -period 10 [get_ports clk]
  set_input_delay 1 -clock clk [get_ports d]
  set_output_delay 1 -clock clk [get_ports q]
  puts "--- check_setup -verbose"
  check_setup -verbose
  puts "--- setup path to q"
  report_checks -path_delay max -to [get_ports q] -format end
}
