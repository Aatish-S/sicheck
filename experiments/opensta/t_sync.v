// rd divides clk_a by 2; rb is clocked by that divided clock.
// clk_a and the divided clock share a source, so they are SYNCHRONOUS.
module t (input clk_a, input clk_b, input d, output q);
  wire qa, qa_buf, div_q, div_d;
  sky130_fd_sc_hd__inv_1   iv (.A(div_q), .Y(div_d));
  sky130_fd_sc_hd__dfxtp_1 rd (.CLK(clk_a), .D(div_d), .Q(div_q));
  sky130_fd_sc_hd__dfxtp_1 ra (.CLK(clk_a), .D(d), .Q(qa));
  sky130_fd_sc_hd__buf_1   b1 (.A(qa), .X(qa_buf));
  sky130_fd_sc_hd__dfxtp_1 rb (.CLK(div_q), .D(qa_buf), .Q(q));
endmodule
