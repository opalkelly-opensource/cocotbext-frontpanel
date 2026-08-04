//------------------------------------------------------------------------
// perftest_csr.v
//
// Control and status register block.
//
// Copyright (c) 2026 Opal Kelly Incorporated
//------------------------------------------------------------------------
//
// Register Map (addresses shown as lower 32 bits of 64-bit address)
//
//  Address     Name               Bits          Access   Description
//  ----------  -----------------  ------------- -------  --------------------------------
//  0x0000_0000 CTRL               [0]           R/W      Reset (active high)
//                                 [1]           R/W      Throttle set
//                                 [4:2]         R/W      Pattern mode
//                                                          000 - Counter, starting at 0.
//                                                          001 - LFSR
//                                                          010 - Walking 1's
//                                                          011 - Walking 0's
//                                                          100 - Hammer (alternating 1's and 0's on the data bus)
//                                                          101 - Neighbor (hammer, but with a single 0 at all times)
//                                                          110 - Half A's and half 5's
//                                                          111 - Fixed pattern (user-provided)
//                                 [31:5]        R/W      Reserved
//
//  0x0000_0004 THROTTLE_VALUE     [31:0]        R/W      Throttle set value
//
//  0x0000_0008 FIXED_PATTERN      [31:0]        R/W      Fixed pattern data
//
//  0x0000_0020 ERR_STREAM         [31:0]        RO       Error count from AXI-Stream checker
//
//  0x0000_0024 ERR_FULL           [31:0]        RO       Error count from AXI-Full checker
//
//  0x0000_0028 ERR_LITE           [31:0]        RO       Error count from AXI-Lite checker
//
//  0x0000_002C CAPABILITY         [31:0]        RO       Capability/version identifier
//
//  0x1000_0000 –
//  0x1FFF_FFFF PATTERN_SPACE      [31:0]        R/W      Pattern generator/checker
//                                                        Any write increments checker
//                                                        Any read increments generator
//                                                        Must assert RESET to restart pattern
//
// Access types:
//   R/W  = Read/Write
//   RO   = Read Only
//   WO   = Write Only
//
//------------------------------------------------------------------------


`timescale 1ns / 1ps
`default_nettype none

module perftest_csr (
    input  wire        aclk,
    input  wire        aresetn,

    input  wire [63:0] s_axil_awaddr,
    input  wire [2:0]  s_axil_awprot,
    input  wire        s_axil_awvalid,
    output reg         s_axil_awready,
    input  wire [31:0] s_axil_wdata,
    input  wire        s_axil_wvalid,
    output reg         s_axil_wready,
    output reg [1:0]   s_axil_bresp,
    output reg         s_axil_bvalid,
    input  wire        s_axil_bready,
    input  wire [63:0] s_axil_araddr,
    input  wire [2:0]  s_axil_arprot,
    input  wire        s_axil_arvalid,
    output reg         s_axil_arready,
    output reg [31:0]  s_axil_rdata,
    output reg [1:0]   s_axil_rresp,
    output reg         s_axil_rvalid,
    input  wire        s_axil_rready,

    output wire        reset,
    output wire [2:0]  pattern,
    output wire [31:0] fixed_pattern,
    output wire        throttle_set,
    output wire [31:0] throttle_set_value,

    input  wire [31:0] error_count_stream_in,
    input  wire [31:0] error_count_full_in
);

localparam CAPABILITY                   = 32'h0000_0000;
localparam [63:0] CSR_ADDR_CTRL         = 64'h0000_0000;
localparam [63:0] CSR_ADDR_THROTTLE     = 64'h0000_0004;
localparam [63:0] CSR_ADDR_FIXED        = 64'h0000_0008;
localparam [63:0] CSR_ADDR_ERR_STREAM   = 64'h0000_0020;
localparam [63:0] CSR_ADDR_ERR_FULL     = 64'h0000_0024;
localparam [63:0] CSR_ADDR_ERR_LITE     = 64'h0000_0028;
localparam [63:0] CSR_ADDR_CAPABILITY   = 64'h0000_002C;
localparam [63:0] CSR_ADDR_PATTERN_BASE = 64'h1000_0000;

localparam [1:0] SLVERR = 2'b10;

reg [31:0] ctrl_reg;
reg [31:0] throttle_value_reg;
reg [31:0] fixed_pattern_reg;
reg [31:0] error_count_lite;

assign reset              = ctrl_reg[0];
assign throttle_set       = ctrl_reg[1];
assign pattern            = ctrl_reg[4:2];
assign throttle_set_value = throttle_value_reg;
assign fixed_pattern      = fixed_pattern_reg;

wire [31:0] error_count_stream_reg = error_count_stream_in;
wire [31:0] error_count_full_reg   = error_count_full_in;
wire [31:0] error_count_lite_reg   = error_count_lite;
wire [31:0] capability_reg         = CAPABILITY;

wire [31:0] pattern_check_dout;
reg         pattern_check_enable;

wire [31:0] pattern_gen_dout;
reg         pattern_gen_enable;

pattern_gen #(
    .WIDTH(32)
) pattern_gen_in_i (
    .clk           (aclk),
    .reset         (reset),
    .enable        (pattern_check_enable),
    .mode          (pattern),
    .fixed_pattern (fixed_pattern),
    .dout          (pattern_check_dout)
);

pattern_gen #(
    .WIDTH(32)
) pattern_gen_out_i (
    .clk           (aclk),
    .reset         (reset),
    .enable        (pattern_gen_enable),
    .mode          (pattern),
    .fixed_pattern (fixed_pattern),
    .dout          (pattern_gen_dout)
);

always @(posedge aclk) begin
    if (~aresetn) begin
        ctrl_reg             <= 32'd0;
        throttle_value_reg   <= 32'hFFFFFFFF;
        fixed_pattern_reg    <= 32'd0;
        error_count_lite     <= 32'd0;
        pattern_check_enable <= 1'b0;
        pattern_gen_enable   <= 1'b0;
        s_axil_awready       <= 1'b0;
        s_axil_wready        <= 1'b0;
        s_axil_bvalid        <= 1'b0;
        s_axil_bresp         <= 2'b00;
        s_axil_arready       <= 1'b0;
        s_axil_rvalid        <= 1'b0;
        s_axil_rresp         <= 2'b00;
        s_axil_rdata         <= 32'd0;
    end else begin
        pattern_check_enable <= 1'b0;
        pattern_gen_enable   <= 1'b0;

        s_axil_awready       <= 1'b0;
        s_axil_wready        <= 1'b0;
        s_axil_bvalid        <= s_axil_bvalid && !s_axil_bready;

        if (s_axil_awvalid && s_axil_wvalid && !s_axil_bvalid && !s_axil_awready) begin
            s_axil_awready   <= 1'b1;
            s_axil_wready    <= 1'b1;
            s_axil_bresp     <= 2'b00;

            casez (s_axil_awaddr)
                CSR_ADDR_CTRL:       ctrl_reg           <= s_axil_wdata;
                CSR_ADDR_THROTTLE:   throttle_value_reg <= s_axil_wdata;
                CSR_ADDR_FIXED:      fixed_pattern_reg  <= s_axil_wdata;
                {CSR_ADDR_PATTERN_BASE[63:28], 28'h???_????}: begin
                    pattern_check_enable <= 1'b1;
                    if (pattern_check_dout != s_axil_wdata)
                        error_count_lite <= error_count_lite + 1'b1;
                end
                default: s_axil_bresp <= SLVERR;
            endcase
        end

        if (s_axil_awready && s_axil_awvalid && s_axil_wready && s_axil_wvalid) begin
            s_axil_bvalid    <= 1'b1;
        end
        
        s_axil_arready       <= 1'b0;
        s_axil_rvalid        <= s_axil_rvalid && !s_axil_rready;
        
        if (s_axil_arvalid && !s_axil_rvalid) begin
            s_axil_arready   <= 1'b1;
            
            s_axil_rresp     <= 2'b00;
            s_axil_rvalid    <= 1'b1;
            
            casez (s_axil_araddr)
                CSR_ADDR_CTRL:       s_axil_rdata <= ctrl_reg;
                CSR_ADDR_THROTTLE:   s_axil_rdata <= throttle_value_reg;
                CSR_ADDR_FIXED:      s_axil_rdata <= fixed_pattern_reg;
                CSR_ADDR_ERR_STREAM: s_axil_rdata <= error_count_stream_reg;
                CSR_ADDR_ERR_FULL:   s_axil_rdata <= error_count_full_reg;
                CSR_ADDR_ERR_LITE:   s_axil_rdata <= error_count_lite_reg;
                CSR_ADDR_CAPABILITY: s_axil_rdata <= capability_reg;
                {CSR_ADDR_PATTERN_BASE[63:28], 28'h???_????}: begin
                    pattern_gen_enable <= 1'b1;
                    s_axil_rdata       <= pattern_gen_dout;
                end
                default: s_axil_rresp <= SLVERR;
            endcase
        end
    end
end



endmodule
`default_nettype wire
