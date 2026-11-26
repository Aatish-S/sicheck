create_clock -name main_clk -period 6.0 [get_ports clk]
set_input_delay 1.5 -clock main_clk [get_ports in_bus]
set_output_delay 1.5 -clock main_clk [get_ports out_bus]
set_false_path -to *
