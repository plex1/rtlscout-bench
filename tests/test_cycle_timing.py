"""Exercise the actual scoreboards with the upstream RTL and one-cycle timing faults."""
import shutil
import subprocess

import pytest

from conftest import REPO


pytestmark = pytest.mark.skipif(not shutil.which("verilator"), reason="requires Verilator with --timing")


def simulate(tmp_path, name, source, wiring, fault):
    bench = REPO / "benchmarks" / name
    shutil.copy(bench / "vectors.dat", tmp_path)
    tb = (bench / "tb.sv").read_text()
    for old, new in wiring.items():
        assert tb.count(old) == 1
        tb = tb.replace(old, new)
    # Insert the fault only on the DUT side. Keep the original reference and checker.
    (tmp_path / "tb.sv").write_text(tb.replace("endmodule", fault + "\nendmodule", 1))
    subprocess.run(["verilator", "--binary", "--timing", "-Wno-fatal", "--top-module", "tb",
                    str(bench / "context" / source), "tb.sv", "-j", "4"], cwd=tmp_path, check=True)

    def run(*args):
        return subprocess.run(["obj_dir/Vtb", *args], cwd=tmp_path, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True)
    good = run()
    assert good.returncode == 0 and "PASS" in good.stdout and " errors=0" in good.stdout, good.stdout
    return run


def test_jpeg_timing(tmp_path):
    run = simulate(tmp_path, "jpeg_idct_2d_verilog", "starting_point.v", {
        ".outport_valid_o(outport_valid)": ".outport_valid_o(v)",
        ".outport_idx_o(outport_idx)": ".outport_idx_o(i_raw)",
        ".outport_data_o(outport_data)": ".outport_data_o(y_raw)",
    }, """
    logic v, v_q, restarted, seen_start;
    logic [5:0] i_raw, i_q;
    logic [31:0] y_raw, y_q;
    int gap;
    logic long_gap;
    always @(posedge clk) begin
      {v_q, i_q, y_q} <= {v, i_raw, y_raw};
      if (rst) begin
        seen_start <= 0; restarted <= 0; gap <= 0; long_gap <= 0;
      end else if (img_start) begin
        restarted <= seen_start; seen_start <= 1; gap <= 0;
      end else if (inport_valid) begin
        if (gap == 64) long_gap <= 1;
        gap <= 0;
      end else gap <= gap + 1;
    end
    wire late = $test$plusargs("late");
    assign outport_valid = late ? v_q : v;
    assign outport_idx = late ? i_q : i_raw ^ {5'b0, restarted && $test$plusargs("index")};
    assign outport_data = late ? y_q : y_raw ^ {31'b0, long_gap && $test$plusargs("data")};
    """)
    for flag, message in [("+late", "valid=0 expected=1"), ("+index", "expected_idx="), ("+data", " data=")]:
        bad = run(flag)
        assert bad.returncode and "TB_ERROR" in bad.stdout and message in bad.stdout, bad.stdout


def test_alu_rejects_registered_result(tmp_path):
    run = simulate(tmp_path, "cv32e40p_alu_verilog", "starting_point.sv",
                   {".result_o(result_o)": ".result_o(raw_y)"}, """
    logic [31:0] raw_y, y_q;
    always @(posedge clk) if (enable_i) y_q <= raw_y;
    bit late;
    initial late = $test$plusargs("late");
    assign result_o = (late && !is_div(op)) ? y_q : raw_y;
    """)
    bad = run("+late")
    assert bad.returncode and "TB_COMB_ERROR" in bad.stdout, bad.stdout
