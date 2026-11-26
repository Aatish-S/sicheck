# expect: SDC003
create_clock -name clk -period 10 [get_ports clk_i]
set_false_path -from [get_ports rst_ni]
