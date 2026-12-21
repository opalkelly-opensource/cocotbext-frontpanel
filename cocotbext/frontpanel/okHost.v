// Copyright (c) 2026 Opal Kelly Incorporated

module okHost #
(
    // OMIT_SYSMON is unused in the simulation model. It is only included to
    // provide the exact same module interface as the synthesis module (drop-in replacement).
    parameter OMIT_SYSMON = 0,
    // Each AXI interface can be omitted to model a build that removes it.
    // 0 keeps the interface, 1 removes it. An omitted interface keeps its ports,
    // driven inactive, and returns error code -27 to a transfer or a reset.
    // The Python BFM reads these parameters from this instance. No logic here
    // selects on them.
    parameter OMIT_AXI_LITE = 0,
    parameter OMIT_AXI_FULL = 0,
    parameter OMIT_AXI_STREAM = 0,
    parameter integer SIM_BWMODE = 3,
    // Derived width parameters
    parameter integer S_AXIS_TDATA_WIDTH =
        (SIM_BWMODE == 1) ? 64  :
        (SIM_BWMODE == 2) ? 128 :
        (SIM_BWMODE == 3) ? 64  :
        (SIM_BWMODE == 4) ? 8   :
        (SIM_BWMODE == 5) ? 32  :
        (SIM_BWMODE == 6) ? 64  :
        (SIM_BWMODE == 7) ? 32  : 64,

    parameter integer M_AXIS_TDATA_WIDTH =
        (SIM_BWMODE == 1) ? 8   :
        (SIM_BWMODE == 2) ? 8   :
        (SIM_BWMODE == 3) ? 32  :
        (SIM_BWMODE == 4) ? 64  :
        (SIM_BWMODE == 5) ? 32  :
        (SIM_BWMODE == 6) ? 8   :
        (SIM_BWMODE == 7) ? 32  : 32,

    parameter integer M_AXI_DATA_WIDTH =
        (SIM_BWMODE == 1) ? 64  :
        (SIM_BWMODE == 2) ? 128 :
        (SIM_BWMODE == 3) ? 64  :
        (SIM_BWMODE == 4) ? 64  :
        (SIM_BWMODE == 5) ? 32  :
        (SIM_BWMODE == 6) ? 64  :
        (SIM_BWMODE == 7) ? 32  : 64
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
    output wire         axil_aresetn,

    output wire [95:0]  dna,
    output wire         dna_valid,
    output wire         board_ready,

    // okUHU, okUH, and okHU carry FrontPanel communication between the USB
    // controller and the FPGA in hardware. They play no role in simulation.
    inout  wire         okUHU,
    input  wire         okUH,
    output wire         okHU
);

assign dna         = 96'hA3_B50F_7C82_E619_D4A0_38F7;
assign dna_valid   = 1'b1;
assign board_ready = 1'b1;

localparam real CLK_FREQUENCY_MHZ =
    (SIM_BWMODE == 1) ? 160.00   :
    (SIM_BWMODE == 2) ? 156.25   :
    (SIM_BWMODE == 3) ? 156.25   :
    (SIM_BWMODE == 4) ? 125.00   :
    (SIM_BWMODE == 5) ? 160.00   :
    (SIM_BWMODE == 6) ? 125.00   :
    (SIM_BWMODE == 7) ? 125.00   : 160.00;

endmodule
