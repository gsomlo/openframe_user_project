# midterm_tx cocotb testbench

"""Functional test for midterm tx.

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
from cocotb.triggers import ClockCycles, FallingEdge, Timer, with_timeout
from caravel_cocotb.caravel_interfaces import report_test, test_configure

CLK_PIN, RST_PIN, RXD_PIN, RTS_PIN, P2C_PIN, P2D_PIN, TXD_PIN = 0, 1, 2, 3, 4, 5, 6
CLK_NS = 40                                  # 25 MHz user clock
BIT_NS = round(1e9 / 115200)                 # uart bit period
PS2_HALF_NS = 50_000                         # 10 kHz ps/2 clock


def pad(env, n):
    return env.dut._id(f"gpio{n}_monitor", False)


async def ps2_send(env, code):
    bits = [0] + [(code >> i) & 1 for i in range(8)]
    bits.append(1 - (bin(code).count("1") & 1))
    bits.append(1)
    for b in bits:
        env.drive_gpio(P2D_PIN, b)
        await Timer(PS2_HALF_NS, units="ns")
        env.drive_gpio(P2C_PIN, 0)
        await Timer(PS2_HALF_NS, units="ns")
        env.drive_gpio(P2C_PIN, 1)
    env.drive_gpio(P2D_PIN, 1)


async def uart_recv(env, pin, bit_ns):
    await FallingEdge(pad(env, pin))
    await Timer(bit_ns + bit_ns // 2, units="ns")
    byte = 0
    for i in range(8):
        byte |= env.monitor_gpio(pin) << i
        await Timer(bit_ns, units="ns")
    assert env.monitor_gpio(pin) == 1, "stop bit is not 1"
    return byte


@cocotb.test()
@report_test
async def midterm_tx(dut):
    env = await test_configure(dut, timeout_cycles=60000)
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
    #    cocotb.log.info(f"[midterm_tx] internal rst while pad high = {dut.uut.user_project.mprj.rst.value.binstr}")
    env.drive_gpio(RST_PIN, 0)
    await ClockCycles(pad(env, CLK_PIN), 500)
    #if "GL" not in cocotb.plusargs:
    #    cocotb.log.info(f"[midterm_tx] internal rst after release = {dut.uut.user_project.mprj.rst.value.binstr}")

    raw = {n: pad(env, n).value.binstr for n in range(0, 11)}
    cocotb.log.info(f"[midterm_tx] pads 0..10 after reset: {raw}")
    cocotb.log.info(f"[midterm_tx] vccd1 in wrapper = {dut.uut.user_project.vccd1.value.binstr}")
    assert raw[TXD_PIN] == "1", f"uart-tx should idle at 1, pad is '{raw[TXD_PIN]}'"

    rx = cocotb.start_soon(uart_recv(env, TXD_PIN, BIT_NS))
    await ps2_send(env, 0x1C)
    #got = await with_timeout(rx, 2_000_000, "ns")
    got = await rx
    cocotb.log.info(f"[midterm_tx] uart-tx sent {got:#04x}")
    assert got == ord("a"), f"expected 'a' (0x61), got {got:#04x}"
