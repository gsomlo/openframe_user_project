#!/bin/bash

INFILE='utfglphrom.rom'
DSTDIR='../../../../cf_rom_sync_midterm_build'
F_PREF='caravel_top.uut.user_project.mprj.rom_grid'
F_POST='rom_tile.u_core.rom'

# split utfglphrom 4096x72bit image across 4x9 1024x8bit tiles:
for ((r=0;r<4;r++)); do
  let ROW=r*1024+1
  for ((c=0;c<9;c++)); do
    let CO2=(9-c)*2
    let CO1=CO2-1
    tail -n +$ROW $INFILE | head -n 1024 | cut -c$CO1-$CO2 \
         > "$DSTDIR/$F_PREF.r[$r].c[$c].$F_POST"
  done
done
