"""Pin-only tests, shared by the RTL and Tiny Tapeout gate simulations."""
from pathlib import Path
import sys

import cocotb
import pytest
from cocotb.clock import Clock
from cocotb.task import bridge, resume
from cocotb.triggers import FallingEdge, ClockCycles

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from hold import Host, assemble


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
        dut.ui_in.value = toggle | command << 4 | payload
        await FallingEdge(dut.clk)
        await FallingEdge(dut.clk)
        toggle ^= 128
        dut.ui_in.value = toggle | command << 4 | payload
        for _ in range(6):
            await FallingEdge(dut.clk)
            if int(dut.uo_out.value) & 128 == toggle:
                return int(dut.uo_out.value) & 15
        raise AssertionError("Request was not acknowledged")

    async def word(value, cmd):
        for shift in (12, 8, 4, 0):
            await send(0, (value >> shift) & 15)
        await send(cmd)

    async def record():
        value = 0
        for i in range(10):
            value |= (await send(6, 4+i)) << (4*i)
        return value

    await send(4)
    assert int(dut.uo_out.value) & 0x60 == 0x20
    await send(2)
    await word(1, 7)
    # Drive low, pause three extra ticks, release via open drain, read high.
    for ins in [0x1000, 0x4003, 0x1001, 0x7000, 0]:
        await word(ins, 1)
    await send(4, 1)
    for i in range(8):
        await FallingEdge(dut.clk)
        assert int(dut.uio_oe.value) == int(i < 5)
        assert int(dut.uio_out.value) & 1 == 0
    assert int(dut.uo_out.value) & 127 == 1
    assert await send(6, 2) == 3
    assert await send(6, 3) == 0
    # The external input is held high even while the output is enabled.
    assert await record() == 0x00000000ff
    assert await record() == 0x00000101ff
    assert await record() == 0x00000600ff
    assert await record() == 0
    assert await send(6, 0) == 1
    await send(2)
    for ins in [0xd001, 0xd000, 0xc000]:
        await word(ins, 1)
    await send(4, 2)
    await ClockCycles(dut.clk, 64)
    await send(5)
    assert await send(6, 2) == 0
    assert await send(6, 3) == 6  # 32 entries plus overflow
    for i in range(32):
        assert await record() == ((1-i%2) << 39 | (i//2*3+i%2) << 16 | 255)
    assert await record() == 0
    await send(2)
    for ins in [0x1101, 0x3000, 0]:
        await word(ins, 1)
    await send(4, 8)
    await ClockCycles(dut.clk, 5)
    assert int(dut.uio_oe.value) == 2
    await send(5)
    assert int(dut.uio_oe.value) == 0
    assert await send(6, 2) == 0  # already high when armed
    assert await send(6, 3) == 0
    await send(4, 15)
    dut.uio_in.value = 0x7f
    await ClockCycles(dut.clk, 5)
    dut.uio_in.value = 0xff
    await ClockCycles(dut.clk, 5)
    await send(5)
    assert await send(6, 2) == 1
    assert await record() == 0x2ff
    await send(4)
    await ClockCycles(dut.clk, 5)
    dut.rst_n.value = 0
    dut.ui_in.value = 0
    await ClockCycles(dut.clk, 3)
    assert int(dut.uio_oe.value) == int(dut.uo_out.value) == 0


@cocotb.test()
async def test_buffered_host(dut):
    dut.ena.value = 1
    dut.rst_n.value = 0
    dut.ui_in.value = 0
    dut.uio_in.value = 0
    cocotb.start_soon(Clock(dut.clk, 50, unit="ns").start())
    await ClockCycles(dut.clk, 5)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 1

    @resume
    async def tick():
        # Each driven pad reads back its own level. Wire MOSI to MISO too.
        driven = int(dut.uio_out.value) & int(dut.uio_oe.value)
        dut.uio_in.value = driven | ((driven & 4) << 1)
        await FallingEdge(dut.clk)

    @resume
    async def write(value):
        dut.ui_in.value = value

    @resume
    async def read():
        return int(dut.uo_out.value)

    @bridge
    def transfer():
        host = Host(write, read, tick)
        program = assemble((ROOT / "examples/spi_burst.hp").read_text())
        data = bytes.fromhex("9f 00 55 aa ff")
        host.run(program, tx=data, trigger=1)
        assert host.read_bytes() == data
        assert host.read_bytes() == b""
        assert host.result() == data[-1]
        assert host.trace()[1]  # Trace filled up, but SPI kept running.
        with pytest.raises(ValueError):
            host.run(program, tx=bytes(17))
        host.send(4)
        assert host.read_bytes() == data

        host.run(assemble("drive 0 0\npull\nhalt"))
        with pytest.raises(RuntimeError, match="sequencer fault"):
            host.read_bytes()
        host.run(assemble("count 17\nsave:\npush\nrepeat save\nhalt"))
        with pytest.raises(RuntimeError, match="sequencer fault"):
            host.read_bytes()
        assert host.send(7, 3) & 15 == 1
        host.send(2)
        for _ in range(16):
            assert not host.send(7, 1) & 32
        assert host.send(7, 1) & 32

    await transfer()
    assert int(dut.uio_oe.value) == 0
