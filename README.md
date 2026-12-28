# Hold Please

A programmable chip for reproducing protocol timing bugs, built for the [Jane Street ASIC competition](https://blog.janestreet.com/protocol-emulator-asic-competition/).

The 20 MHz sequencer runs one program at a time. Load a new program to switch between UART, SPI and an I²C target. [Datasheet](docs/info.md) · [Hardware](src/project.v) · [Baseline layout and precheck](https://github.com/nbobby07/hold-please/actions/runs/50232416446)

## Reproduce a bad sensor reading

With Python 3.11 and Icarus Verilog (`iverilog` and `vvp`) on PATH, run from the repo root

```sh
python tools/check.py
python tools/check.py --full
```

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

## Load a program

```sh
python tools/hold.py examples/sensor.hp
python tools/hold.py examples/sensor.hp --bus --drain 3 --stretch 142 --trigger 2
```

The first command prints instruction words. The second prints the seven command and payload bits for each host transaction. Add the request toggle per the [pin handshake](docs/info.md). The [Python Host](tools/hold.py) takes board-specific write, read and clock callbacks. Reset before use and supply external I²C pull-ups. On the example programs, pins 0 and 1 are SCL/SDA or UART TX/RX. SPI uses pins 0 through 3 for CS, SCK, MOSI and MISO.

The [protocol tests](test/protocols.sv) exercise RTL. The [cocotb tests](test/test.py) also run on the generated gate netlist. Use `cd formal` and `sby -f safety.sby` with SymbiYosys and Boolector to check reset and open-drain safety.

Developed by nbobby07 with OpenAI Codex. Apache-2.0.
