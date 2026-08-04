//------------------------------------------------------------------------
// axi_full_generator.v
//
// AXI Full slave that generates read data patterns for verification.
//
// Copyright (c) 2026 Opal Kelly Incorporated
//------------------------------------------------------------------------


`timescale 1ns / 1ps
`default_nettype none

module axi_full_generator #(
    parameter DATA_WIDTH = 32
)(
    input  wire                   aclk,
    input  wire                   aresetn,

    input  wire                   reset,
    input  wire [2:0]             pattern,
    input  wire [31:0]            fixed_pattern,
    input  wire                   throttle_set,
    input  wire [31:0]            throttle_set_value,

    // AXI read address channel (slave input)
    input  wire [63:0]            s_axi_araddr,
    input  wire [7:0]             s_axi_arlen,
    input  wire [2:0]             s_axi_arsize,
    input  wire [1:0]             s_axi_arburst,
    input  wire [3:0]             s_axi_arcache,
    input  wire [2:0]             s_axi_arprot,
    input  wire                   s_axi_arvalid,
    output reg                    s_axi_arready,

    // AXI read data channel (slave output)
    output reg  [DATA_WIDTH-1:0]  s_axi_rdata,
    output reg  [1:0]             s_axi_rresp,
    output reg                    s_axi_rlast,
    output reg                    s_axi_rvalid,
    input  wire                   s_axi_rready
);

localparam FIXED_PATTERN_REPEAT = (DATA_WIDTH + 31) / 32;
wire [DATA_WIDTH-1:0] fixed_pattern_extended;
assign fixed_pattern_extended = {FIXED_PATTERN_REPEAT{fixed_pattern}};

localparam R_IDLE = 0,
           R_READ = 1;

reg [1:0]  read_state;
reg [7:0]  read_count;
reg [31:0] throttle;

wire [DATA_WIDTH-1:0] pg_dout;

// Combined resets (interface reset OR software reset)
wire aresetn_combined = aresetn & ~reset;

pattern_gen #(
    .WIDTH(DATA_WIDTH)
) pattern_gen_i (
    .clk           (aclk),
    .reset         (~aresetn_combined),
    .enable        ((read_state == R_READ) && throttle[0] && (s_axi_rready || !s_axi_rvalid)),
    .mode          (pattern),
    .fixed_pattern (fixed_pattern_extended[DATA_WIDTH-1:0]),
    .dout          (pg_dout)
);

always @(posedge aclk) begin
    if (~aresetn_combined) begin
        read_state    <= R_IDLE;
        s_axi_arready <= 1'b0;
        s_axi_rvalid  <= 1'b0;
        s_axi_rdata   <= {DATA_WIDTH{1'b0}};
        s_axi_rresp   <= 2'b00;
        s_axi_rlast   <= 1'b0;
        read_count    <= 8'd0;
        throttle      <= throttle_set_value;
    end else begin
        s_axi_arready <= 1'b0;
        // RVALID, once asserted, remains asserted until the handshake occurs.
        s_axi_rvalid  <= s_axi_rvalid && !s_axi_rready;

        case (read_state)
            R_IDLE: begin
                s_axi_arready <= 1'b1;
                if (throttle_set) begin
                    throttle <= throttle_set_value;
                end
                if (s_axi_arvalid && s_axi_arready) begin
                    read_state    <= R_READ;
                    read_count    <= s_axi_arlen;
                    s_axi_arready <= 1'b0;
                end
            end

            R_READ: begin
                // The throttle bitmap is a transfer cadence: a 0 bit inserts
                // one idle cycle, a 1 bit presents one transfer. It advances
                // one bit per idle cycle and per transfer.
                if (s_axi_rready || !s_axi_rvalid) begin
                    throttle <= {throttle[0], throttle[31:1]};
                    if (throttle[0]) begin
                        s_axi_rvalid <= 1'b1;
                        s_axi_rdata  <= pg_dout;
                        s_axi_rresp  <= 2'b00;
                        s_axi_rlast  <= 1'b0;
                        if (read_count == 0) begin
                            s_axi_rlast   <= 1'b1;
                            read_state    <= R_IDLE;
                            s_axi_arready <= 1'b1;
                        end else begin
                            read_count <= read_count - 1;
                        end
                    end
                end
            end
        endcase
    end
end

endmodule
`default_nettype wire
