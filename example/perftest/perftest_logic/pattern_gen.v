//-------------------------------------------------------------------------
// pattern_gen.v
//
// Parameterizable pattern generator for bus testing.
//
// DATA_PATTERN:
//    000 - Counter, starting at 0.
//    001 - LFSR, seeded with incrementing bytes.
//          Uses maximal-length polynomial.
//          Supported WIDTH values: 8, 32, 64, 128
//    010 - Walking 1's
//    011 - Walking 0's
//    100 - Hammer (alternating 1's and 0's on the data bus)
//    101 - Neighbor (hammer, but with a single 0 at all times)
//    110 - Half A's and half 5's
//    111 - Fixed pattern (user-provided)
//
// WIDTH:
//    Data bus width parameter. Because the LFSR mode (001) only supports
//    WIDTH = 8, 32, 64, or 128, the module as a whole is limited to
//    these WIDTH values.
//
// Copyright (c) 2026 Opal Kelly Incorporated
//-------------------------------------------------------------------------

`timescale 1ps/1ps
`default_nettype none

module pattern_gen #(
    parameter integer WIDTH = 32
)(
    input  wire                 clk,
    input  wire                 reset,
    input  wire                 enable,
    input  wire [2:0]           mode,
    input  wire [WIDTH-1:0]     fixed_pattern,
    output wire [WIDTH-1:0]     dout
);

//-------------------------------------------------------------------------
// Width validation - only 8, 32, 64, 128 are supported due to LFSR mode
//-------------------------------------------------------------------------
initial begin
    if (WIDTH != 8 && WIDTH != 32 && WIDTH != 64 && WIDTH != 128) begin
        $error("Error: WIDTH must be 8, 32, 64, or 128 (instance %m)");
        $finish;
    end
end

reg  [WIDTH-1:0] preg, neighbor;
reg  [2:0]       mode_d;
reg              toggle;
integer          i;

assign dout = preg;

//-------------------------------------------------------------------------
// LFSR feedback: maximal-length polynomials per width
//
// NOTE: Indices are re-labeled to follow the LFSR convention where labeling
// starts at 1 on the left-hand side and increments rightward. The declaration
// `wire [1:WIDTH] lfsr_state;` implements this convention, and polynomial tap
// locations refer to these indices.
//
// 8-bit:   x^8   + x^6   + x^5   + x^4   + 1
// 32-bit:  x^32  + x^22  + x^2   + x^1   + 1
// 64-bit:  x^64  + x^63  + x^61  + x^60  + 1
// 128-bit: x^128 + x^126 + x^101 + x^99  + 1
//-------------------------------------------------------------------------
wire [1:WIDTH] lfsr_state;
assign lfsr_state = preg;

wire feedback;

generate
    if (WIDTH == 8) begin : lfsr_taps
        assign feedback = lfsr_state[8] ^ lfsr_state[6] ^ lfsr_state[5] ^ lfsr_state[4];
    end else if (WIDTH == 32) begin : lfsr_taps
        assign feedback = lfsr_state[32] ^ lfsr_state[22] ^ lfsr_state[2] ^ lfsr_state[1];
    end else if (WIDTH == 64) begin : lfsr_taps
        assign feedback = lfsr_state[64] ^ lfsr_state[63] ^ lfsr_state[61] ^ lfsr_state[60];
    end else begin : lfsr_taps  // WIDTH == 128
        assign feedback = lfsr_state[128] ^ lfsr_state[126] ^ lfsr_state[101] ^ lfsr_state[99];
    end
endgenerate

always @(posedge clk) begin
    if (reset) begin
        toggle   <= 1'b1;
        mode_d   <= mode;
        neighbor <= { {(WIDTH-1){1'b1}}, 1'b0 };        // all 1's except LSB=0
        case (mode)
            3'b000: preg <= {WIDTH{1'b0}};              // Counter
            3'b001: begin                               // LFSR
                for (i = 0; i < WIDTH/8; i = i + 1)
                    preg[i*8 +: 8] = i[7:0] + 1;
            end
            3'b010: preg <= {{(WIDTH-1){1'b0}}, 1'b1};  // Walking 1's
            3'b011: preg <= {{(WIDTH-1){1'b1}}, 1'b0};  // Walking 0's
            3'b100: preg <= {WIDTH{1'b0}};              // Hammer
            3'b101: preg <= {WIDTH{1'b0}};              // Neighbor
            3'b110: preg <= {{(WIDTH/8){4'hA}}, {(WIDTH/8){4'h5}}}; // Half A's and half 5's
            3'b111: preg <= fixed_pattern;              // Fixed pattern
            default: preg <= {WIDTH{1'b0}};
        endcase
    end else if (enable) begin
        toggle <= ~toggle;
        if (!toggle)
            neighbor <= {neighbor[WIDTH-2:0], neighbor[WIDTH-1]};

        case (mode_d)
            3'b000: preg <= preg + {{(WIDTH-1){1'b0}}, 1'b1};      // Counter
            3'b001: preg <= {feedback, lfsr_state[1:WIDTH-1]};     // LFSR
            3'b010: preg <= {preg[WIDTH-2:0], preg[WIDTH-1]};      // Walking 1's
            3'b011: preg <= {preg[WIDTH-2:0], preg[WIDTH-1]};      // Walking 0's
            3'b100: preg <= {WIDTH{toggle}};                       // Hammer
            3'b101: preg <= toggle ? neighbor : {WIDTH{1'b0}};     // Neighbor
            3'b110: preg <= {{(WIDTH/8){4'hA}}, {(WIDTH/8){4'h5}}}; // Half A's and half 5's
            3'b111: preg <= fixed_pattern;                         // Fixed pattern
            default: preg <= {WIDTH{1'b0}};
        endcase
    end
end

endmodule
`default_nettype wire
