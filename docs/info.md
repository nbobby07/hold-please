## How it works

Hold Please runs a 64-word program at 20 MHz. Each 16-bit instruction can drive or release a pin, shift data, branch, mark an event, or wait. An adjustable delay lets you reproduce a timing failure without changing the program. Each bidirectional pin can operate in open-drain mode.

## How to test

Set all inputs low and hold reset low for at least three clocks. Release reset. Put the command in UI 6 through 4 and payload in UI 3 through 0. Allow two clocks of setup, toggle UI 7, and hold until UO 7 matches. Use command 0 for each of four nibbles, most significant first, then command 1 to append the word.

Load 0x1001, 0x3100, 0x0000. Drive protocol pin 1 high and use command 4 to start. Pin 0 goes high. Drive pin 1 low to finish and release pin 0. Command 5 stops execution. Reset or deselection requires reloading.

## External hardware

Use a 3.3 V host to load programs and read status. For I2C connect external pull-ups to SCL and SDA and use open-drain mode on both pins. Check the program and wiring before enabling push-pull outputs.

## Trace readback

Set the low nibble of RUN (command 4) to 0 for no trace, 1 to start immediately, 2 to wait for a high firmware marker, or 8 through 15 for a rising edge on pin 0 through 7. A high pin at startup alone does not count as an edge. The original RUN command with zero payload still works. Each RUN clears the previous recording.

The first event is the trigger sample at cycle 0. Each subsequent change of pin levels, output enables or marker adds one snapshot. Two register stages align the enables and marker with the sampled inputs. The last sample is taken just before the sequencer stops. Events after HALT are outside the recording. Pulses between clocks can be missed.

Wait for BUSY (UO 6) to clear. Use command 6 and read UO 3 through 0 after each acknowledgment.

| Payload | Result |
|---|---|
| 0, 1 | Receive byte, low and high nibbles |
| 2 | Rewind and read event count bits 3 through 0 |
| 3 | Count bits 5 and 4 in the low two bits, buffer overflow in bit 2, time limit in bit 3 |
| 4 through 13 | Ten nibbles of one event, least significant first. Reading 13 advances to the next event. |

Each 40-bit event holds the pins in bits 7 through 0, output enables in bits 15 through 8, elapsed cycles in bits 38 through 16 and marker in bit 39. A set enable means the chip was driving the pin. After the last event, reads return zero. Read exactly the reported count since an all-zero event can be valid.

The 33rd event sets overflow and leaves the first 32 intact. The 23-bit timestamp stops recording at about 419 ms at 20 MHz. Neither condition stops the sequencer. The Python `Host.trace()` helper returns events, overflow and time-limit flags.
