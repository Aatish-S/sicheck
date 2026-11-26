create_clock -name clk -period 10.0 [get_ports clk]
set_input_delay 2.0 -clock clk [get_ports sample]
set_output_delay 2.0 -clock clk [get_ports result]
set_multicycle_path 3 -setup -from [get_pins u_mul/a_reg*/CK] -to [get_pins u_mul/p_reg*/D]
