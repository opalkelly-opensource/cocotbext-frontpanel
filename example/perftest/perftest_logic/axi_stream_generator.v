//------------------------------------------------------------------------
// axi_stream_generator.v
//
// AXI Stream source that generates data patterns for verification.
//
// Copyright (c) 2026 Opal Kelly Incorporated
//------------------------------------------------------------------------


`timescale 1ns / 1ps
`default_nettype none

module axi_stream_generator #(
    parameter DATA_WIDTH = 128
)(
    input  wire                   aclk,
    input  wire                   aresetn,

    input  wire                   reset,
    input  wire [2:0]             pattern,
    input  wire [31:0]            fixed_pattern,
    input  wire                   throttle_set,
    input  wire [31:0]            throttle_set_value,

    output wire [DATA_WIDTH-1:0]  m_axis_tdata,
    output reg                    m_axis_tvalid,
    input  wire                   m_axis_tready
);

localparam FIXED_PATTERN_REPEAT = (DATA_WIDTH + 31) / 32;
wire [DATA_WIDTH-1:0] fixed_pattern_extended;
assign fixed_pattern_extended = {FIXED_PATTERN_REPEAT{fixed_pattern}};

reg [31:0] throttle;

// Combined resets (interface reset OR software reset)
wire aresetn_combined = aresetn & ~reset;

pattern_gen #(
    .WIDTH(DATA_WIDTH)
) pattern_gen_i (
    .clk           (aclk),
    .reset         (~aresetn_combined),
    .enable        (m_axis_tvalid && m_axis_tready),
    .mode          (pattern),
    .fixed_pattern (fixed_pattern_extended[DATA_WIDTH-1:0]),
    .dout          (m_axis_tdata)
);

// The throttle bitmap is a transfer cadence: a 0 bit inserts one idle cycle, a
// 1 bit presents one transfer. It advances one bit per idle cycle and per
// transfer.
always @(posedge aclk) begin
    if (~aresetn_combined) begin
        throttle      <= throttle_set_value;
        m_axis_tvalid <= 1'b0;
    end else begin
        // TVALID, once asserted, remains asserted until the handshake occurs.
        m_axis_tvalid <= m_axis_tvalid && !m_axis_tready;

        if (throttle_set) begin
            throttle <= throttle_set_value;
        end else if (m_axis_tready || !m_axis_tvalid) begin
            throttle      <= {throttle[0], throttle[31:1]};
            m_axis_tvalid <= throttle[0];
        end
    end
end

endmodule
`default_nettype wire
