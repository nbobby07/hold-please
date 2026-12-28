# Hold Please

How can a sensor send 42 and a controller read 170? In our I²C demo the controller samples the first bit 50 ns too early. Hold Please can repeat the failure on demand and show when the emulated sensor released the clock.

We built this open-source chip for the [Jane Street ASIC competition](https://blog.janestreet.com/protocol-emulator-asic-competition/). The 20 MHz sequencer runs one program at a time. Load a different program to switch between UART, SPI, an I²C target and PS/2 keyboard transmission.

[Watch the 71-second demo](demo/hold-please.mp4) · [Four-page overview](demo/Hold-Please.pdf) · [Architecture and instructions](docs/architecture.md) · [Verification report](docs/verification.md)

The [CMOS5L build](https://github.com/nbobby07/hold-please/actions/runs/52195136129) passed GDS generation, both gate tests and all ten Tiny Tapeout prechecks. The examples below use simulation data.

![The host loads programs and payloads. The sequencer controls eight pins while a separate recorder captures transitions.](docs/architecture.svg)

## Explore the waveforms

Open [viewer/index.html](viewer/index.html) in a browser from a local checkout. The captures ship with the viewer. No server or simulator is needed to look around. The [RTL](src/project.v), [assembler](tools/hold.py), [programs](examples/) and [pin reference](docs/info.md) are all in this repository.

Try **Setup violation → Focus event**. The data line falls one 50 ns cycle before the clock rises. Step through with the arrow keys, or click a timestamp below the plot. **Healthy overlay** draws a normal read at the same bus speed in dashed lines.

In **Intermittent NACK**, use the read slider to move from 99 to 100 to 101. Watch the ninth clock. Only the middle transaction leaves SDA high on that edge.

**Export CSV** saves all transitions in the selected read, including those outside the zoom window. The viewer uses the simulated pins over the whole transaction. The chip's own recorder sees at most 32 events after its trigger.

## Reproduce a bad sensor reading

With Python 3.11 and Icarus Verilog (`iverilog` and `vvp`) on PATH, run from the repo root

```sh
python tools/check.py --faults
python tools/check.py
python tools/check.py --full
```

`--faults` runs just the [six I²C fault cases](docs/faults.md) at 100 and 400 kHz. Try this one first. On read 100 the sensor stops acknowledging its address. Read 101 succeeds without a reset or a new program.

[Sensor firmware](examples/sensor.hp) acknowledges a read at address 0x48 and holds SCL low while preparing the first bit of 42. The simulated faulty controller samples at a fixed time. When it reads the released data pin too early it sees a 1 instead of a 0, changing 0x2A to 0xAA (170). The corrected controller waits for the clock to actually rise.

The test sweeps 0 through 180 extra delay cycles. In this synchronous digital simulation, the first incorrect readings occur at settings 142 (100 kHz) and 31 (400 kHz). These settings exclude instruction overhead. `build/trace.csv` records the testbench view of the first data bit in clock cycles from the falling edge after the address acknowledgment. The full run repeats each boundary 500 times with both controllers and checks 10,000 seeded full-duplex SPI transfers across modes 0–3. Both runs also send HELLO and receive random UART bytes at 9,600 and 115,200 baud.

## What the chip saw

The recorder stores the first 32 changes after a trigger. The controller pulses a spare pin low when it samples the first data bit. Without that debug wire, the chip can see the bus but cannot know when the controller sampled it.

These are simulator results read through the host interface. Cycle zero is the sensor program's `mark 1` instruction taking effect. Each cycle is 50 ns.

| Bus | Delay setting | Early sample | SDA valid | SCL rises | Corrected sample |
|---|---:|---:|---:|---:|---:|
| 100 kHz | 142 | 143 | 144 | 152 | 202 |
| 400 kHz | 31 | 32 | 33 | 41 | 52 |

In both cases the faulty controller sampled one cycle early. Inspect `build/recorder.csv` to see the complete event sequence. The two CSV files use different time origins. [Recorder interface and limits](docs/info.md#trace-readback)

![First-bit timing at 100 kHz. The controller sampled at cycle 143 and data became valid at cycle 144.](docs/first-bit.svg)

## Five bytes, one chip select

Running the single-byte SPI program five times gives you five separate transactions. That's a problem if the part on the other end forgets the command as soon as CS goes high.

[spi_burst.hp](examples/spi_burst.hp) keeps CS low for the whole message. The host loads up to 16 bytes, starts the program once and picks up the reply when it's done. Here's the loopback case from [the pin tests](test/test.py). MOSI (pin 2) feeds MISO (pin 3).

```python
from pathlib import Path
from tools.hold import Host, assemble

host = Host(write_ui, read_uo, tick)  # supplied by the board or simulator
program = assemble(Path("examples/spi_burst.hp").read_text())
message = bytes.fromhex("9f 00 55 aa ff")
host.run(program, tx=message)
assert host.read_bytes() == message
```

One detail matters here. Passing `tx=0x9f` loads the old single-byte shift register. Passing `tx=b"\x9f"` queues one byte for `pull`. Use the second form with the burst program, even for a one-byte transfer.

The clock stays at 1 MHz between bytes. The [last bit](examples/spi_burst.hp) has its own copy of the shift instructions so the chip can save the reply and fetch the next byte before the next rising edge. See [the buffer commands](docs/info.md#byte-buffers) for the exact timing and readback order.

## Adding a fourth protocol

Could the chip speak another protocol without a change to the hardware? [The PS/2 example](examples/ps2_keyboard.hp) uses 32 of the 64 words on the [same sequencer as the buffered SPI demo](https://github.com/nbobby07/hold-please/tree/6e89b0e/src).

The bench holds the clock low for 120 µs, then releases it. The keyboard sends an A press and release. On each falling edge the receiver samples the data line. It should decode [scan set 2](https://forum.digikey.com/t/ps-2-keyboard-interface-vhdl/12614) bytes `1C F0 1C`.

```sh
python tools/hold.py examples/ps2_keyboard.hp --bus --drain 3 --tx-hex "1c 00 f0 01 1c 00"
```

The host queues each scan code followed by its odd parity bit in a separate byte. For example, 0x1C already has three ones, so its parity bit is zero. Eight frames fit in the TX buffer. Firmware generates the start and stop bits and clocks out the data least significant bit first. Pin 0 is clock and pin 1 is data. Both use open drain.

This is a transmit-only bench demo for a passive receiver. It waits for idle before transmitting, assumes the host leaves the bus alone during a frame and doesn't answer keyboard commands. A WAIT that lasts 65,536 clocks trips the watchdog. No physical keyboard port was used.

## Load a program

```sh
python tools/hold.py examples/sensor.hp
python tools/hold.py examples/sensor.hp --bus --drain 3 --stretch 142 --trigger 2
python tools/hold.py examples/spi_burst.hp --bus --tx-hex "9f 00 55 aa ff"
```

The first command prints instruction words. With `--bus`, each line gives the seven command and payload bits for one host transaction. Add the request toggle per the [pin handshake](docs/info.md). The [Python Host](tools/hold.py) takes board-specific write, read and clock callbacks. Reset before use and supply external I²C pull-ups. On the example programs, pins 0 and 1 are SCL/SDA or UART TX/RX. SPI uses pins 0 through 3 for CS, SCK, MOSI and MISO.

Each simulation in `tools/check.py` also runs a [Python interpreter](tools/reference.py) against the same host and peer inputs. It checks status, output data and pin enables on every clock after initial reset. A bad byte tells us a transfer failed. The [pin comparison](test/README.md#pin-by-pin-replay) tells us when the two implementations first disagreed.

The [cocotb tests](test/test.py) also run on the generated gate netlist. Use `cd formal` and `sby -f safety.sby` with SymbiYosys and Boolector to check reset and open-drain safety.

nbobby07 · [Apache-2.0](LICENSE). OpenAI Codex helped write the RTL, firmware, tools, tests and documentation.
