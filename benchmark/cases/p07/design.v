module top (clk, a, b, y);
  input clk, a, b;
  output y;
  wire n1, n2;
  bm__and2 u1 (.A(a), .B(b), .X(n1), .X(n2));
  bm__inv  u2 (.A(n1), .Y(n2));
  bm__dff  u3 (.CLK(clk), .D(n2), .Q(y));
endmodule
