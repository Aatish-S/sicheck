# expect: SDC900
create_clock -name clk -period 10 [get_ports clk_i]
foreach p {a b} { set_false_path -from [get_ports $p] }
