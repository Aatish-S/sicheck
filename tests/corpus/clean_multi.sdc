# expect: none
create_clock -name clk_a -period 10 [get_ports clk_a_i]
create_clock -name clk_a_alt -period 5 -add [get_ports clk_a_i]
create_clock -name clk_b -period 7 [get_ports clk_b_i]
create_generated_clock -name clk_a_div2 -source [get_ports clk_a_i] -master_clock clk_a -divide_by 2 [get_pins u_div/q]
set_clock_groups -asynchronous -group [get_clocks {clk_a clk_a_alt clk_a_div2}] -group [get_clocks clk_b]
set_multicycle_path 2 -setup -from [get_cells u_a/q_reg*] -to [get_cells u_b/d_reg*]
set_multicycle_path 1 -hold -from [get_cells u_a/q_reg*] -to [get_cells u_b/d_reg*]
