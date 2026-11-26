create_clock -name clk -period 8.0 [get_ports clk]
foreach p {a b c d} {
  set_input_delay 1.5 -clock clk [get_ports $p]
}
set_output_delay 1.5 -clock clk [get_ports q]
