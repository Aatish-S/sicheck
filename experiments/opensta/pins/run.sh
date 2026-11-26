#!/usr/bin/env bash
# Run inside WSL from this folder: bash run.sh. Output goes to out/<case>.txt
set -u
OR=/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad
export LIB=/OpenROAD-flow-scripts/flow/platforms/sky130hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib
export TLEF=/OpenROAD-flow-scripts/flow/platforms/sky130hd/lef/sky130_fd_sc_hd.tlef
export CLEF=/OpenROAD-flow-scripts/flow/platforms/sky130hd/lef/sky130_fd_sc_hd_merged.lef
mkdir -p out
for c in clean badpin unknown floating; do
  CASE=$c "$OR" -no_splash -exit exp_pins.tcl > "out/$c.txt" 2>&1
  echo "== $c (exit $?)"
done
