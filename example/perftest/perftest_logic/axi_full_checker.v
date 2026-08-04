//------------------------------------------------------------------------
// axi_full_checker.v
//
// AXI Full slave that checks write data against expected patterns.
//
// Copyright (c) 2026 Opal Kelly Incorporated
//------------------------------------------------------------------------


`timescale 1ns / 1ps
`default_nettype none

module axi_full_checker #(
    parameter DATA_WIDTH = 32
)(
    input  wire                   aclk,
    input  wire                   aresetn,

    input  wire                   reset,
    input  wire [2:0]             pattern,
    input  wire [31:0]            fixed_pattern,
    input  wire                   throttle_set,
    input  wire [31:0]            throttle_set_value,

    input  wire [63:0]            s_axi_awaddr,
    input  wire [7:0]             s_axi_awlen,
    input  wire [2:0]             s_axi_awsize,
    input  wire [1:0]             s_axi_awburst,
    input  wire [3:0]             s_axi_awcache,
    input  wire [2:0]             s_axi_awprot,
    input  wire                   s_axi_awvalid,
    output reg                    s_axi_awready,
    input  wire [DATA_WIDTH-1:0]  s_axi_wdata,
    input  wire                   s_axi_wlast,
    input  wire                   s_axi_wvalid,
    output reg                    s_axi_wready,
    output reg  [1:0]             s_axi_bresp,
    output reg                    s_axi_bvalid,
    input  wire                   s_axi_bready,

    output reg  [31:0]            error_count
);

localparam FIXED_PATTERN_REPEAT = (DATA_WIDTH + 31) / 32;
wire [DATA_WIDTH-1:0] fixed_pattern_extended;
assign fixed_pattern_extended = {FIXED_PATTERN_REPEAT{fixed_pattern}};

localparam W_IDLE           = 0,
           W_WRITE          = 1,
           W_WRITE_RESPONSE = 2;

reg [1:0]  write_state;
reg [31:0] throttle;

wire [DATA_WIDTH-1:0] pg_dout;

// Combined resets (interface reset OR software reset)
wire aresetn_combined = aresetn & ~reset;

pattern_gen #(
    .WIDTH(DATA_WIDTH)
) pattern_gen_i (
    .clk           (aclk),
    .reset         (~aresetn_combined),
    .enable        (s_axi_wvalid && s_axi_wready),
    .mode          (pattern),
    .fixed_pattern (fixed_pattern_extended[DATA_WIDTH-1:0]),
    .dout          (pg_dout)
);

always @(posedge aclk) begin
    if (~aresetn_combined) begin
        write_state   <= W_IDLE;
        s_axi_awready <= 1'b0;
        s_axi_wready  <= 1'b0;
        s_axi_bvalid  <= 1'b0;
        s_axi_bresp   <= 2'b00;
        error_count   <= 32'd0;
        throttle      <= throttle_set_value;
    end else begin
        s_axi_awready <= 1'b0;
        // WREADY, once asserted, remains asserted until the handshake occurs.
        s_axi_wready  <= s_axi_wready && !s_axi_wvalid;
        s_axi_bvalid  <= s_axi_bvalid && !s_axi_bready;

        case (write_state)
            W_IDLE: begin
                s_axi_awready <= 1'b1;
                if (throttle_set) begin
                    throttle <= throttle_set_value;
                end
                if (s_axi_awvalid && s_axi_awready) begin
                    write_state   <= W_WRITE;
                    s_axi_wready  <= throttle[0];
                    s_axi_awready <= 1'b0;
                end
            end

            W_WRITE: begin
                // The throttle bitmap is a transfer cadence: a 0 bit deasserts
                // WREADY for one cycle, a 1 bit asserts WREADY for one transfer.
                // It advances one bit per idle cycle and per transfer.
                if (s_axi_wvalid || !s_axi_wready) begin
                    throttle     <= {throttle[0], throttle[31:1]};
                    s_axi_wready <= throttle[0];
                end

                if (s_axi_wvalid && s_axi_wready) begin
                    if (s_axi_wdata != pg_dout) begin
                        error_count <= error_count + 1'b1;
                    end
                end

                if (s_axi_wvalid && s_axi_wlast && s_axi_wready) begin
                    if (s_axi_bready || !s_axi_bvalid) begin
                        write_state   <= W_IDLE;
                        s_axi_bvalid  <= 1'b1;
                        s_axi_bresp   <= 2'b00;
                        s_axi_awready <= 1'b1;
                        s_axi_wready  <= 1'b0;
                    end else begin
                        write_state   <= W_WRITE_RESPONSE;
                        s_axi_wready  <= 1'b0;
                    end
                end
            end

            W_WRITE_RESPONSE: begin
                if (s_axi_bready || !s_axi_bvalid) begin
                    write_state   <= W_IDLE;
                    s_axi_bvalid  <= 1'b1;
                    s_axi_bresp   <= 2'b00;
                    s_axi_awready <= 1'b1;
                end
            end
        endcase
    end
end

endmodule
`default_nettype wire
