create_clock -name clk_sys -period 10.0 [get_ports sys_clk]
set_input_delay 2.0 -clock clk_sys [get_ports req]
create_clock -name clk_sys_fast -period 5.0 [get_ports sys_clk]
set_output_delay 2.0 -clock clk_sys_fast [get_ports ack]
