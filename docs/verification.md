# Why did 42 turn into 170?

A controller reads one byte from a simulated I²C temperature sensor at address 0x48. The sensor always sends 42. Give it one extra 50 ns clock of preparation time at the failure boundary and the controller reads 170.

The error is in the controller we built for this experiment. It samples the first bit on a schedule, even when the sensor is holding the clock low. The line is still pulled high. That changes the first bit of `00101010` to 1 and leaves the other seven alone.

## Finding the boundary

The [testbench](../test/protocols.sv) runs two controllers against the same [sensor program](../examples/sensor.hp). One samples on the predicted clock. The other waits for SCL to rise and samples halfway through its high phase. Both finish each clock on the real bus. We swept the extra delay from 0 through 180 chip cycles, then replayed the first failure 500 times with each controller at each bus speed.

| Bus | Last good setting | First bad setting | Early reader | Corrected reader |
|---|---:|---:|---:|---:|
| 100 kHz | 141 | 142 | 170 | 42 |
| 400 kHz | 30 | 31 | 170 | 42 |

These are settings on the delay register. The instructions around that delay also take time. The thresholds belong to this particular controller and clock alignment.

![At 100 kHz, cycle 143 samples a one. SDA falls at cycle 144, SCL rises at 152, and the fixed controller samples a zero at cycle 202.](first-bit.svg)

The plot combines two captures from the chip's recorder. The controller pulses a spare pin low when it samples. Otherwise we could see the bus but couldn't tell when the receiver read it. The host retrieves the event records through command 6. At 400 kHz the equivalent four events fall on cycles 32, 33, 41 and 52.

## What the tests establish

| Check | Evidence | Boundary |
|---|---|---|
| Protocol behavior | [Full regression](https://github.com/nbobby07/hold-please/actions/runs/52203035388) checked UART transmit and receive, 10,000 seeded SPI exchanges, SPI bursts of 1 through 16 bytes, six I²C faults at two speeds and PS/2 make and break frames. | The PS/2 demo only transmits. The I²C target handles a single-byte read on a dedicated test bus. |
| Cycle replay | The Python interpreter agreed with the Verilog on the status, data and enable buses over 11,208,797 cycles after initial reset. | The models share instruction bytes. A bad assembler could fool both, which is why peers decode the wire traffic separately. |
| Formal properties | [SymbiYosys and Boolector](../formal/safety.sby) passed base case and induction. The assertions cover open-drain outputs, released pins while idle or reset, selected reset state, byte-buffer bounds and retention of a full recorder count. | The proof concerns those properties. It does not prove protocol compliance or analog timing. |
| Gate simulation | Both [pin-level tests](https://github.com/nbobby07/hold-please/actions/runs/52195136129/job/161429600833) passed on the generated CMOS5L netlist. They cover trigger modes, overflow, reset, stop and SPI loopback through the host API. | The long replay and protocol sweep use RTL. Gate simulation uses functional cell models. |

To check the checker, we temporarily forced the marker low for one clock during a delayed reply. The controller still returned 42 and the fault tests passed. Replay reported the first mismatch at cycle 3017. The expected status byte was `D1` and the observed byte was `C1`. The sole difference was marker bit 4. This experiment ran on a temporary copy.

One testbench mistake was particularly useful. Our first loopback test wired MOSI to MISO but didn't feed the output levels back to the other input pins. SPI returned the right bytes while the recorder missed the clock transitions. The overflow check failed. The [corrected fixture](../test/test.py) feeds every driven pad back into its input before adding the loopback connection.

## Layout evidence

The [Tiny Tapeout workflow](https://github.com/nbobby07/hold-please/actions/runs/52195136129) built the GDS from [6e89b0e](https://github.com/nbobby07/hold-please/tree/6e89b0e). The subsequent firmware, viewer, reference model and PS/2 work left the design files unchanged. The source in the downloaded layout artifact matches [project.v](../src/project.v) byte for byte.

| Report | Result |
|---|---:|
| Platform | IHP SG13CMOS5L, 8 × 4 tiles |
| Flow | LibreLane 3.1.0 |
| Clock constraint | 50 ns |
| Mapped cells at synthesis | 12,078 |
| Reported standard-cell utilization | 27.47% |
| Worst setup slack | +27.253 ns |
| Worst hold slack | +0.098 ns |
| Final routing DRC errors | 0 |
| LVS errors | 0 |

Values come from `synthesis-stats.txt`, `metrics.csv` and `pdk.json` in the workflow's `tt_submission` artifact. All ten [shuttle prechecks](https://github.com/nbobby07/hold-please/actions/runs/52195136129/job/161429600847) passed, including KLayout SG13CMOS5L DRC. The layout numbers describe tool results. We have no measurements from fabricated silicon.

## Reproduce it

From the repository root, with Python 3.11 and Icarus Verilog on PATH, run

```sh
python tools/check.py --full
```

The command also produces an offline viewer. Open `build/hold-please.html` to explore the complete bus captures. Use `build/recorder.csv` for the four marker-relative traces above. In `build/trace.csv`, time instead starts at the falling edge after the address acknowledgment. The [test guide](../test/README.md) covers the individual commands and the gate test.

To repeat the safety proof, install SymbiYosys, Yosys and Boolector, then run

```sh
cd formal
sby -f safety.sby
```

## Use of AI

OpenAI Codex helped design and implement the sequencer, assembler, example programs, testbenches, Python model and viewer. It also helped diagnose failures, prepare the diagrams and demo, and write this report. The interpreter and RTL were developed with the same assistant, so they can share mistakes. The pin-level protocol checks, deliberate marker error and formal properties provide additional checks with different failure modes.
