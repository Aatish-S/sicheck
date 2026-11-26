# expect: SDC005
create_clock -name clk_a -period 10 [get_ports clk_i]
create_clock -name clk_b -period 5 [get_ports clk_i]
