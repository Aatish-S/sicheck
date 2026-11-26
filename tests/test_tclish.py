import unittest

import context  # noqa: F401
from sicheck.tclish import Interp, ObjRef, eval_expr


def run(text):
    i = Interp()
    i.run(text)
    return i


class TclishTests(unittest.TestCase):
    def test_variables_and_expr(self):
        i = run("set a 8.0\nset b 0.2\nset_input_delay [expr $a * $b] -clock c p\n")
        self.assertEqual(i.commands[0].args[0], "1.6")

    def test_braced_expr(self):
        i = run("set a 4\nset_x [expr {$a * 2}]\n")
        self.assertEqual(i.commands[0].args[0], "8")

    def test_integer_division_is_integer(self):
        self.assertEqual(eval_expr("7 / 2"), 3)
        self.assertEqual(eval_expr("7 / 2.0"), 3.5)

    def test_expr_rejects_code(self):
        i = run("set_x [expr {__import__('os')}]\n")
        self.assertEqual(i.commands, [])
        self.assertEqual(len(i.diags), 1)

    def test_line_continuation_and_semicolon(self):
        i = run("create_clock -name c \\\n  -period 10 clk; set_x 1\n")
        self.assertEqual([c.name for c in i.commands], ["create_clock", "set_x"])
        self.assertEqual(i.commands[0].args, ["-name", "c", "-period", "10", "clk"])

    def test_comments_and_line_numbers(self):
        i = run("# header\n\nset_x 1\n  # more\nset_y 2\n")
        self.assertEqual([(c.name, c.line) for c in i.commands], [("set_x", 3), ("set_y", 5)])

    def test_sole_bracket_returns_object(self):
        i = run("set_x [get_ports {a b[0]}]\n")
        ref = i.commands[0].args[0]
        self.assertIsInstance(ref, ObjRef)
        self.assertEqual(ref.kind, "port")
        self.assertEqual(ref.patterns, ("a", "b[0]"))

    def test_variable_holding_object(self):
        i = run("set ins [all_inputs -no_clocks]\nset_x $ins\n")
        self.assertIsInstance(i.commands[0].args[0], ObjRef)

    def test_undefined_variable_is_a_diagnostic(self):
        i = run("set_x $nope\nset_y 1\n")
        self.assertEqual([c.name for c in i.commands], ["set_y"])
        self.assertEqual(i.diags[0].kind, "error")
        self.assertEqual(i.diags[0].line, 1)

    def test_dynamic_tcl_is_reported_not_executed(self):
        i = run("foreach p {a b} { set_x $p }\nset_y 1\n")
        self.assertEqual([c.name for c in i.commands], ["set_y"])
        self.assertEqual(i.diags[0].kind, "skipped")

    def test_unmatched_brace_does_not_crash(self):
        i = run("set_x {oops\n")
        self.assertTrue(i.diags)


if __name__ == "__main__":
    unittest.main()
