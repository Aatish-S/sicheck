# expect: SDC008
create_clock -name clk -period 10 [get_ports clk_i]
set_multicycle_path 2 -setup -from [get_cells u_a/q_reg*] -to [get_cells u_b/d_reg*]
