// Self-checking testbench for jpeg_idct_2d — the full 8x8 2-D IDCT
// (x-pass -> transpose -> y-pass) of ultraembedded/core_jpeg.
// Reads vectors.dat: one line per 8x8 block = 64 input coefficients (16-bit
// signed, 4 hex digits, row-major c[row][col]) followed by 64 expected outputs
// (32-bit, 8 hex digits, in ROW-MAJOR pixel order — outputs are matched via
// outport_idx_o, which labels each streamed value with its row-major position).
//
// Drive protocol: identical to the jpeg_idct_x benchmark (the upstream block
// serializer's fixed schedule): per row 8 back-to-back valid beats idx=0..7,
// EVEN coefficient set (c0,c2,c4,c6) at idx in {0,2,5,7}, ODD set (c1,c3,c5,c7)
// at idx in {1,3,4,6}; 8 rows back-to-back per 64-beat block; >= 2 idle cycles
// between blocks (valid=0, idx=0, data=0).
//
// Output contract (fixed schedule): 64 values per block streamed on
// outport_valid_o; the k-th value of a block carries
// outport_idx_o == {k[2:0], k[5:3]} (the y-pass un-transpose permutation) and
// must equal the expected output at that row-major position. Comparison is
// EXACT (integer outputs). Each valid input beat schedules one output 87 clocks later.
module tb;
  int total_checks;
  int total_errors;

  logic        clk;
  logic        rst;
  logic        img_start;
  logic        inport_valid;
  logic [15:0] inport_data0, inport_data1, inport_data2, inport_data3;
  logic [2:0]  inport_idx;
  logic        outport_valid;
  logic [31:0] outport_data;
  logic [5:0]  outport_idx;

  jpeg_idct_2d dut (
    .clk(clk), .rst(rst),
    .img_start_i(img_start), .img_end_i(1'b0),
    .inport_valid_i(inport_valid),
    .inport_data0_i(inport_data0), .inport_data1_i(inport_data1),
    .inport_data2_i(inport_data2), .inport_data3_i(inport_data3),
    .inport_idx_i(inport_idx),
    .outport_valid_o(outport_valid),
    .outport_data_o(outport_data),
    .outport_idx_o(outport_idx)
  );

  initial clk = 1'b0;
  always #5 clk = ~clk;

  // ---- load vectors.dat: flat token stream, 128 tokens per block ----------
  localparam MAX_BLOCKS = 1024;
  logic [15:0] coeffs [0:MAX_BLOCKS*64-1];
  logic [31:0] expy   [0:MAX_BLOCKS*64-1];
  int num_blocks;

  task automatic load_vectors;
    int fd, rc, n;
    logic [31:0] tok;
    logic [31:0] flat [0:MAX_BLOCKS*128-1];
    fd = $fopen("vectors.dat", "r");
    if (fd == 0) begin
      $display("ERROR: cannot open vectors.dat");
      $fatal(1);
    end
    n = 0;
    while (!$feof(fd)) begin
      rc = $fscanf(fd, "%h", tok);
      if (rc == 1) begin
        flat[n] = tok;
        n = n + 1;
      end
    end
    $fclose(fd);
    num_blocks = n / 128;
    if (num_blocks == 0 || num_blocks * 128 != n)
      $fatal(1, "Invalid JPEG vector file (%0d tokens)", n);
    for (int b = 0; b < num_blocks; b++)
      for (int i = 0; i < 64; i++) begin
        coeffs[b*64+i] = flat[b*128+i][15:0];
        expy[b*64+i]   = flat[b*128+64+i];
      end
  endtask

  // ---- output checker -------------------------------------------------------
  // The reference emits a continuous 64-cycle burst starting 87 clocks after
  // the first beat. Drive the scoreboard from input timing even if the DUT
  // drops, inserts or delays a beat. Ignore index/data only on invalid cycles.
  localparam int LATENCY = 87;
  logic [LATENCY-1:0] valid_pipe;
  int expected_count;
  always @(posedge clk) begin
    logic [5:0] k, idx;
    int b;
    #1;
    if (rst) begin
      valid_pipe = '0;
      expected_count = 0;
    end else begin
      total_checks++;
      k = expected_count[5:0];
      idx = {k[2:0], k[5:3]};
      b = (expected_count / 64) % num_blocks;
      if (outport_valid !== valid_pipe[LATENCY-1]) begin
        if (total_errors < 10)
          $display("TB_ERROR cycle=%0d valid=%b expected=%b block=%0d out=%0d",
                   total_checks, outport_valid, valid_pipe[LATENCY-1], b, k);
        total_errors++;
      end else if (valid_pipe[LATENCY-1] &&
                   (outport_idx !== idx || outport_data !== expy[b*64+int'(idx)])) begin
        if (total_errors < 10)
          $display("TB_ERROR cycle=%0d block=%0d idx=%0d expected_idx=%0d data=%08x expected=%08x",
                   total_checks, b, outport_idx, idx, outport_data, expy[b*64+int'(idx)]);
        total_errors++;
      end
      if (valid_pipe[LATENCY-1]) begin
`ifdef DUMP_Y
        if (expected_count < num_blocks*64) $display("Y %02x %08x", outport_idx, outport_data);
`endif
        expected_count++;
      end
      valid_pipe = {valid_pipe[LATENCY-2:0], inport_valid};
    end
  end

  // ---- driver ----------------------------------------------------------------
  task automatic drive_beat(input logic valid, input logic [2:0] kk,
                            input logic [15:0] d0, d1, d2, d3);
    @(negedge clk);
    inport_valid = valid;
    inport_idx   = kk;
    inport_data0 = d0;
    inport_data1 = d1;
    inport_data2 = d2;
    inport_data3 = d3;
  endtask

  task automatic idle(input int n);
    repeat (n) drive_beat(0, 0, 0, 0, 0, 0);
  endtask

  // Only re-arm after every output of the previous image is due.
  task automatic start_image();
    idle(1);
    img_start = 1;
    idle(1);
    img_start = 0;
  endtask

  task automatic send_block(input int b);
    int i;
    for (int r = 0; r < 8; r++) begin
      for (int kb = 0; kb < 8; kb++) begin
        i = b*64 + r*8 + ((kb == 1 || kb == 3 || kb == 4 || kb == 6) ? 1 : 0);
        drive_beat(1, kb[2:0], coeffs[i], coeffs[i+2], coeffs[i+4], coeffs[i+6]);
      end
    end
  endtask

  initial begin
    int unsigned seed;
    seed = 32'h1dc7_2026;
    total_checks = 0;
    total_errors = 0;
    rst = 1;
    img_start = 0;
    inport_valid = 0;
    inport_idx = 0;
    inport_data0 = 0; inport_data1 = 0; inport_data2 = 0; inport_data3 = 0;
    load_vectors();
    repeat (4) @(negedge clk);
    rst = 0;

    // Keep the original dense stream. Then replay the same coefficients
    // with long gaps, boundary cases and independent images.
    start_image();
    for (int b = 0; b < num_blocks; b++) begin
      send_block(b);
      if (b+1 < num_blocks) idle(2 + b%3);
    end
    idle(LATENCY);
    start_image();
    for (int b = 0; b < num_blocks; b++) begin
      send_block(b);
      if (b+1 < num_blocks) begin
        seed = seed ^ (seed << 13);
        seed = seed ^ (seed >> 17);
        seed = seed ^ (seed << 5);
        case (b % 32)
          0: idle(2);
          1: idle(32);
          2: idle(33);
          3: idle(64);
          4: begin
            idle(LATENCY);  // img_start on the very next clock after output 63
            start_image();
          end
          5: begin
            idle(LATENCY + 1 + seed%32);
            start_image();
          end
          default: idle(2 + seed%100);
        endcase
      end
    end
    idle(400);
    @(negedge clk);
    if (expected_count != 2*num_blocks*64)
      $fatal(1, "TB_HARNESS_ERROR expected %0d outputs, scheduled %0d", 2*num_blocks*64, expected_count);
    $display("TB_SUMMARY total=%0d errors=%0d", total_checks, total_errors);
    if (total_errors != 0) $fatal(1, "FAIL");
    $display("PASS");
    $finish;
  end
endmodule
