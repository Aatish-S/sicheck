# expect: SDC001
create_clock -name clk_a -period 10 [get_ports clk_a_i]
create_clock -name clk_b -period 7  [get_ports clk_b_i]
set_false_path -from [get_clocks clk_a] -to [get_clocks clk_b]
set_false_path -from [get_clocks clk_b] -to [get_clocks clk_a]
