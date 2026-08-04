//------------------------------------------------------------------------
// perftest_logic.v
//
// Main performance test logic.
// Generates and checks AXI and AXI-Stream traffic patterns.
//
// Copyright (c) 2026 Opal Kelly Incorporated
//------------------------------------------------------------------------

`timescale 1ns / 1ps
`default_nettype none

module perftest_logic #(
    parameter M_AXIS_DATA_WIDTH_BITS = 8,
    parameter S_AXIS_DATA_WIDTH_BITS = 128,
    parameter AXI_DATA_WIDTH_BITS    = 128
) (
    input  wire                      aclk,
    input  wire                      axi_aresetn,
    input  wire                      axis_aresetn,

    input  wire                      reset,
    input  wire [2:0]                pattern,
    input  wire [31:0]               fixed_pattern,
    input  wire                      throttle_set,
    input  wire [31:0]               throttle_set_value,
    output wire [31:0]               error_count_stream_in,
    output wire [31:0]               error_count_full_in,

    input  wire [63:0]               s_axi_awaddr,
    input  wire [7:0]                s_axi_awlen,
    input  wire [2:0]                s_axi_awsize,
    input  wire [1:0]                s_axi_awburst,
    input  wire [3:0]                s_axi_awcache,
    input  wire [2:0]                s_axi_awprot,
    input  wire                      s_axi_awvalid,
    output wire                      s_axi_awready,
    input  wire [AXI_DATA_WIDTH_BITS-1:0] s_axi_wdata,
    input  wire                      s_axi_wlast,
    input  wire                      s_axi_wvalid,
    output wire                      s_axi_wready,
    output wire [1:0]                s_axi_bresp,
    output wire                      s_axi_bvalid,
    input  wire                      s_axi_bready,
    input  wire [63:0]               s_axi_araddr,
    input  wire [7:0]                s_axi_arlen,
    input  wire [2:0]                s_axi_arsize,
    input  wire [1:0]                s_axi_arburst,
    input  wire [3:0]                s_axi_arcache,
    input  wire [2:0]                s_axi_arprot,
    input  wire                      s_axi_arvalid,
    output wire                      s_axi_arready,
    output wire [AXI_DATA_WIDTH_BITS-1:0] s_axi_rdata,
    output wire [1:0]                s_axi_rresp,
    output wire                      s_axi_rlast,
    output wire                      s_axi_rvalid,
    input  wire                      s_axi_rready,

    output wire [S_AXIS_DATA_WIDTH_BITS-1:0] m_axis_tdata,
    output wire                      m_axis_tvalid,
    input  wire                      m_axis_tready,

    input  wire [M_AXIS_DATA_WIDTH_BITS-1:0] s_axis_tdata,
    input  wire                      s_axis_tvalid,
    output wire                      s_axis_tready,

    output wire [3:0]                led
);

assign led[0] = |error_count_stream_in;
assign led[1] = |error_count_full_in;

axi_full_checker #(
    .DATA_WIDTH(AXI_DATA_WIDTH_BITS)
) axi_full_checker_i (
    .aclk(aclk),
    .aresetn(axi_aresetn),

    .reset(reset),
    .pattern(pattern),
    .fixed_pattern(fixed_pattern),
    .throttle_set(throttle_set),
    .throttle_set_value(throttle_set_value),
    .error_count(error_count_full_in),

    .s_axi_awaddr(s_axi_awaddr),
    .s_axi_awlen(s_axi_awlen),
    .s_axi_awsize(s_axi_awsize),
    .s_axi_awburst(s_axi_awburst),
    .s_axi_awcache(s_axi_awcache),
    .s_axi_awprot(s_axi_awprot),
    .s_axi_awvalid(s_axi_awvalid),
    .s_axi_awready(s_axi_awready),
    .s_axi_wdata(s_axi_wdata),
    .s_axi_wlast(s_axi_wlast),
    .s_axi_wvalid(s_axi_wvalid),
    .s_axi_wready(s_axi_wready),
    .s_axi_bresp(s_axi_bresp),
    .s_axi_bvalid(s_axi_bvalid),
    .s_axi_bready(s_axi_bready)
);

axi_full_generator #(
    .DATA_WIDTH(AXI_DATA_WIDTH_BITS)
) axi_full_generator_i (
    .aclk(aclk),
    .aresetn(axi_aresetn),

    .reset(reset),
    .pattern(pattern),
    .fixed_pattern(fixed_pattern),
    .throttle_set(throttle_set),
    .throttle_set_value(throttle_set_value),

    .s_axi_araddr(s_axi_araddr),
    .s_axi_arlen(s_axi_arlen),
    .s_axi_arsize(s_axi_arsize),
    .s_axi_arburst(s_axi_arburst),
    .s_axi_arcache(s_axi_arcache),
    .s_axi_arprot(s_axi_arprot),
    .s_axi_arvalid(s_axi_arvalid),
    .s_axi_arready(s_axi_arready),
    .s_axi_rdata(s_axi_rdata),
    .s_axi_rresp(s_axi_rresp),
    .s_axi_rlast(s_axi_rlast),
    .s_axi_rvalid(s_axi_rvalid),
    .s_axi_rready(s_axi_rready)
);

axi_stream_generator #(
    .DATA_WIDTH(S_AXIS_DATA_WIDTH_BITS)
) axi_stream_generator_i (
    .aclk(aclk),
    .aresetn(axis_aresetn),

    .reset(reset),
    .pattern(pattern),
    .fixed_pattern(fixed_pattern),
    .throttle_set(throttle_set),
    .throttle_set_value(throttle_set_value),

    .m_axis_tdata(m_axis_tdata),
    .m_axis_tvalid(m_axis_tvalid),
    .m_axis_tready(m_axis_tready)
);

axi_stream_checker #(
    .DATA_WIDTH(M_AXIS_DATA_WIDTH_BITS)
) axi_stream_checker_i (
    .aclk(aclk),
    .aresetn(axis_aresetn),

    .reset(reset),
    .pattern(pattern),
    .fixed_pattern(fixed_pattern),
    .throttle_set(throttle_set),
    .throttle_set_value(throttle_set_value),
    .error_count(error_count_stream_in),

    .s_axis_tdata(s_axis_tdata),
    .s_axis_tvalid(s_axis_tvalid),
    .s_axis_tready(s_axis_tready)
);

endmodule
`default_nettype wire
