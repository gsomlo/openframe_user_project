# midterm_rx cocotb testbench

"""Functional test for midterm rx.

The following GPIO pins are relevant
  GPIO  0    in, clock
  GPIO  1    in, reset (active high, pull-down)
  GPIO  2    in, uart-rx data
  GPIO  3    in, uart-rts (drive to 1)
  GPIO  4    in, ps2-clk
  GPIO  5    in, ps2-data
  GPIO  6    out, uart-tx data
  GPIO  7    out, uart-cts (ignore)
  GPIO  8    out, vga_hsync_n
  GPIO  9    out, vga_vsync_n
  GPIO 10    out, vga_blank_n
  GPIO 18:11 out, vga_pxl_r
  GPIO 26:19 out, vga_pxl_g
  GPIO 34:27 out, vga_pxl_b
"""

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge, FallingEdge, Timer, with_timeout
from caravel_cocotb.caravel_interfaces import report_test, test_configure

CLK_PIN, RST_PIN, RXD_PIN, RTS_PIN, P2C_PIN, P2D_PIN, TXD_PIN, BLNK_PIN, VGR0_PIN = 0, 1, 2, 3, 4, 5, 6, 10, 11
CLK_NS = 40                                  # 25 MHz user clock
BIT_NS = round(1e9 / 115200)                 # uart bit period

SCR_COLS = 80
CHR_WIDE =  6
CHR_HIGH = 12

EXP = [0x000, 0x03c, 0x054, 0x054, 0x054, 0x008]

def pad(env, n):
    return env.dut._id(f"gpio{n}_monitor", False)

async def uart_send(env, code):
    bits = [0] + [(code >> i) & 1 for i in range(8)] + [1]
    for b in bits:
        env.drive_gpio(RXD_PIN, b)
        await Timer(BIT_NS, units="ns")
    env.drive_gpio(RXD_PIN, 1)

async def vga_display(env, pin_blnk, pin_clck, pin_vgr0):
    # skip scan lines until we reach the last char. column:
    for _ in range((SCR_COLS - 1) * CHR_WIDE):
        await RisingEdge(pad(env, pin_blnk))
        cocotb.log.info(f"[vga_display] Got line {_}")
    result = []
    # for each scan line in the last char. column:
    for _ in range(CHR_WIDE):
        # get to the visible start of the scan line:
        await RisingEdge(pad(env, pin_blnk))
        cocotb.log.info(f"[vga_display] Got column {_}")
        # skip the two top "border" pixels:
        for _ in range(2):
            await RisingEdge(pad(env, pin_clck))
        pixcol = 0
        for _ in range(CHR_HIGH):
            await RisingEdge(pad(env, pin_clck))
            pixcol = (pixcol << 1) | env.monitor_gpio(pin_vgr0)
        result.append(pixcol)
    return result


@cocotb.test()
@report_test
async def midterm_rx(dut):
    env = await test_configure(dut, timeout_cycles=800000)
    for pin in (RXD_PIN, RTS_PIN, P2C_PIN, P2D_PIN):
        env.drive_gpio(pin, 1)
    env.drive_gpio(RST_PIN, 0)
    env.drive_gpio(CLK_PIN, 0)
    cocotb.start_soon(Clock(dut.gpio0, CLK_NS, units="ns").start())
    # The reset pad feeds a 256-cycle debouncer that has no reset of its own.
    # Its counter only becomes defined on an input change, so: low, then high
    # for longer than the debounce time, then low again for longer than it.
    await ClockCycles(pad(env, CLK_PIN), 8)
    env.drive_gpio(RST_PIN, 1)
    await ClockCycles(pad(env, CLK_PIN), 300)
    #if "GL" not in cocotb.plusargs:
    #    cocotb.log.info(f"[midterm_rx] internal rst while pad high = {dut.uut.user_project.mprj.rst.value.binstr}")
    env.drive_gpio(RST_PIN, 0)
    await ClockCycles(pad(env, CLK_PIN), 500)
    #if "GL" not in cocotb.plusargs:
    #    cocotb.log.info(f"[midterm_rx] internal rst after release = {dut.uut.user_project.mprj.rst.value.binstr}")

    raw = {n: pad(env, n).value.binstr for n in range(0, 11)}
    cocotb.log.info(f"[midterm_rx] pads 0..10 after reset: {raw}")
    cocotb.log.info(f"[midterm_rx] vccd1 in wrapper = {dut.uut.user_project.vccd1.value.binstr}")
    assert raw[TXD_PIN] == "1", f"uart-tx should idle at 1, pad is '{raw[TXD_PIN]}'"
    assert raw[BLNK_PIN] == "0", f"vga_blank_n should start 0, pad is '{raw[BLNK_PIN]}'"

    rx = cocotb.start_soon(vga_display(env, BLNK_PIN, CLK_PIN, VGR0_PIN))
    await uart_send(env, 0x61)
    cocotb.log.info(f"[midterm_rx] uart-rx code delivered")
    #got = await with_timeout(rx, 16_000_000, "ns")
    got = await rx
    cocotb.log.info(f"[midterm_rx] vga displayed {':'.join(f'{col:03x}' for col in got)}")
    assert got == EXP, f"expected {':'.join(f'{col:03x}' for col in EXP)}, got {':'.join(f'{col:03x}' for col in got)}"
