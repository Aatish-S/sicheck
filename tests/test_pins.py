"""Pin-consistency checker: extractors, every rule, and mutation tests on the real sky130 + Ibex data."""

import json
import os
import tempfile
import unittest

import context  # noqa: F401
from sicheck import cli
from sicheck.libparse import scan_lef, scan_liberty
from sicheck.pins import analyze
from sicheck.vparse import parse_verilog

HERE = os.path.dirname(os.path.abspath(__file__))
P = lambda name: os.path.join(HERE, "pins", name)  # noqa: E731


def rules(res):
    return {f.rule for f in res.findings}


def read(name):
    with open(P(name), encoding="utf-8") as fh:
        return fh.read()


class ExtractorTests(unittest.TestCase):
    def test_liberty_ignores_braces_in_strings_and_comments(self):
        cells = scan_liberty(read("good.lib"))
        self.assertEqual(sorted(cells), ["mini__and2_1", "mini__inv_1", "mini__lat_1", "mini__mem_1"])
        and2 = cells["mini__and2_1"]
        self.assertEqual({p.name for p in and2.pins.values() if not p.power}, {"A", "B", "X"})
        self.assertEqual({p.name for p in and2.pins.values() if p.power}, {"VPWR", "VGND"})
        self.assertEqual(and2.pins["X"].direction, "output")

    def test_liberty_bus_members_inherit_direction(self):
        mem = scan_liberty(read("good.lib"))["mini__mem_1"]
        self.assertIn("d", mem.buses)
        self.assertEqual(mem.pins["d[0]"].direction, "input")

    def test_lef_handles_port_end_and_comments(self):
        macros = scan_lef(read("good.lef"))
        self.assertNotIn("commented_out", macros)
        a = macros["mini__and2_1"]
        self.assertEqual(sorted(a.pins), ["A", "B", "VGND", "VPWR", "X"])
        self.assertTrue(a.pins["VPWR"].power)
        self.assertFalse(a.pins["A"].power)
        self.assertEqual(macros["mini__lat_1"].pins["Q"].direction, "output")

    def test_verilog_instances_and_ports(self):
        nl = parse_verilog(read("good.v"))
        self.assertEqual(sorted(nl.modules), ["sub", "top"])
        self.assertEqual(nl.modules["sub"].ports, {"a": "input", "y": "output"})
        top = nl.modules["top"]
        self.assertEqual(top.ports["clk"], "input")
        self.assertEqual(top.ports["d[0]"], "input")  # escaped identifier, backslash removed
        names = [i.name for i in top.instances]
        self.assertEqual(names, ["g1", "s1", "g$2", "mem", "l1", "l2"])  # comment text was not an instance
        g1 = next(i for i in top.instances if i.name == "g1")
        self.assertEqual([(c.pin, c.connected) for c in g1.conns], [("A", True), ("B", True), ("X", True)])
        y = next(i for i in top.instances if i.name == "g$2")
        self.assertEqual([(c.pin, c.connected) for c in y.conns], [("A", True), ("Y", False)])

    def test_verilog_parameters_positional_and_wildcard(self):
        nl = parse_verilog("module m(); cellx #(.W(4)) u (.A(a)); celly v (a, b); cellz w (.*); endmodule")
        i = {x.name: x for x in nl.modules["m"].instances}
        self.assertEqual(i["u"].conns[0].pin, "A")
        self.assertEqual(i["v"].positional, 2)
        self.assertTrue(i["w"].wildcard)

    def test_verilog_behavioural_is_counted_not_misread(self):
        nl = parse_verilog("module m(input c, input d, output reg q);\n always @(posedge c) q <= d;\nendmodule")
        self.assertEqual(nl.behavioural, 1)
        self.assertEqual(nl.modules["m"].instances, [])


class RuleTests(unittest.TestCase):
    def test_good_set_has_no_findings(self):
        res = analyze([P("good.lib")], [P("good.lef")], [P("good.v")])
        self.assertEqual([f.rule + " " + f.message for f in res.findings], [])
        self.assertEqual(res.coverage["instances"], 7)
        self.assertEqual(res.coverage["instances_pin_checked"], 7)

    def test_lib_lef_rules(self):
        res = analyze([P("bad.lib")], [P("bad.lef")], [])
        self.assertEqual(rules(res), {"PIN001", "PIN002", "PIN003", "PIN004", "PIN005", "PIN006"})
        msg = {f.rule: f.message for f in res.findings}
        self.assertIn("mini__only_lib", msg["PIN001"])
        self.assertIn("mini__fill_1", msg["PIN002"])
        self.assertIn("Z", msg["PIN003"])
        self.assertIn("W", msg["PIN004"])
        self.assertIn("is input in Liberty but output in LEF", msg["PIN005"])

    def test_netlist_rules(self):
        res = analyze([P("bad.lib")], [P("bad.lef")], [P("bad.v")])
        got = {f.rule: f for f in res.findings if f.rule.startswith("PIN01")}
        self.assertEqual(set(got), {"PIN010", "PIN011", "PIN012", "PIN013", "PIN014", "PIN015"})
        self.assertIn("mini__nope", got["PIN010"].message)
        self.assertIn("pin C", got["PIN011"].message)
        self.assertIn("2 instance(s): g2, g3", got["PIN012"].message)  # missing and empty both count
        self.assertEqual(got["PIN013"].line, 4)
        self.assertIn("g6", got["PIN014"].message)
        self.assertIn("mini__fill_1", got["PIN015"].message)

    def test_libraries_that_disagree(self):
        res = analyze([P("bad.lib"), P("bad2.lib")], [], [])
        self.assertEqual(rules(res), {"PIN007"})
        self.assertIn("B", res.findings[0].message)

    def test_netlist_alone_only_resolves_its_own_modules(self):
        res = analyze([], [], [P("good.v")])
        self.assertEqual(rules(res), {"PIN900"})
        # u0, g1, g$2, mem, l1, l2 are library cells; only s1 (module sub) resolves from the netlist itself
        self.assertEqual(res.coverage["instances_not_pin_checked"], 6)

    def test_report_is_deterministic_and_has_provenance(self):
        a = analyze([P("bad.lib")], [P("bad.lef")], [P("bad.v")]).to_dict()
        b = analyze([P("bad.lib")], [P("bad.lef")], [P("bad.v")]).to_dict()
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
        self.assertEqual([i["kind"] for i in a["inputs"]], ["liberty", "lef", "netlist"])
        self.assertEqual(len(a["inputs"][0]["sha256"]), 64)

    def test_cli_exit_codes(self):
        base = ["pins", "--lib", P("good.lib"), "--lef", P("good.lef"), "--netlist", P("good.v"), "--brief"]
        self.assertEqual(self._quiet(base), 0)
        bad = ["pins", "--lib", P("bad.lib"), "--lef", P("bad.lef"), "--netlist", P("bad.v"), "--brief"]
        self.assertEqual(self._quiet(bad), 1)
        self.assertEqual(self._quiet(bad + ["--fail-on", "never"]), 0)
        self.assertEqual(self._quiet(["pins"]), 2)

    @staticmethod
    def _quiet(argv):
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return cli.main(argv)


REAL = os.environ.get("SICHECK_REAL_PINS", "")


@unittest.skipUnless(
    REAL and all(os.path.exists(os.path.join(REAL, n)) for n in
                 ("sky130_fd_sc_hd__tt_025C_1v80.lib", "sky130_fd_sc_hd_merged.lef", "1_2_yosys.v")),
    "set SICHECK_REAL_PINS to a folder with the sky130hd .lib, .lef and the Ibex 1_2_yosys.v",
)
class RealDataTests(unittest.TestCase):
    """The real platform files and a real 15,660-instance Ibex netlist must be clean, and each injected
    mistake must be found. Skipped unless the (large) files are available."""

    LIB = LEF = NET = ""

    @classmethod
    def setUpClass(cls):
        cls.LIB = os.path.join(REAL, "sky130_fd_sc_hd__tt_025C_1v80.lib")
        cls.LEF = os.path.join(REAL, "sky130_fd_sc_hd_merged.lef")
        cls.NET = os.path.join(REAL, "1_2_yosys.v")
        with open(cls.NET, encoding="utf-8") as fh:
            cls.text = fh.read()

    def _mutated(self, old, new):
        self.assertIn(old, self.text)
        with tempfile.NamedTemporaryFile("w", suffix=".v", delete=False, encoding="utf-8") as fh:
            fh.write(self.text.replace(old, new, 1))
        self.addCleanup(os.unlink, fh.name)
        return analyze([self.LIB], [self.LEF], [fh.name])

    def test_unmodified_is_clean(self):
        res = analyze([self.LIB], [self.LEF], [self.NET])
        self.assertEqual([f for f in res.findings if f.severity != "info"], [])
        self.assertEqual(res.coverage["instances"], res.coverage["instances_pin_checked"])
        self.assertGreater(res.coverage["instances"], 15000)

    def test_renamed_pin_is_found(self):
        res = self._mutated(".B(_139_)", ".BX(_139_)")
        self.assertTrue({"PIN011", "PIN012"} <= rules(res))

    def test_unknown_cell_is_found(self):
        res = self._mutated("sky130_fd_sc_hd__and2_0 _337_", "sky130_fd_sc_hd__and2_9 _337_")
        self.assertIn("PIN010", rules(res))


if __name__ == "__main__":
    unittest.main()
