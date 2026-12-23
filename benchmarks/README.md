# The benchmark suite

`suite-v3` has five active Verilog tasks. JPEG checks exact output timing across gaps and image restarts.
The ALU checks combinational operations before the first rising edge and preserves divider handshake timing.

| directory | starting point | used by |
|---|---|---|
| `tpu_verilog/` | `context/starting_point.v`, the upstream RTL | every Verilog entry of the `tpu-*` tasks |
| `jpeg_idct_2d_verilog/` | `context/starting_point.v`, the upstream core_jpeg RTL (full 8x8 2-D IDCT: row pass, double-buffered corner-turn, column pass) | every Verilog entry of the `jpeg-*` tasks |
| `pdpu_dot16_pipe_verilog/` | `context/starting_point.v`, the upstream PDPU 16-lane posit dot-product unit, 5-stage pipeline | every Verilog entry of the `pdpu-*` tasks |
| `fpmul_f16_verilog/` | `context/starting_point.v`, a plain IEEE binary16 multiplier with subnormals, written for this suite; `golden/design.v` is kept as provenance (the task runs with `--skip-cec`) | every Verilog entry of the `fpmul-*` tasks |
| `cv32e40p_alu_verilog/` | `context/starting_point.sv`, the flattened upstream CV32E40P ALU | every Verilog entry of the `alu-*` tasks |
| `tpu_spire/` | `context/starting_point.py`, a Spire HDL port of the same design | every Spire HDL entry of the `tpu-*` tasks |

The two TPU directories share the testbench and vectors for the `tpu` benchmark of [LogikBench](https://github.com/zeroasiccorp/logikbench) (commit `e8c7c43`, MIT):
a weight-stationary 8x8 systolic matrix-multiply tile with 8-bit signed operands and 32-bit accumulators. See
`NOTICE` for what is taken from upstream and `LICENSE` for the upstream licence text.

## What a benchmark directory contains

| file | role |
|---|---|
| `description.txt` | the task statement the agent receives |
| `metadata.json` | name, top module, language, golden reference, and a `source` block with origin and licence |
| `tb.sv` | self-checking testbench using vectors or generated stimulus |
| `vectors.dat` | task-specific stimulus and expectations where used, e.g. one line per TPU cycle or JPEG block |
| `context/starting_point.*` | the design the agent starts from; also the baseline that scores are compared to |
| `_debug/` | not seen by the agent: upstream originals and what is needed to regenerate the vectors |

A benchmark directory is a pure input. How it is scored (cost metric, flags, timeouts) is decided by the `tasks`
section of `campaign_matrix.yaml`, not here.

## The vector file

`vectors.dat` has 6,782 cycles. Its first 830 lines are the original vector set (directed tiles, random tiles,
back-to-back streams, valid gaps, mid-drain weight reloads, a random soak); the rest was appended on 2026-08-26
(both valids high during a weight load, sign checkerboards, one-hot rows, a long protocol soak, dense throughput).
The generator is deterministic, so the stimulus half can be reproduced exactly:

```bash
cd benchmarks/tpu_verilog/_debug
python3 gen_stimuli.py                      # -> stimuli.txt, prints "6782 cycles"
cut -d' ' -f1-4 ../vectors.dat | cmp - stimuli.txt && echo identical
```

The expected-output half comes from simulating the upstream RTL in `orig/` with `tb_golden_dump.sv`;
`_debug/README.md` has the Verilator command. That file is the original derivation note from 2026-07-21 and still
speaks of 830 cycles in places; the numbers above are the current ones.
