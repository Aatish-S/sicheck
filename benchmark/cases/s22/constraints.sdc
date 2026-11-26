create_clock -name clk_main -period 10.0 [get_ports main_clk]
create_generated_clock -name clk_gen -source [get_pins u_osc/clk_out] -divide_by 2 [get_pins u_gen/q_reg/Q]
set_input_delay 1.0 -clock clk_main [get_ports req]
set_output_delay 1.0 -clock clk_gen [get_ports gnt]
