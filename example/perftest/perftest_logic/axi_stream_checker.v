//------------------------------------------------------------------------
// axi_stream_checker.v
//
// AXI Stream sink that checks incoming data against expected patterns.
//
// Copyright (c) 2026 Opal Kelly Incorporated
//------------------------------------------------------------------------


`timescale 1ns / 1ps
`default_nettype none

module axi_stream_checker #(
    parameter DATA_WIDTH = 8
)(
    input  wire                   aclk,
    input  wire                   aresetn,

    input  wire                   reset,
    input  wire [2:0]             pattern,
    input  wire [31:0]            fixed_pattern,
    input  wire                   throttle_set,
    input  wire [31:0]            throttle_set_value,

    input  wire [DATA_WIDTH-1:0]  s_axis_tdata,
    input  wire                   s_axis_tvalid,
    output reg                    s_axis_tready,

    output reg  [31:0]            error_count
);

localparam FIXED_PATTERN_REPEAT = (DATA_WIDTH + 31) / 32;
wire [DATA_WIDTH-1:0] fixed_pattern_extended;
assign fixed_pattern_extended = {FIXED_PATTERN_REPEAT{fixed_pattern}};

wire [DATA_WIDTH-1:0] pg_dout;
reg  [31:0]           throttle;

// Combined resets (interface reset OR software reset)
wire aresetn_combined = aresetn & ~reset;

pattern_gen #(
    .WIDTH(DATA_WIDTH)
) pattern_gen_i (
    .clk           (aclk),
    .reset         (~aresetn_combined),
    .enable        (s_axis_tvalid && s_axis_tready),
    .mode          (pattern),
    .fixed_pattern (fixed_pattern_extended[DATA_WIDTH-1:0]),
    .dout          (pg_dout)
);

// The throttle bitmap is a transfer cadence: a 0 bit deasserts TREADY for one
// cycle, a 1 bit asserts TREADY for one transfer. It advances one bit per idle
// cycle and per transfer.
always @(posedge aclk) begin
    if (~aresetn_combined) begin
        error_count   <= 32'd0;
        throttle      <= throttle_set_value;
        s_axis_tready <= 1'b0;
    end else begin
        // TREADY, once asserted, remains asserted until the handshake occurs.
        s_axis_tready <= s_axis_tready && !s_axis_tvalid;

        if (throttle_set) begin
            throttle <= throttle_set_value;
        end else if (s_axis_tvalid || !s_axis_tready) begin
            throttle      <= {throttle[0], throttle[31:1]};
            s_axis_tready <= throttle[0];
        end

        if (s_axis_tvalid && s_axis_tready) begin
            if (s_axis_tdata != pg_dout) begin
                error_count <= error_count + 1'b1;
            end
        end
    end
end

endmodule
`default_nettype wire
