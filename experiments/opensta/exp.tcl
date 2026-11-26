# Run with:  CASE=<name> LIB=<liberty> openroad -no_splash -exit exp.tcl
# Purpose: check, with real OpenSTA, which risky SDC constructs are accepted silently.
set case $::env(CASE)
read_lef $::env(TLEF)
read_lef $::env(CLEF)
read_liberty $::env(LIB)

# Pick the netlist from the case-name prefix.
set net async
if {[string match "sync*" $case]}  { set net sync }
if {[string match "mcp*" $case]}   { set net same }
if {[string match "bidir*" $case]} { set net bidir }
if {[string match "rst*" $case]}   { set net rst }
read_verilog t_$net.v
link_design t

create_clock -name clk_a -period 10 [get_ports clk_a]
set cap clk_a
if {$net eq "async"} {
  create_clock -name clk_b -period 7 [get_ports clk_b]
  set cap clk_b
}
if {$net eq "bidir"} {
  create_clock -name clk_b -period 7 [get_ports clk_b]
}
if {$net eq "sync"} {
  create_generated_clock -name clk_div2 -source [get_ports clk_a] -divide_by 2 [get_pins rd/Q]
  set cap clk_div2
}
set_input_delay 1 -clock clk_a [get_ports d]
if {$net eq "bidir"} {
  set_input_delay 1 -clock clk_b [get_ports e]
  set_output_delay 1 -clock clk_b [get_ports q]
  set_output_delay 1 -clock clk_a [get_ports r]
} elseif {$net eq "rst"} {
  set_input_delay 1 -clock clk_a [get_ports rst_n]
  set_output_delay 1 -clock clk_a [get_ports q]
} else {
  set_output_delay 1 -clock $cap [get_ports q]
}

set rc [catch {switch $case {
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

  bidir_base {}
  bidir_fp_one {
    set_false_path -from [get_clocks clk_a] -to [get_clocks clk_b]
  }
  bidir_fp_both {
    set_false_path -from [get_clocks clk_a] -to [get_clocks clk_b]
    set_false_path -from [get_clocks clk_b] -to [get_clocks clk_a]
  }

  rst_base {}
  rst_fp_from {
    set_false_path -from [get_ports rst_n]
  }

  async_fp_star_from {
    set_false_path -from *
  }
  async_fp_star_to {
    set_false_path -to *
  }
  async_fp_star_ports {
    set_false_path -from [get_ports *]
  }

  sync_logically_excl {
    set_clock_groups -logically_exclusive -group [get_clocks clk_a] -group [get_clocks clk_div2]
  }
  sync_physically_excl {
    set_clock_groups -physically_exclusive -group [get_clocks clk_a] -group [get_clocks clk_div2]
  }

  async_group_unknown_getclocks {
    set_clock_groups -asynchronous -group [get_clocks clk_a] -group [get_clocks clk_nope]
  }
  async_group_unknown_string {
    set_clock_groups -asynchronous -group clk_a -group clk_nope
  }
  async_group_single {
    set_clock_groups -asynchronous -group [get_clocks clk_a]
  }
  sync_logically_single {
    set_clock_groups -logically_exclusive -group [get_clocks clk_a]
  }
  async_group_known {
    set_clock_groups -asynchronous -group [get_clocks clk_a] -group [get_clocks clk_b]
  }
  default { error "unknown case $case" }
}} err]
puts "=== CASE $case"
if {$rc} { puts "SDC-COMMAND-ERROR: $err" }
puts "--- check_setup -verbose"
check_setup -verbose
puts "--- clocks"
foreach c [all_clocks] { puts "  [get_name $c]" }

if {$net eq "bidir"} {
  puts "--- setup ra->rb (forward)"
  report_checks -path_delay max -from [get_pins ra/CLK] -to [get_pins rb/D] -format end
  puts "--- setup rc->rd (reverse)"
  report_checks -path_delay max -from [get_pins rc/CLK] -to [get_pins rd/D] -format end
} elseif {$net eq "rst"} {
  puts "--- recovery (max) at ra/RESET_B"
  report_checks -path_delay max -to [get_pins ra/RESET_B] -format end
  puts "--- removal (min) at ra/RESET_B"
  report_checks -path_delay min -to [get_pins ra/RESET_B] -format end
} else {
  puts "--- setup ra->rb"
  report_checks -path_delay max -from [get_pins ra/CLK] -to [get_pins rb/D] -format end
  puts "--- hold ra->rb"
  report_checks -path_delay min -from [get_pins ra/CLK] -to [get_pins rb/D] -format end
}
