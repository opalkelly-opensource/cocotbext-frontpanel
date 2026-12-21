//------------------------------------------------------------------------
// perftest_top.v
//
// Top-level design for performance testing. 
// Generates and verifies data patterns to test transfer integrity 
// and benchmark transfer speeds.
//
// Copyright (c) 2026 Opal Kelly Incorporated
//------------------------------------------------------------------------

`timescale 1ns / 1ps
`default_nettype none

module perftest_top #(
    parameter SIM_BWMODE = 3,
    parameter integer S_AXIS_DATA_WIDTH_BITS =
        (SIM_BWMODE == 1) ? 64  :
        (SIM_BWMODE == 2) ? 128 :
        (SIM_BWMODE == 3) ? 64  :
        (SIM_BWMODE == 4) ? 8   :
        (SIM_BWMODE == 5) ? 32  :
        (SIM_BWMODE == 6) ? 64  :
        (SIM_BWMODE == 7) ? 32  : 64,
    parameter integer M_AXIS_DATA_WIDTH_BITS =
        (SIM_BWMODE == 1) ? 8   :
        (SIM_BWMODE == 2) ? 8   :
        (SIM_BWMODE == 3) ? 32  :
        (SIM_BWMODE == 4) ? 64  :
        (SIM_BWMODE == 5) ? 32  :
        (SIM_BWMODE == 6) ? 8   :
        (SIM_BWMODE == 7) ? 32  : 32,
    parameter integer AXI_DATA_WIDTH_BITS =
        (SIM_BWMODE == 1) ? 64  :
        (SIM_BWMODE == 2) ? 128 :
        (SIM_BWMODE == 3) ? 64  :
        (SIM_BWMODE == 4) ? 64  :
        (SIM_BWMODE == 5) ? 32  :
        (SIM_BWMODE == 6) ? 64  :
        (SIM_BWMODE == 7) ? 32  : 64
)();

wire        aclk;
wire        axis_aresetn;
wire        axi_aresetn;
wire        axil_aresetn;

wire [63:0] axil_awaddr;
wire [2:0]  axil_awprot;
wire        axil_awvalid;
wire        axil_awready;
wire [31:0] axil_wdata;
wire        axil_wvalid;
wire        axil_wready;
wire [1:0]  axil_bresp;
wire        axil_bvalid;
wire        axil_bready;
wire [63:0] axil_araddr;
wire [2:0]  axil_arprot;
wire        axil_arvalid;
wire        axil_arready;
wire [31:0] axil_rdata;
wire [1:0]  axil_rresp;
wire        axil_rvalid;
wire        axil_rready;

wire [63:0] axi_awaddr;
wire [7:0]  axi_awlen;
wire [2:0]  axi_awsize;
wire [1:0]  axi_awburst;
wire [3:0]  axi_awcache;
wire [2:0]  axi_awprot;
wire        axi_awvalid;
wire        axi_awready;
wire [AXI_DATA_WIDTH_BITS-1:0] axi_wdata;
wire        axi_wlast;
wire        axi_wvalid;
wire        axi_wready;
wire [1:0]  axi_bresp;
wire        axi_bvalid;
wire        axi_bready;
wire [63:0] axi_araddr;
wire [7:0]  axi_arlen;
wire [2:0]  axi_arsize;
wire [1:0]  axi_arburst;
wire [3:0]  axi_arcache;
wire [2:0]  axi_arprot;
wire        axi_arvalid;
wire        axi_arready;
wire [AXI_DATA_WIDTH_BITS-1:0] axi_rdata;
wire [1:0]  axi_rresp;
wire        axi_rlast;
wire        axi_rvalid;
wire        axi_rready;

wire [S_AXIS_DATA_WIDTH_BITS-1:0] axis_out_tdata;
wire                              axis_out_tvalid;
wire                              axis_out_tready;

wire [M_AXIS_DATA_WIDTH_BITS-1:0] axis_in_tdata;
wire                              axis_in_tvalid;
wire                              axis_in_tready;

perftest_core #(
    .M_AXIS_DATA_WIDTH_BITS(M_AXIS_DATA_WIDTH_BITS),
    .S_AXIS_DATA_WIDTH_BITS(S_AXIS_DATA_WIDTH_BITS),
    .AXI_DATA_WIDTH_BITS(AXI_DATA_WIDTH_BITS)
) perftest_core_i (
    .aclk(aclk),
    .axis_aresetn(axis_aresetn),
    .axi_aresetn(axi_aresetn),
    .axil_aresetn(axil_aresetn),

    .s_axil_awaddr(axil_awaddr),
    .s_axil_awprot(axil_awprot),
    .s_axil_awvalid(axil_awvalid),
    .s_axil_awready(axil_awready),
    .s_axil_wdata(axil_wdata),
    .s_axil_wvalid(axil_wvalid),
    .s_axil_wready(axil_wready),
    .s_axil_bresp(axil_bresp),
    .s_axil_bvalid(axil_bvalid),
    .s_axil_bready(axil_bready),
    .s_axil_araddr(axil_araddr),
    .s_axil_arprot(axil_arprot),
    .s_axil_arvalid(axil_arvalid),
    .s_axil_arready(axil_arready),
    .s_axil_rdata(axil_rdata),
    .s_axil_rresp(axil_rresp),
    .s_axil_rvalid(axil_rvalid),
    .s_axil_rready(axil_rready),

    .s_axi_awaddr(axi_awaddr),
    .s_axi_awlen(axi_awlen),
    .s_axi_awsize(axi_awsize),
    .s_axi_awburst(axi_awburst),
    .s_axi_awcache(axi_awcache),
    .s_axi_awprot(axi_awprot),
    .s_axi_awvalid(axi_awvalid),
    .s_axi_awready(axi_awready),
    .s_axi_wdata(axi_wdata),
    .s_axi_wlast(axi_wlast),
    .s_axi_wvalid(axi_wvalid),
    .s_axi_wready(axi_wready),
    .s_axi_bresp(axi_bresp),
    .s_axi_bvalid(axi_bvalid),
    .s_axi_bready(axi_bready),
    .s_axi_araddr(axi_araddr),
    .s_axi_arlen(axi_arlen),
    .s_axi_arsize(axi_arsize),
    .s_axi_arburst(axi_arburst),
    .s_axi_arcache(axi_arcache),
    .s_axi_arprot(axi_arprot),
    .s_axi_arvalid(axi_arvalid),
    .s_axi_arready(axi_arready),
    .s_axi_rdata(axi_rdata),
    .s_axi_rresp(axi_rresp),
    .s_axi_rlast(axi_rlast),
    .s_axi_rvalid(axi_rvalid),
    .s_axi_rready(axi_rready),

    .m_axis_tdata(axis_out_tdata),
    .m_axis_tvalid(axis_out_tvalid),
    .m_axis_tready(axis_out_tready),

    .s_axis_tdata(axis_in_tdata),
    .s_axis_tvalid(axis_in_tvalid),
    .s_axis_tready(axis_in_tready),

    .led()
);

okHost #(
    .SIM_BWMODE(SIM_BWMODE)
) okHost_i (
    .aclk(aclk),

    .s_axis_tdata(axis_out_tdata),
    .s_axis_tvalid(axis_out_tvalid),
    .s_axis_tready(axis_out_tready),

    .m_axis_tdata(axis_in_tdata),
    .m_axis_tvalid(axis_in_tvalid),
    .m_axis_tready(axis_in_tready),
    .m_axis_tlast(),

    .m_axi_awaddr(axi_awaddr),
    .m_axi_awlen(axi_awlen),
    .m_axi_awsize(axi_awsize),
    .m_axi_awburst(axi_awburst),
    .m_axi_awcache(axi_awcache),
    .m_axi_awprot(axi_awprot),
    .m_axi_awvalid(axi_awvalid),
    .m_axi_awready(axi_awready),
    .m_axi_wdata(axi_wdata),
    .m_axi_wlast(axi_wlast),
    .m_axi_wvalid(axi_wvalid),
    .m_axi_wready(axi_wready),
    .m_axi_bresp(axi_bresp),
    .m_axi_bvalid(axi_bvalid),
    .m_axi_bready(axi_bready),
    .m_axi_araddr(axi_araddr),
    .m_axi_arlen(axi_arlen),
    .m_axi_arsize(axi_arsize),
    .m_axi_arburst(axi_arburst),
    .m_axi_arcache(axi_arcache),
    .m_axi_arprot(axi_arprot),
    .m_axi_arvalid(axi_arvalid),
    .m_axi_arready(axi_arready),
    .m_axi_rdata(axi_rdata),
    .m_axi_rresp(axi_rresp),
    .m_axi_rlast(axi_rlast),
    .m_axi_rvalid(axi_rvalid),
    .m_axi_rready(axi_rready),

    .m_axil_awaddr(axil_awaddr),
    .m_axil_awprot(axil_awprot),
    .m_axil_awvalid(axil_awvalid),
    .m_axil_awready(axil_awready),
    .m_axil_wdata(axil_wdata),
    .m_axil_wvalid(axil_wvalid),
    .m_axil_wready(axil_wready),
    .m_axil_bresp(axil_bresp),
    .m_axil_bvalid(axil_bvalid),
    .m_axil_bready(axil_bready),
    .m_axil_araddr(axil_araddr),
    .m_axil_arprot(axil_arprot),
    .m_axil_arvalid(axil_arvalid),
    .m_axil_arready(axil_arready),
    .m_axil_rdata(axil_rdata),
    .m_axil_rresp(axil_rresp),
    .m_axil_rvalid(axil_rvalid),
    .m_axil_rready(axil_rready),

    .axis_aresetn(axis_aresetn),
    .axi_aresetn(axi_aresetn),
    .axil_aresetn(axil_aresetn)
);

endmodule
`default_nettype wire
