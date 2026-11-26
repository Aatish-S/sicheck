// Two crossings in opposite directions:
//   ra (clk_a) -> rb (clk_b)   forward
//   rc (clk_b) -> rd (clk_a)   reverse
module t (input clk_a, input clk_b, input d, input e, output q, output r);
  wire qa, qc;
  sky130_fd_sc_hd__dfxtp_1 ra (.CLK(clk_a), .D(d),  .Q(qa));
  sky130_fd_sc_hd__dfxtp_1 rb (.CLK(clk_b), .D(qa), .Q(q));
  sky130_fd_sc_hd__dfxtp_1 rc (.CLK(clk_b), .D(e),  .Q(qc));
  sky130_fd_sc_hd__dfxtp_1 rd (.CLK(clk_a), .D(qc), .Q(r));
endmodule
