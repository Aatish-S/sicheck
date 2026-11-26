create_clock -name base_clk -period 5.0 [get_ports base_clk]
create_generated_clock -name base_div2 -source [get_ports base_clk] -divide_by 2 [get_pins u_d2/q_reg/Q]
create_generated_clock -name base_div4 -source [get_ports base_clk] -divide_by 4 [get_pins u_d4/q_reg/Q]
set_input_delay 1.0 -clock base_clk [get_ports go]
set_output_delay 1.0 -clock base_div4 [get_ports done]
foreach slow {base_div2 base_div4} {
  set_false_path -from [get_clocks base_clk] -to [get_clocks $slow]
  set_false_path -from [get_clocks $slow] -to [get_clocks base_clk]
}
