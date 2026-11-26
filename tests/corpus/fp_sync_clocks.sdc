# expect: SDC001
create_clock -name clk_sys -period 10 [get_ports clk_i]
create_generated_clock -name clk_div2 -source [get_ports clk_i] -divide_by 2 [get_pins u_div/q]
set_false_path -from [get_clocks clk_sys] -to [get_clocks clk_div2]
