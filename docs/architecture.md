# Programming Hold Please

A program owns the eight bidirectional pins for one run. The host loads instructions and data before the run, then gets out of the timing path. A single 20 MHz clock drives the sequencer and recorder. Each clock gives the program 50 ns.

![A host loads 64 instruction words and two byte buffers. The sequencer controls eight digital pins. A recorder watches the pins, output enables and program marker.](architecture.svg)

## From an instruction to a pin

Take the first data bit in [sensor.hp](../examples/sensor.hp). The target has already acknowledged a read and pulled SCL low. It releases SDA and loads 42. The next six instructions determine exactly when the controller can see that first bit.

```text
mark 1
stretch
send 1 0
delay 6
release 0
mark 0
```

With the host delay set to 142, the marker goes high at cycle 0. The sequencer spends one cycle issuing `stretch` and another 142 waiting. At cycle 144 it shifts out the top bit of 42, pulling SDA low. The delay occupies seven clocks, so pin 0 releases SCL at cycle 152. The controller can stretch that interval further by holding the line low itself.

This distinction matters when writing a timing loop. **Count the instructions too.** A branch takes one clock whether it jumps or falls through. A delay of zero still costs one clock. Loading the same program with a different stretch register changes the delay without moving any branches.

## Instruction reference

The [assembler](../tools/hold.py) accepts one instruction per line. Labels occupy their own lines and end in a colon. Use decimal or prefixed literals such as `0x91`. A `#` starts a comment. Labels resolve to absolute instruction addresses, starting at zero.

Each instruction is one 16-bit word. The table gives the hexadecimal base word. OR in the operands. Pin `p` occupies bits 10 through 8. All other fields start at bit 0. A level or direction is one bit, a branch address is six bits, a byte is eight bits and an immediate delay is twelve bits. Leave unused bits clear.

| Base | Assembly | Effect |
|---|---|---|
| 0000 | `halt` | Finish and release all pins. |
| 1000 | `drive p b` | Set pin p to level b. In open-drain mode, 1 releases it. |
| 2000 | `release p` | Disable the output driver on p. |
| 3000 | `wait p b` | Stay here until the synchronized input equals b. This tests a level. |
| 4000 | `delay n` | Wait n additional cycles, from 0 through 4095. |
| 5000 | `stretch` | Wait the 16-bit host delay in additional cycles. |
| 6000 | `send p d` | Drive one TX bit and shift a zero into the other end. |
| 7000 | `sample p d` | Shift one sampled pin value into RX. |
| 8000 | `load v` | Replace the TX shift register with byte v. |
| 9000 | `count v` | Set the loop counter to byte v. |
| A000 | `repeat label` | Decrement the counter modulo 256 and branch if the new value is nonzero. Starting at zero gives 256 iterations. |
| B000 | `jne label` | Jump if TX and RX differ. Neither register changes. |
| C000 | `jump label` | Jump unconditionally. |
| D000 | `mark b` | Set the marker on UO 4 and in the recorder. |
| E000 | `pull` | Move the next queued byte into TX. |
| E100 | `push` | Append RX to the reply buffer. |
| E200 | `more label` | Jump if at least one TX byte remains. |

Direction 0 sends the most significant bit first. On reception, RX shifts left and the new bit enters bit 0. Direction 1 sends the least significant bit first. RX shifts right and the new bit enters bit 7. For example, `send 2 1` assembles to `6201` and sends TX bit 0 on pin 2.

The program store uses flip-flops. A six-bit address reaches all 64 words. A seventh bit on the program counter catches a fall-through past word 63. Reset clears the program length, so no instruction is executable until the host loads it. The assembler rejects a jump outside the program.

The smallest example, UART receive, uses eight words. The intermittent NACK program uses all 64. It spends words on the individual data bits to keep the only loop counter free for counting requests. That trade lets the target reject every hundredth read without a host command between transactions.

## Talking to the host port

Hold UI low through reset. Put the command on UI 6 through 4 and its argument on UI 3 through 0. Allow two chip clocks of setup, toggle UI 7 and keep the byte stable until UO 7 echoes the toggle. Read UO 6 for busy, 5 for fault, 4 for marker and 3 through 0 for the selected result nibble. Acknowledgment means the request was seen. Wait for idle before writing instructions, buffers or configuration.

| Command | Argument | Use |
|---|---|---|
| 0 | nibble | Shift staging left four bits and append the nibble. The register holds 16 bits. |
| 1 | 0 | Append staging to program memory. |
| 2 | 0 or 1 | Clear buffers and fault. Argument 0 also clears program length. |
| 3 | 0 | Copy staging into the stretch register. |
| 4 | trigger | Run from address zero. TX starts with the low staging byte. RX, marker, outputs, counters and trace start clear. TX buffer playback rewinds. |
| 5 | 0 | Stop, including during a wait or delay. |
| 6 | page | Read RX, captured events or buffered replies. |
| 7 | 0 | Set the open-drain mask from the low staging byte. A set bit enables open drain. |
| 7 | 1, 2 or 3 | Queue a TX byte or read the RX byte count. |

For a first test, follow the [three-word example](info.md#how-to-test). For full commands, see [byte buffers](info.md#byte-buffers) and [trace readback](info.md#trace-readback). An integer passed as `tx` initializes the shift register. A byte string preloads up to 16 bytes for `pull`. Read the reply and trace before another run.

## Why the recorder is separate

A program that logs its own pin changes spends instructions doing so. Here the recorder samples in parallel. A two-stage synchronizer feeds the sequencer. Two matching stages carry the marker and enables alongside the pin samples. A trigger starts the timestamp at zero. The recorder saves the initial state and then records only changes. A long idle interval costs no extra entries.

That choice favors short exchanges around a trigger. The recorder keeps 32 events. It sets overflow on the next change and never stalls the sequencer. A 23-bit timer limits the window to about 419 ms. Pulses between samples can be missed. The [viewer](../viewer/index.html) has a longer history because the simulator can observe the bus throughout the run.

## Failure behavior

A failed fetch, illegal instruction, empty `pull`, full `push` or 65,536 consecutive misses on one `wait` stops execution, sets FAULT and releases the pins. The wait limit is about 3.28 ms. It does not stop an unconditional loop. The [stuck-clock program](faults.md) deliberately uses such a loop, so keep the dedicated host STOP command available.

An empty RUN or an attempt to append past either input capacity sets FAULT. Check the flag after loading. A later nonempty RUN clears it. Reset or deselection requires a reload. Use pull-ups for the open-drain examples. The timing numbers here refer to chip clocks and do not include pad or board delays.
