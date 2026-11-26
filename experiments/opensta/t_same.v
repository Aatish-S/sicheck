// ra -> buf -> rb, both on clk_a: an ordinary single-clock path.
module t (input clk_a, input clk_b, input d, output q);
  wire qa, qa_buf;
  sky130_fd_sc_hd__dfxtp_1 ra (.CLK(clk_a), .D(d), .Q(qa));
  sky130_fd_sc_hd__buf_1   b1 (.A(qa), .X(qa_buf));
  sky130_fd_sc_hd__dfxtp_1 rb (.CLK(clk_a), .D(qa_buf), .Q(q));
endmodule
