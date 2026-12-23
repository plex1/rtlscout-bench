# Vector generation (original RTL = oracle)

1. `python3 gen_vectors.py` -> `vectors_in.dat` (323 input blocks: directed
   corners incl. full-range/wrap-exercising extremes + random full-range,
   JPEG-realistic and sparse blocks).
2. Bootstrap `../vectors.dat` with 64 zero placeholders per line:
   `awk '!/^#/ {printf "%s", $0; for(i=0;i<64;i++) printf " 00000000"; print ""}' vectors_in.dat > ../vectors.dat`
3. Simulate the ORIGINAL RTL with the benchmark tb in dump mode:
   `verilator --binary --timing -Wno-WIDTH -Wno-UNUSED -Wno-DECLFILENAME +define+DUMP_Y --top-module tb -o sim ../context/starting_point.v ../tb.sv`
   and collect the `Y xx xxxxxxxx` lines (ignore the placeholder-mismatch errors).
4. Merge: replace the placeholder column with the dumped outputs (64 per block,
   by row-major index using the dumped index field) -> `../vectors.dat`. Re-run without DUMP_Y -> PASS.

The first replay uses the original 2/3/4-clock gaps and supplies the single set of
`DUMP_Y` lines. The second uses the same blocks with a fixed xorshift seed,
2–101 cycle gaps, directed lengths including 32, 33 and 64, and image starts
both immediately after drain and after extra idle clocks. Each replay checks
valid on every clock after reset. The reference emits beat k at T+87+k, where T
is the first input edge of the block. The result count in `TB_SUMMARY` counts
checked clocks, including idle clocks.
