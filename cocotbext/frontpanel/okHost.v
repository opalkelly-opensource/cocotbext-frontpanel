// Copyright (c) 2026 Opal Kelly Incorporated

module okHost #
(
    parameter integer MODE = 1,

    // Data-bus widths, derived from MODE.
    parameter integer S_AXIS_TDATA_WIDTH =
        (MODE == 1) ? 64  :
        (MODE == 2) ? 128 :
        (MODE == 3) ? 64  :
        (MODE == 4) ? 8   :
        (MODE == 5) ? 32  :
        (MODE == 6) ? 64  :
        (MODE == 7) ? 32  : 64,

    parameter integer M_AXIS_TDATA_WIDTH =
        (MODE == 1) ? 8   :
        (MODE == 2) ? 8   :
        (MODE == 3) ? 32  :
        (MODE == 4) ? 64  :
        (MODE == 5) ? 32  :
        (MODE == 6) ? 8   :
        (MODE == 7) ? 32  : 32,

    parameter integer M_AXI_DATA_WIDTH =
        (MODE == 1) ? 64  :
        (MODE == 2) ? 128 :
        (MODE == 3) ? 64  :
        (MODE == 4) ? 64  :
        (MODE == 5) ? 32  :
        (MODE == 6) ? 64  :
        (MODE == 7) ? 32  : 64
)
(
    output wire         aclk,

    input  wire [S_AXIS_TDATA_WIDTH-1:0]  s_axis_tdata,
    input  wire         s_axis_tvalid,
    output wire         s_axis_tready,

    output wire [M_AXIS_TDATA_WIDTH-1:0]  m_axis_tdata,
    output wire         m_axis_tvalid,
    input  wire         m_axis_tready,
    output wire         m_axis_tlast,

    output wire [63:0]  m_axi_awaddr,
    output wire [7:0]   m_axi_awlen,
    output wire [2:0]   m_axi_awsize,
    output wire [1:0]   m_axi_awburst,
    output wire [3:0]   m_axi_awcache,
    output wire [2:0]   m_axi_awprot,
    output wire         m_axi_awvalid,
    input  wire         m_axi_awready,
    output wire [M_AXI_DATA_WIDTH-1:0]    m_axi_wdata,
    output wire         m_axi_wlast,
    output wire         m_axi_wvalid,
    input  wire         m_axi_wready,
    input  wire [1:0]   m_axi_bresp,
    input  wire         m_axi_bvalid,
    output wire         m_axi_bready,
    output wire [63:0]  m_axi_araddr,
    output wire [7:0]   m_axi_arlen,
    output wire [2:0]   m_axi_arsize,
    output wire [1:0]   m_axi_arburst,
    output wire [3:0]   m_axi_arcache,
    output wire [2:0]   m_axi_arprot,
    output wire         m_axi_arvalid,
    input  wire         m_axi_arready,
    input  wire [M_AXI_DATA_WIDTH-1:0]    m_axi_rdata,
    input  wire [1:0]   m_axi_rresp,
    input  wire         m_axi_rlast,
    input  wire         m_axi_rvalid,
    output wire         m_axi_rready,

    output wire [63:0]  m_axil_awaddr,
    output wire [2:0]   m_axil_awprot,
    output wire         m_axil_awvalid,
    input  wire         m_axil_awready,
    output wire [31:0]  m_axil_wdata,
    output wire         m_axil_wvalid,
    input  wire         m_axil_wready,
    input  wire [1:0]   m_axil_bresp,
    input  wire         m_axil_bvalid,
    output wire         m_axil_bready,
    output wire [63:0]  m_axil_araddr,
    output wire [2:0]   m_axil_arprot,
    output wire         m_axil_arvalid,
    input  wire         m_axil_arready,
    input  wire [31:0]  m_axil_rdata,
    input  wire [1:0]   m_axil_rresp,
    input  wire         m_axil_rvalid,
    output wire         m_axil_rready,

    output wire         axis_aresetn,
    output wire         axi_aresetn,
    output wire         axil_aresetn
);

localparam real CLK_FREQUENCY_MHZ =
    (MODE == 1) ? 160.00   :
    (MODE == 2) ? 156.25   :
    (MODE == 3) ? 156.25   :
    (MODE == 4) ? 125.00   :
    (MODE == 5) ? 160.00   :
    (MODE == 6) ? 125.00   :
    (MODE == 7) ? 125.00   : 160.00;

endmodule
