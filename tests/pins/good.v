/* gate level netlist, structural only */
(* keep = 1 *)
module sub (input a, output y);
  mini__inv_1 u0 (.A(a), .Y(y));
endmodule

module top (clk, \d[0] , q, m);
  input clk;
  input [1:0] \d[0] ;
  output q;
  output m;
  wire n1, n2;  // line comment with an instance-looking text: mini__nope x (.A(1));
  assign n1 = \d[0] [0];
  mini__and2_1 g1 (
    .A(n1),
    .B(1'b1),
    .X(n2)
  );
  sub s1 (.a(n2), .y(q));
  mini__inv_1 \g$2 (.A(n1), .Y());
  mini__mem_1 mem (.d(\d[0] ), .q(m));
  mini__lat_1 l1 (.Q(m)), l2 (.Q());
endmodule
