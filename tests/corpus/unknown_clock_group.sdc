# expect: SDC009
create_clock -name clk_a -period 10 [get_ports clk_a_i]
set_clock_groups -asynchronous -group [get_clocks clk_a] -group [get_clocks clk_missing]
