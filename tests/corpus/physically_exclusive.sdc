# expect: SDC007
create_clock -name clk_a -period 10 [get_ports clk_a_i]
create_clock -name clk_b -period 8 [get_ports clk_b_i]
set_clock_groups -physically_exclusive -group [get_clocks clk_a] -group [get_clocks clk_b]
