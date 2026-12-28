# Hold Please verification

### Waveform captures

`python tools/check.py --faults` records pin changes in `build/waves.txt` and checks them against [the bundled captures](../viewer/traces.js). Both bus speeds include a healthy read, five single faults and all 201 reads in the intermittent test. Time starts when the controller begins the address phase. Each transition packs SCL, SDA, the two target drive enables, the program marker and the controller's SCL release signal into bits 0 through 5.

If a firmware change intentionally alters timing, inspect the captures and run `python tools/check.py --faults --update-viewer`. Commit the refreshed traces with the change. Every successful run writes a standalone `build/hold-please.html` for sharing. GitHub Actions includes it in the test results.

### Protocol tests

Run `python tools/check.py --full` from the repository root with Python 3.11 and Icarus Verilog installed. This assembles each example and runs [protocols.sv](protocols.sv) against the RTL. The bench uses only the public pins. It also checks illegal instructions, bad jumps, program overflow, a stuck wait, wrong addresses and writes to the read-only sensor.

For each speed, the I²C bench sweeps both controllers, finds the first error, then replays that setting with a marker trigger. The controller drives pin 2 low for one cycle at the sample. The Python decoder reads the captured nibbles, checks the order of sample, data and clock events, and writes `build/recorder.csv`. It fails if the trace was truncated. The [host interface](../docs/info.md#trace-readback) describes the format.

The SPI burst test sends `00 11 22 ... ff` and receives the inverse pattern. It tries every length from 1 to 16, checks CS throughout the transfer and counts ten chip clocks between SCK edges, including across byte boundaries. A loopback alone would miss a transmitter and receiver that both reversed the bit order.

## Pin tests on RTL and gates

The [cocotb tests](test.py) exercise reset, stop, RX readback, immediate, marker and pin triggers, consecutive events and overflow. In this directory, with Make and Icarus installed, run

```sh
python -m pip install -r requirements.txt
make -B
```

The Tiny Tapeout GDS workflow repeats these tests against the gate netlist. For a local run, set `PDK_ROOT` to the installed CMOS5L PDK parent directory, copy the generated unpowered Verilog netlist from the matching submission to `gate_level_netlist.v` and run

```sh
make -B GATES=yes
```

If you wish to save the waveform in VCD format instead of FST format, edit tb.v to use `$dumpfile("tb.vcd");` and then run:

```sh
make -B FST=
```

This will generate `tb.vcd` instead of `tb.fst`.

## How to view the waveform file

Using GTKWave

```sh
gtkwave tb.fst tb.gtkw
```

Using Surfer

```sh
surfer tb.fst
```
