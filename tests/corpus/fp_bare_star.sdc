# expect: SDC004
create_clock -name clk_a -period 10 [get_ports clk_a]
set_false_path -to *
