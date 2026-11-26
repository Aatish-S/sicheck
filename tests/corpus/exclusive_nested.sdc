# expect: SDC007
create_clock -name clk_sys -period 10 [get_ports clk_i]
create_generated_clock -name clk_div2 -source [get_ports clk_i] -divide_by 2 [get_pins u_div/q]
set_clock_groups -logically_exclusive -group [get_clocks clk_sys] -group [get_clocks clk_div2]
