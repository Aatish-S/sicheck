module top (n1, n2, n3);
  input n1;
  output n2, n3;
  mini__and2_1 g1 (.A(n1), .B(n1), .X(n2), .X(n3));
  mini__and2_1 g2 (.A(n1), .X(n2));
  mini__and2_1 g3 (.A(n1), .B(), .X(n2));
  mini__and2_1 g4 (.A(n1), .B(n1), .C(n1), .X(n2));
  mini__nope g5 (.A(n1));
  mini__and2_1 g6 (n1, n1, n2);
  mini__fill_1 g7 ();
endmodule
