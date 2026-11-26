create_clock -name clk -period 12.0 [get_ports clk]
set_input_delay 3.0 -clock clk [get_ports {a b c}]
set_output_delay 3.0 -clock clk [get_ports z]
set_false_path -from [get_ports *]
