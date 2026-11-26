# expect: SDC010
create_generated_clock -name g -source [get_pins u_unknown/q] -divide_by 2 [get_pins u_div/q]
