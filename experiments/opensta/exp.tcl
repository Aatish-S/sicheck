# Run with:  CASE=<name> LIB=<liberty> openroad -no_splash -exit exp.tcl
# Purpose: check, with real OpenSTA, which risky SDC constructs are accepted silently.
set case $::env(CASE)
read_lef $::env(TLEF)
read_lef $::env(CLEF)
read_liberty $::env(LIB)

set net async
if {[string match "sync*" $case]} { set net sync }
if {[string match "mcp*" $case]}  { set net same }
read_verilog t_$net.v
link_design t

create_clock -name clk_a -period 10 [get_ports clk_a]
set cap clk_a
if {$net eq "async"} {
  create_clock -name clk_b -period 7 [get_ports clk_b]
  set cap clk_b
}
if {$net eq "sync"} {
  create_generated_clock -name clk_div2 -source [get_ports clk_a] -divide_by 2 [get_pins rd/Q]
  set cap clk_div2
}
set_input_delay 1 -clock clk_a [get_ports d]
set_output_delay 1 -clock $cap [get_ports q]

switch $case {
  async_base {}
  async_false_path {
    set_false_path -from [get_clocks clk_a] -to [get_clocks clk_b]
  }
  sync_base {}
  sync_async_groups {
    set_clock_groups -asynchronous -group [get_clocks clk_a] -group [get_clocks clk_div2]
  }
  sync_false_path {
    set_false_path -from [get_clocks clk_a] -to [get_clocks clk_div2]
  }
  mcp_base {}
  mcp_setup2 {
    set_multicycle_path 2 -setup -from [get_clocks clk_a] -to [get_clocks clk_a]
  }
  mcp_setup2_hold1 {
    set_multicycle_path 2 -setup -from [get_clocks clk_a] -to [get_clocks clk_a]
    set_multicycle_path 1 -hold  -from [get_clocks clk_a] -to [get_clocks clk_a]
  }
  async_overwrite {
    create_clock -name clk_x -period 5 [get_ports clk_a]
  }
  default { error "unknown case $case" }
}

puts "=== CASE $case"
puts "--- check_setup -verbose"
check_setup -verbose
puts "--- clocks"
foreach c [all_clocks] { puts "  [get_name $c]" }
puts "--- setup ra->rb"
report_checks -path_delay max -from [get_pins ra/CLK] -to [get_pins rb/D] -format end
puts "--- hold ra->rb"
report_checks -path_delay min -from [get_pins ra/CLK] -to [get_pins rb/D] -format end
