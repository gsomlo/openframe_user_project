// Copyright (C) 2026 Carnegie Mellon University
// Author: Gabriel L. Somlo <somlo@cmu.edu>

`default_nettype none

// make a multi-tile ROM (4 x 9, i.e., 4096 x 72bit):
module cf_rom_sync_grid #(
	parameter TDW =  8, // tile (bank) data width
	parameter TAW = 10, // tile (bank) address width
	parameter AAW =  2, // additional address width (in bits)
	parameter NCOL = 9  // number of horizontal tiles (i.e., "columns")
) (
`ifdef USE_POWER_PINS
	input  wire                vpwr,
	input  wire                vgnd,
`endif // USE_POWER_PINS
	output wire [NCOL*TDW-1:0] DO,
	input  wire  [AAW+TAW-1:0] A,
	input  wire                CLK
);

	localparam NROW = 1 << AAW;

	// one-hot decoder:
	wire [AAW-1:0] row_adr;
	assign row_adr = A[AAW+TAW-1:TAW];
	reg [NROW-1:0] row_oe;
	always @(posedge CLK) begin // always_ff
		row_oe <= {NROW{1'b0}};
		row_oe[row_adr] <= 1'b1;
	end

	generate
		genvar row, col;
		for (row = 0; row < NROW; row++) begin : r
			for (col = 0; col < NCOL; col++) begin : c
				CF_ROM_SYNC rom_tile (
`ifdef USE_POWER_PINS
					.vpwr(vpwr),
					.vgnd(vgnd),
`endif // USE_POWER_PINS
					.DO(DO[(col+1)*TDW-1:col*TDW]),
					.A(A[TAW-1:0]),
					.EN(1'b1),  // always enabled
					.CLK(CLK),
					.RST(1'b0), // never needs reset
					.OE(row_oe[row])
				);
			end
		end
	endgenerate

endmodule // cf_rom_sync_grid

// make a multi-tile RAM (8 x 2, i.e., 8192 x 64bit):
module cf_sram_grid #(
	parameter TDW = 32, // tile (bank) data width
	parameter TAW = 10, // tile (bank) address width
	parameter AAW =  3, // additional address width (in bits)
	parameter NCOL = 2  // number of horizontal tiles (i.e., "columns)
) (
`ifdef USE_POWER_PINS
	input  wire                vpwr,
	input  wire                vgnd,
`endif // USE_POWER_PINS
	output wire [NCOL*TDW-1:0] DO,
	input  wire [NCOL*TDW-1:0] DI,
	input  wire  [AAW+TAW-1:0] AD,
	input  wire                wren, // ~R_WB
	input  wire                CLKin
);

	localparam NROW = 1 << AAW;

	// one-hot decoder:
	wire [AAW-1:0] row_adr;
	assign row_adr = AD[AAW+TAW-1:TAW];
	reg [NROW-1:0] row_sel; // enable row matching current cycle req.
	always @* begin
		row_sel = {NROW{1'b0}};
		row_sel[row_adr] = 1'b1;
	end
	reg [NROW-1:0] row_sel_reg; // output selected by *previous* cycle req.
	always @(posedge CLKin) begin
		row_sel_reg <= row_sel;
	end

	// collect output from each row:
	wire [NCOL*TDW-1:0] RDO [0:NROW-1];

	generate
		genvar row, col;
		for (row = 0; row < NROW; row++) begin : r
			for (col = 0; col < NCOL; col++) begin : c
				CF_SRAM_1024x32 sram_tile (
`ifdef USE_POWER_PINS
					.vgnd(vgnd),
					.vnb(vgnd),
					.vpb(vpwr),
					.vpwra(vpwr),
					.vpwrm(vpwr),
					.vpwrp(vpwr),
`endif // USE_POWER_PINS
					.vpwrac(1'b1),
					.vpwrpc(1'b1),

					.DO(RDO[row][(col+1)*TDW-1:col*TDW]),
					.ScanOutCC(),      // ignore
					.AD(AD[TAW-1:0]),
					.BEN({TDW{1'b1}}), // always full enable
					.CLKin(CLKin),
					.DI(DI[(col+1)*TDW-1:col*TDW]),
					.EN(row_sel[row]),
					.R_WB(~wren),
					// disable all inputs below this point:
					.ScanInCC(1'b0),
					.ScanInDL(1'b0),
					.ScanInDR(1'b0),
					.SM(1'b0),
					.TM(1'b0),
					.WLBI(1'b0),
					.WLOFF(1'b0)
				);
			end
		end
	endgenerate

	// output row selected by prev. cycle's request (AD -> row_sel_reg):
	reg [NCOL*TDW-1:0] comb_do;
	int i;
	always @* begin
		comb_do = {(NCOL*TDW){1'b0}};
		for (i = 0; i < NROW; i++) begin
			comb_do = comb_do |
				  (RDO[i] & {(NCOL*TDW){row_sel_reg[i]}});
		end
	end
	assign DO = comb_do;

endmodule // cf_sram_grid

// top-level "midterm" module -- integrate terminal-top with memory modules:
module user_proj_midterm (
`ifdef USE_POWER_PINS
	inout vccd1,	// User area 1 1.8V supply
	inout vssd1,	// User area 1 digital ground
`endif // USE_POWER_PINS

	// IO pins:
	input   [3:0] io_in,
	output [28:0] io_out,

	// Clock and Reset pins:
	input pin_clk_i,
	input pin_rst_i
);

	// clk and debounced rst wires:
	wire clk, rst;
	assign clk = pin_clk_i;
	debounce #(
		.CW(8)
	) inst_debounce_rst (
		.a(pin_rst_i),
		.y(rst),
		.clk(clk),
		.rst(1'b0)
	);

	// ROM interface
	wire [11:0] rom_addr;
	wire [71:0] rom_data;
	cf_rom_sync_grid #(
		.TDW(8),
		.TAW(10),
		.AAW(2),
		.NCOL(9)
	) rom_grid (
`ifdef USE_POWER_PINS
		.vpwr(vccd1),
		.vgnd(vssd1),
`endif // USE_POWER_PINS
		.DO(rom_data),
		.A(rom_addr),
		.CLK(clk)
	);

	// RAM interface
	wire [12:0] ram_addr;
	wire        ram_wren;
	wire [63:0] ram_wdata;
	wire [63:0] ram_rdata;
	cf_sram_grid #(
		.TDW(32),
		.TAW(10),
		.AAW(3),
		.NCOL(2)
	) sram_grid (
`ifdef USE_POWER_PINS
		.vpwr(vccd1),
		.vgnd(vssd1),
`endif // USE_POWER_PINS
		.DO(ram_rdata),
		.DI(ram_wdata),
		.AD(ram_addr),
		.wren(ram_wren),
		.CLKin(clk)
	);

	// drive un-used `ram_wdata` pins to 0:
	assign ram_wdata[63:40] = 24'b0;

	terminal_top #(
		.CLK_FREQ(25000000),
		.BAUDRATE(115200)
	) terminal (
		// uart:
		.uart_rxd(io_in[0]),
		.uart_txd(io_out[0]),
		.uart_rts(io_in[1]), // unreliable (e.g., aways 0 on usb dongle)
		.uart_cts(io_out[1]),
		// ps/2:
		.ps2_clk(io_in[2]),
		.ps2_dat(io_in[3]),
		// vga:
		.vga_hsync_n(io_out[2]),
		.vga_vsync_n(io_out[3]),
		.vga_blank_n(io_out[4]), // specific to the DE2-115 VGA DAC!
		.vga_pxl_r(io_out[12:5]),
		.vga_pxl_g(io_out[20:13]),
		.vga_pxl_b(io_out[28:21]),
		// ROM interface:
		.rom_addr(rom_addr),
		.rom_data(rom_data),
		// RAM interface:
		.ram_addr(ram_addr),
		.ram_wren(ram_wren),
		// NOTE: 24 MSB (ram_*data[63:40]) reserved!
		.ram_wdata(ram_wdata[39:0]),
		.ram_rdata(ram_rdata[39:0]),
		// control:
		.clk(clk),
		.rst(rst)
	);

endmodule // user_proj_midterm
