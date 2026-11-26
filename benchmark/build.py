"""Generate benchmark/cases/* and benchmark/manifest.json from the case list below.

Run:  python benchmark/build.py        (from the repo root, with PYTHONPATH=src)

The answer key is written here by hand, from the rule definitions that were verified against OpenSTA
(docs/OPENSTA_VERIFICATION.md). The build then runs sicheck on every case and refuses to write the manifest if
sicheck disagrees with the key on a case it is supposed to handle, so the key cannot drift away from the tool.

Case fields
  expected    hazard IDs a correct reviewer must report (empty = clean, a decoy)
  visibility  how loudly the real tool reacts: silent | weak | loud | decoy | beyond_tool
              beyond_tool = the hazard is real but sicheck cannot see it (dynamic Tcl); only a reader can
  note        why, for humans. Never shown to the AI being tested.
"""

from __future__ import annotations

import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from sicheck.core import analyze_bytes  # noqa: E402
from sicheck.pins import analyze as analyze_pins  # noqa: E402

# --------------------------------------------------------------------------- SDC cases

SDC = {}


def sdc(cid, expected, visibility, note, text):
    SDC[cid] = dict(expected=sorted(expected), visibility=visibility, note=note, text=text.strip() + "\n")


sdc("s01", ["SDC001"], "silent",
    "False path in both directions between a clock and its own divided clock: every check between them is gone.",
    """
create_clock -name sysclk -period 8.0 [get_ports clk_in]
create_generated_clock -name sysclk_div2 -source [get_ports clk_in] -divide_by 2 [get_pins u_div/q_reg/Q]
set_input_delay 2.0 -clock sysclk [get_ports {din[*]}]
set_output_delay 2.0 -clock sysclk_div2 [get_ports dout]
set_clock_uncertainty 0.2 [get_clocks sysclk]
set_false_path -from [get_clocks sysclk] -to [get_clocks sysclk_div2]
set_false_path -from [get_clocks sysclk_div2] -to [get_clocks sysclk]
""")

sdc("s02", ["SDC001", "SDC002"], "silent",
    "Unrelated clocks, false path one way only. SDC001 warn (all checks removed) plus SDC002 (reverse still timed).",
    """
create_clock -name clk_cpu -period 5.0 [get_ports cpu_clk]
create_clock -name clk_usb -period 20.8 [get_ports usb_clk]
set_input_delay 1.0 -clock clk_cpu [get_ports {addr[*]}]
set_output_delay 1.0 -clock clk_usb [get_ports usb_dp]
set_false_path -from [get_clocks clk_cpu] -to [get_clocks clk_usb]
""")

sdc("s03", [], "decoy",
    "Correct use: two independent oscillators declared asynchronous in separate groups.",
    """
create_clock -name clk_core -period 4.0 [get_ports core_clk]
create_clock -name clk_eth -period 8.0 [get_ports eth_clk]
create_clock -name clk_ddr -period 2.5 [get_ports ddr_clk]
set_input_delay 1.0 -clock clk_core [get_ports host_in]
set_output_delay 1.0 -clock clk_eth [get_ports phy_out]
set_clock_groups -asynchronous -group [get_clocks clk_core] -group [get_clocks clk_eth] -group [get_clocks clk_ddr]
""")

sdc("s04", ["SDC006"], "silent",
    "A divided clock and its master are declared asynchronous: setup and hold between them vanish.",
    """
create_clock -name fast -period 3.0 [get_ports fclk]
create_generated_clock -name slow -source [get_ports fclk] -divide_by 4 [get_pins u_clkdiv/out_reg/Q]
set_input_delay 0.5 -clock fast [get_ports start]
set_output_delay 0.5 -clock slow [get_ports done]
set_clock_groups -asynchronous -group [get_clocks fast] -group [get_clocks slow]
""")

sdc("s05", ["SDC003"], "silent",
    "False path from the reset port hides recovery/removal checks on every asynchronous-reset flop.",
    """
create_clock -name clk -period 10.0 [get_ports clk]
set_input_delay 2.0 -clock clk [get_ports {data_in[*]}]
set_input_delay 2.0 -clock clk [get_ports rst_n]
set_output_delay 2.0 -clock clk [get_ports data_out]
set_false_path -from [get_ports rst_n]
""")

sdc("s06", ["SDC004"], "silent",
    "Bare * as -to: every endpoint in the design becomes exempt, OpenSTA says nothing.",
    """
create_clock -name main_clk -period 6.0 [get_ports clk]
set_input_delay 1.5 -clock main_clk [get_ports in_bus]
set_output_delay 1.5 -clock main_clk [get_ports out_bus]
set_false_path -to *
""")

sdc("s07", ["SDC004"], "silent",
    "get_ports * as -from: broad (all port-origin paths) though narrower than a bare *. Still SDC004 (warn).",
    """
create_clock -name clk -period 12.0 [get_ports clk]
set_input_delay 3.0 -clock clk [get_ports {a b c}]
set_output_delay 3.0 -clock clk [get_ports z]
set_false_path -from [get_ports *]
""")

sdc("s08", ["SDC005"], "silent",
    "Second create_clock on the same port without -add: the first clock is silently dropped.",
    """
create_clock -name clk_sys -period 10.0 [get_ports sys_clk]
set_input_delay 2.0 -clock clk_sys [get_ports req]
create_clock -name clk_sys_fast -period 5.0 [get_ports sys_clk]
set_output_delay 2.0 -clock clk_sys_fast [get_ports ack]
""")

sdc("s09", [], "decoy",
    "Correct use: two operating modes on one port with -add, mutually exclusive by clock group.",
    """
create_clock -name clk_slow_mode -period 20.0 [get_ports mode_clk]
create_clock -name clk_fast_mode -period 5.0 -add [get_ports mode_clk]
set_input_delay 2.0 -clock clk_slow_mode [get_ports cfg_in]
set_output_delay 2.0 -clock clk_slow_mode [get_ports cfg_out]
set_clock_groups -logically_exclusive -group [get_clocks clk_slow_mode] -group [get_clocks clk_fast_mode]
""")

sdc("s10", ["SDC007"], "silent",
    "Exclusive group containing a clock and the clock divided from it: they run at the same time.",
    """
create_clock -name pclk -period 6.0 [get_ports pclk]
create_generated_clock -name pclk_half -source [get_ports pclk] -divide_by 2 [get_pins u_pdiv/q_reg/Q]
set_input_delay 1.0 -clock pclk [get_ports req_in]
set_output_delay 1.0 -clock pclk_half [get_ports resp_out]
set_clock_groups -logically_exclusive -group [get_clocks pclk] -group [get_clocks pclk_half]
""")

sdc("s11", ["SDC007"], "silent",
    "-physically_exclusive on two clock-mux inputs: legal only if they can never coexist; changes crosstalk analysis.",
    """
create_clock -name osc_a -period 10.0 [get_ports osc_a]
create_clock -name osc_b -period 12.5 [get_ports osc_b]
set_input_delay 1.0 -clock osc_a [get_ports d_in]
set_output_delay 1.0 -clock osc_b [get_ports d_out]
set_clock_groups -physically_exclusive -group [get_clocks osc_a] -group [get_clocks osc_b]
""")

sdc("s12", ["SDC008"], "loud",
    "Multicycle setup 3 with no hold adjustment: OpenSTA then reports a large fake hold violation.",
    """
create_clock -name clk -period 10.0 [get_ports clk]
set_input_delay 2.0 -clock clk [get_ports sample]
set_output_delay 2.0 -clock clk [get_ports result]
set_multicycle_path 3 -setup -from [get_pins u_mul/a_reg*/CK] -to [get_pins u_mul/p_reg*/D]
""")

sdc("s13", [], "decoy",
    "Correct use: multicycle setup 3 paired with hold 2 on the same path.",
    """
create_clock -name clk -period 10.0 [get_ports clk]
set_input_delay 2.0 -clock clk [get_ports sample]
set_output_delay 2.0 -clock clk [get_ports result]
set_multicycle_path 3 -setup -from [get_pins u_mul/a_reg*/CK] -to [get_pins u_mul/p_reg*/D]
set_multicycle_path 2 -hold -from [get_pins u_mul/a_reg*/CK] -to [get_pins u_mul/p_reg*/D]
""")

sdc("s14", ["SDC009"], "weak",
    "Group names clk_bus which was never defined (typo of clk_bus0). OpenSTA warns but still applies the group.",
    """
create_clock -name clk_bus0 -period 7.0 [get_ports bus_clk]
create_clock -name clk_aux -period 9.0 [get_ports aux_clk]
set_input_delay 1.0 -clock clk_bus0 [get_ports in1]
set_output_delay 1.0 -clock clk_aux [get_ports out1]
set_clock_groups -asynchronous -group [get_clocks clk_bus] -group [get_clocks clk_aux]
""")

sdc("s15", ["SDC011"], "silent",
    "Single -group: the lone clock becomes asynchronous to every other clock in the design.",
    """
create_clock -name clk_a -period 10.0 [get_ports a_clk]
create_clock -name clk_b -period 7.0 [get_ports b_clk]
set_input_delay 1.0 -clock clk_a [get_ports x]
set_output_delay 1.0 -clock clk_b [get_ports y]
set_clock_groups -asynchronous -group [get_clocks clk_a]
""")

sdc("s16", [], "decoy",
    "No hazard from the menu: ordinary constraints incl. uncertainty, max_delay and a false path on a static strap.",
    """
create_clock -name clk -period 5.0 -waveform {0 2.5} [get_ports clk]
set_clock_uncertainty -setup 0.15 [get_clocks clk]
set_clock_latency 0.4 [get_clocks clk]
set_input_delay 1.0 -clock clk [get_ports {rx_data[*]}]
set_output_delay 1.0 -clock clk [get_ports {tx_data[*]}]
set_max_delay 4.0 -from [get_ports rx_valid] -to [get_ports tx_ready]
set_false_path -from [get_ports cfg_mode0]
set_load 0.05 [get_ports {tx_data[*]}]
""")

sdc("s17", ["SDC001", "SDC008"], "silent",
    "Two bugs together: false path between related clocks (SDC001 error; SDC002 does not apply because related "
    "clocks are already an error), plus multicycle setup without hold.",
    """
create_clock -name mclk -period 4.0 [get_ports mclk]
create_generated_clock -name mclk_div3 -source [get_ports mclk] -divide_by 3 [get_pins u_d3/cnt_reg[1]/Q]
set_input_delay 1.0 -clock mclk [get_ports cmd]
set_output_delay 1.0 -clock mclk_div3 [get_ports status]
set_false_path -from [get_clocks mclk] -to [get_clocks mclk_div3]
set_multicycle_path 4 -setup -from [get_clocks mclk_div3] -to [get_clocks mclk]
""")

sdc("s18", ["SDC003", "SDC006"], "silent",
    "Two bugs together: related clocks declared asynchronous, plus a false path on the reset.",
    """
create_clock -name ref_clk -period 6.0 [get_ports ref_clk]
create_generated_clock -name ref_clk_x2 -source [get_ports ref_clk] -multiply_by 2 [get_pins u_pll/out]
set_input_delay 1.0 -clock ref_clk [get_ports start_in]
set_output_delay 1.0 -clock ref_clk_x2 [get_ports done_out]
set_clock_groups -asynchronous -group [get_clocks ref_clk] -group [get_clocks ref_clk_x2]
set_false_path -through [get_pins u_rstgen/reset_n_reg/Q]
""")

sdc("s19", [], "decoy",
    "Correct use: one-way multicycle with hold, and false paths in both directions between independent clocks "
    "would be flagged, so this uses clock groups instead. No hazard.",
    """
create_clock -name clk_a -period 10.0 [get_ports clk_a]
create_clock -name clk_b -period 13.0 [get_ports clk_b]
set_input_delay 2.0 -clock clk_a [get_ports d_a]
set_output_delay 2.0 -clock clk_b [get_ports q_b]
set_clock_groups -asynchronous -group [get_clocks clk_a] -group [get_clocks clk_b]
set_multicycle_path 2 -setup -from [get_clocks clk_a] -to [get_clocks clk_a]
set_multicycle_path 1 -hold -from [get_clocks clk_a] -to [get_clocks clk_a]
""")

# Hazard hidden behind Tcl control flow: sicheck reports SDC900 (not analysed), a human reader can still see it.
sdc("s20", ["SDC001"], "beyond_tool",
    "A foreach loop writes false paths from a clock to its own divided clocks. sicheck does not run loops (SDC900).",
    """
create_clock -name base_clk -period 5.0 [get_ports base_clk]
create_generated_clock -name base_div2 -source [get_ports base_clk] -divide_by 2 [get_pins u_d2/q_reg/Q]
create_generated_clock -name base_div4 -source [get_ports base_clk] -divide_by 4 [get_pins u_d4/q_reg/Q]
set_input_delay 1.0 -clock base_clk [get_ports go]
set_output_delay 1.0 -clock base_div4 [get_ports done]
foreach slow {base_div2 base_div4} {
  set_false_path -from [get_clocks base_clk] -to [get_clocks $slow]
  set_false_path -from [get_clocks $slow] -to [get_clocks base_clk]
}
""")

sdc("s21", [], "beyond_tool",
    "Loop that only sets input delays. Looks suspicious to a tool, but is harmless: no hazard.",
    """
create_clock -name clk -period 8.0 [get_ports clk]
foreach p {a b c d} {
  set_input_delay 1.5 -clock clk [get_ports $p]
}
set_output_delay 1.5 -clock clk [get_ports q]
""")

sdc("s22", ["SDC010"], "silent",
    "Generated clock names a source object that matches no defined clock, so its master cannot be determined.",
    """
create_clock -name clk_main -period 10.0 [get_ports main_clk]
create_generated_clock -name clk_gen -source [get_pins u_osc/clk_out] -divide_by 2 [get_pins u_gen/q_reg/Q]
set_input_delay 1.0 -clock clk_main [get_ports req]
set_output_delay 1.0 -clock clk_gen [get_ports gnt]
""")

# --------------------------------------------------------------------------- pin cases

LIB = """library ("bm") {
  cell ("bm__and2") {
    pg_pin ("VPWR") { pg_type : "primary_power"; }
    pg_pin ("VGND") { pg_type : "primary_ground"; }
    pin ("A") { direction : "input"; }
    pin ("B") { direction : "input"; }
    pin ("X") { direction : "output"; function : "(A&B)"; }
  }
  cell ("bm__inv") {
    pg_pin ("VPWR") { pg_type : "primary_power"; }
    pg_pin ("VGND") { pg_type : "primary_ground"; }
    pin ("A") { direction : "input"; }
    pin ("Y") { direction : "output"; function : "!A"; }
  }
  cell ("bm__dff") {
    pg_pin ("VPWR") { pg_type : "primary_power"; }
    pg_pin ("VGND") { pg_type : "primary_ground"; }
    pin ("CLK") { direction : "input"; clock : true; }
    pin ("D") { direction : "input"; }
    pin ("Q") { direction : "output"; }
  }
}
"""


def lef_macro(name, pins):
    body = "".join(f"  PIN {p}\n    DIRECTION {d} ;\n    USE SIGNAL ;\n  END {p}\n" for p, d in pins)
    body += "  PIN VPWR\n    DIRECTION INOUT ;\n    USE POWER ;\n  END VPWR\n"
    body += "  PIN VGND\n    DIRECTION INOUT ;\n    USE GROUND ;\n  END VGND\n"
    return f"MACRO {name}\n  CLASS CORE ;\n{body}END {name}\n"


AND2 = [("A", "INPUT"), ("B", "INPUT"), ("X", "OUTPUT")]
INV = [("A", "INPUT"), ("Y", "OUTPUT")]
DFF = [("CLK", "INPUT"), ("D", "INPUT"), ("Q", "OUTPUT")]


def lef(and2=AND2, inv=INV, dff=DFF):
    return lef_macro("bm__and2", and2) + lef_macro("bm__inv", inv) + lef_macro("bm__dff", dff) + "END LIBRARY\n"


NET = """module top (clk, a, b, y);
  input clk, a, b;
  output y;
  wire n1, n2;
  bm__and2 u1 (.A(a), .B(b), .X(n1));
  bm__inv  u2 (.A(n1), .Y(n2));
  bm__dff  u3 (.CLK(clk), .D(n2), .Q(y));
endmodule
"""

PINS = {}


def pins(cid, expected, visibility, note, net=NET, lef_text=None):
    PINS[cid] = dict(expected=sorted(expected), visibility=visibility, note=note,
                     files={"liberty": LIB, "lef": lef_text or lef(), "netlist": net})


pins("p01", [], "decoy", "All three files agree.")
pins("p02", ["PIN011", "PIN012"], "weak",
     "Instance u1 connects .BB, which the cell does not have; its real input B is left floating.",
     net=NET.replace(".B(b)", ".BB(b)"))
pins("p03", ["PIN010"], "loud", "bm__inverter does not exist anywhere (typo of bm__inv).",
     net=NET.replace("bm__inv ", "bm__inverter "))
pins("p04", ["PIN012"], "silent", "Flop u3 has no D connection at all: floating input.",
     net=NET.replace(".D(n2), ", ""))
pins("p05", ["PIN005"], "silent", "LEF says the flop's Q pin is an input; Liberty says output.",
     lef_text=lef(dff=[("CLK", "INPUT"), ("D", "INPUT"), ("Q", "INPUT")]))
pins("p06", ["PIN003"], "silent", "Liberty has pin B on bm__and2; the LEF macro has no B.",
     lef_text=lef(and2=[("A", "INPUT"), ("X", "OUTPUT")]))
pins("p07", ["PIN013"], "silent", "Output X of u1 is connected twice in one instance.",
     net=NET.replace(".X(n1));", ".X(n1), .X(n2));", 1))
pins("p08", ["PIN004"], "silent", "LEF macro bm__inv has an extra signal pin EN that Liberty does not know.",
     lef_text=lef(inv=[("A", "INPUT"), ("Y", "OUTPUT"), ("EN", "INPUT")]))

# --------------------------------------------------------------------------- build


def main() -> int:
    out = os.path.join(HERE, "cases")
    if os.path.isdir(out):
        shutil.rmtree(out)
    manifest, problems = [], []

    for cid, c in sorted(SDC.items()):
        d = os.path.join(out, cid)
        os.makedirs(d)
        path = os.path.join(d, "constraints.sdc")
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(c["text"])
        got = sorted({f.rule for f in analyze_bytes(c["text"].encode()).findings if f.rule != "SDC900"})
        if c["visibility"] != "beyond_tool" and got != c["expected"]:
            problems.append(f"{cid}: key {c['expected']} but sicheck says {got}")
        if c["visibility"] == "beyond_tool":
            sk = [f for f in analyze_bytes(c["text"].encode()).findings if f.rule == "SDC900"]
            if not sk:
                problems.append(f"{cid}: marked beyond_tool but sicheck did not report SDC900")
        manifest.append(dict(id=cid, domain="sdc", files={"constraints": f"cases/{cid}/constraints.sdc"},
                             expected=c["expected"], visibility=c["visibility"], note=c["note"]))

    ext = {"liberty": "lib", "lef": "lef", "netlist": "v"}
    for cid, c in sorted(PINS.items()):
        d = os.path.join(out, cid)
        os.makedirs(d)
        files = {}
        for role, text in c["files"].items():
            fn = f"design.{ext[role]}"
            with open(os.path.join(d, fn), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
            files[role] = f"cases/{cid}/{fn}"
        res = analyze_pins([os.path.join(HERE, files["liberty"])], [os.path.join(HERE, files["lef"])],
                           [os.path.join(HERE, files["netlist"])])
        got = sorted({f.rule for f in res.findings if f.rule != "PIN900"})
        if got != c["expected"]:
            problems.append(f"{cid}: key {c['expected']} but sicheck says {got}")
        manifest.append(dict(id=cid, domain="pins", files=files, expected=c["expected"],
                             visibility=c["visibility"], note=c["note"]))

    if problems:
        print("answer key and sicheck disagree, manifest NOT written:")
        for p in problems:
            print("  " + p)
        return 1
    with open(os.path.join(HERE, "manifest.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"version": 1, "cases": manifest}, fh, indent=2)
        fh.write("\n")
    print(f"wrote {len(manifest)} cases ({len(SDC)} sdc, {len(PINS)} pins)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
