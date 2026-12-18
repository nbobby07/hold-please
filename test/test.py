"""Pin-only tests, shared by the RTL and Tiny Tapeout gate simulations."""
import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, ClockCycles


@cocotb.test()
async def test_sequencer(dut):
    dut.ui_in.value = 0
    dut.uio_in.value = 0xff
    dut.ena.value = 1
    dut.rst_n.value = 0
    cocotb.start_soon(Clock(dut.clk, 50, unit="ns").start())
    await ClockCycles(dut.clk, 5)
    await FallingEdge(dut.clk)
    assert int(dut.uio_oe.value) == 0
    dut.rst_n.value = 1
    toggle = 0

    async def send(command, payload=0):
        nonlocal toggle
        toggle ^= 128
        dut.ui_in.value = toggle | command << 4 | payload
        for _ in range(6):
            await FallingEdge(dut.clk)
            if int(dut.uo_out.value) & 128 == toggle:
                return
        raise AssertionError("Request was not acknowledged")

    async def word(value, cmd):
        for shift in (12, 8, 4, 0):
            await send(0, (value >> shift) & 15)
        await send(cmd)

    await send(4)
    assert int(dut.uo_out.value) & 0x60 == 0x20
    await send(2)
    await word(1, 7)
    # Drive low, pause three extra ticks, release via open drain, read high.
    for ins in [0x1000, 0x4003, 0x1001, 0x7000, 0]:
        await word(ins, 1)
    await send(4)
    for i in range(8):
        await FallingEdge(dut.clk)
        assert int(dut.uio_oe.value) == int(i < 5)
        assert int(dut.uio_out.value) & 1 == 0
    assert int(dut.uo_out.value) & 127 == 1
    await send(2)
    for ins in [0x1101, 0x3000, 0]:
        await word(ins, 1)
    await send(4)
    await ClockCycles(dut.clk, 5)
    assert int(dut.uio_oe.value) == 2
    await send(5)
    assert int(dut.uio_oe.value) == 0
    await send(4)
    await ClockCycles(dut.clk, 5)
    dut.rst_n.value = 0
    dut.ui_in.value = 0
    await ClockCycles(dut.clk, 3)
    assert int(dut.uio_oe.value) == int(dut.uo_out.value) == 0
