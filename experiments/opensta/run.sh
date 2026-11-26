#!/usr/bin/env bash
# Run inside WSL:  bash run.sh   (from this folder). Output goes to out/<case>.txt
set -u
OR=/OpenROAD-flow-scripts/tools/install/OpenROAD/bin/openroad
export LIB=/OpenROAD-flow-scripts/flow/platforms/sky130hd/lib/sky130_fd_sc_hd__tt_025C_1v80.lib
export TLEF=/OpenROAD-flow-scripts/flow/platforms/sky130hd/lef/sky130_fd_sc_hd.tlef
export CLEF=/OpenROAD-flow-scripts/flow/platforms/sky130hd/lef/sky130_fd_sc_hd_merged.lef
mkdir -p out
for c in async_base async_false_path sync_base sync_async_groups sync_false_path \
         mcp_base mcp_setup2 mcp_setup2_hold1 async_overwrite \
         bidir_base bidir_fp_one bidir_fp_both rst_base rst_fp_from \
         async_fp_star_from async_fp_star_to async_fp_star_ports \
         sync_logically_excl sync_physically_excl \
         async_group_unknown_getclocks async_group_unknown_string async_group_single sync_logically_single async_group_known; do
  CASE=$c "$OR" -no_splash -exit exp.tcl > "out/$c.txt" 2>&1
  echo "== $c (exit $?)"
done
