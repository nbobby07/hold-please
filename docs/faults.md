# Six ways to break a sensor read

Run `python tools/check.py --faults` from the repo root. It uses Icarus Verilog and takes the same host commands you'd send to the chip. A passing run prints `FAULT TESTS PASS`.

The test bus has one controller and one sensor. The controller asks address 0x48 for one byte, sends a NACK after the byte and ends the transfer with STOP. A healthy read returns 42 (0x2A).

| Case | What to look for |
|---|---|
| `delay` | The sensor holds SCL low before the first bit. With 142 extra cycles, SDA settles eight cycles before SCL rises. A reader that waits for SCL still gets 42. |
| `corrupt` | The sensor flips just the bits in the XOR mask. The test uses 0x85, so the controller gets 0xAF with an otherwise ordinary transfer. |
| `nack` | The sensor recognizes its address but leaves SDA released on the ninth clock. The controller gets no data byte. |
| `stuck` | The sensor acknowledges, then holds SCL low. The bench waits 1,024 clocks, stops the program through the host pins and checks that a fresh program can answer. |
| `intermittent` | One program handles 201 consecutive reads. Only reads 100 and 200 get an address NACK. |
| `setup` | The sensor changes SDA just one chip clock before releasing SCL. The test checks the spacing directly. The controller can still read 42. |

The difference between `delay` and `setup` is easy to miss. Both hold SCL low, but only `setup` releases it almost immediately after SDA changes. At 20 MHz a single cycle is 50 ns. [Table 11 of the I²C specification](https://www.nxp.com/docs/en/user-guide/UM10204.pdf#page=44) gives minimum setup times of 250 ns at 100 kHz and 100 ns at 400 kHz. These measurements come from a digital simulation. Pin delays and pull-up rise times matter on a board.

## Try a different fault

The following commands print a stream of seven-bit [host commands](info.md#how-to-test). Each stream loads the program, sets both bus pins to open drain and starts the sequencer. Printing it doesn't touch a board.

```sh
python tools/faults.py normal
python tools/faults.py delay --cycles 142
python tools/faults.py corrupt --value 0x2a --mask 0x85
python tools/faults.py nack
python tools/faults.py stuck
python tools/faults.py intermittent --every 3
python tools/faults.py setup
```

Use a dedicated test bus with pull-ups on SCL (pin 0) and SDA (pin 1). Arm the chip while both lines are high. With a [Host](../tools/hold.py) connected, the Python equivalent is

```python
from tools.faults import sensor

host.run(**sensor("corrupt", value=42, mask=0x85))
# Have the controller read one byte from 0x48 here.
host.result()  # wait for the program to finish
events, overflow, expired = host.trace()
```

The controller sees the reply. The host's result register holds the address byte sampled by the target. Read the trace before starting another run.

## What ends the run?

Most programs serve one request. Two keep running.

* **Stuck clock.** Send `host.send(5)` to stop the sequencer or assert reset. The I²C controller can't generate a bus STOP while SCL is held low. The 1,024-cycle timeout belongs to the testbench. The target will keep holding SCL until stopped.
* **Intermittent NACK.** Send `host.send(5)` after the last read. The program uses all 64 words. It spells out the individual bits of 42 so the one loop counter can count requests instead. Reads of other addresses don't advance the counter. The marker goes high on the first injected NACK, so the recorder skips the preceding good reads. A long pause between requests can trip the sequencer's WAIT timeout (65,536 clocks, about 3.28 ms). Start a new run to restart the count.

The delay setting adds 1 to 65,535 clocks to the program. A short delay may finish while the controller still holds SCL low. The corruption mask accepts 1 through 255 and defaults to 1. The intermittent interval accepts 1 through 255 and defaults to 100. The setup test needs a reply below 128 so the first data bit pulls SDA low.
