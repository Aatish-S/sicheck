// One flop with an asynchronous active-low reset: the reset pin has recovery/removal checks.
module t (input clk_a, input rst_n, input d, output q);
  sky130_fd_sc_hd__dfrtp_1 ra (.CLK(clk_a), .D(d), .RESET_B(rst_n), .Q(q));
endmodule
