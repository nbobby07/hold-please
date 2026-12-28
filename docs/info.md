## How it works

Hold Please runs a 64-word program at 20 MHz. Each 16-bit instruction can drive or release a pin, shift data, branch, mark an event, or wait. An adjustable delay lets you reproduce a timing failure without changing the program. Each bidirectional pin can operate in open-drain mode.

## How to test

Set all inputs low and hold reset low for at least three clocks. Release reset. Put the command in UI 6 through 4 and payload in UI 3 through 0. Allow two clocks of setup, toggle UI 7, and hold until UO 7 matches. Use command 0 for each of four nibbles, most significant first, then command 1 to append the word.

Load 0x1001, 0x3100, 0x0000. Drive protocol pin 1 high and use command 4 to start. Pin 0 goes high. Drive pin 1 low to finish and release pin 0. Command 5 stops execution. Reset or deselection requires reloading.

## External hardware

Use a 3.3 V host to load programs and read status. For I2C connect external pull-ups to SCL and SDA and use open-drain mode on both pins. Check the program and wiring before enabling push-pull outputs.

## Byte buffers

TX and RX each hold 16 bytes. Load TX while the chip is idle. RUN starts at the first TX byte and discards any unread reply. You can repeat the same transaction with another RUN. Read the reply first if you want to keep it.

The shift registers still handle one bit at a time. Firmware decides where a byte begins and ends. Each of these instructions takes one clock.

| Instruction | Word | Effect |
|---|---|---|
| `pull` | 0xE000 | Copy the next TX byte into the send register and advance. |
| `push` | 0xE100 | Save the receive register in RX. Leave the register alone. |
| `more label` | 0xE200 + address | Jump if another TX byte is available. The bit counter is untouched. |

In the mode 0 SPI example, each half of a clock period lasts ten chip cycles. After the eighth falling edge the chip executes `push`, `delay 0`, `more`, `pull`, `count 7`, `send` and `delay 2`. The two delays cost one and three cycles respectively. That leaves the next rising edge exactly ten cycles after the falling edge.

Use these commands with BUSY low. The command and payload are shown separately in decimal.

| Command | Payload | Effect |
|---|---|---|
| 2 | 0 | Clear the program, both buffers and FAULT. |
| 2 | 1 | Clear both buffers and FAULT, keeping the program. |
| 0 | 0 to 15 | Shift in one nibble. For a byte, send the high nibble first. |
| 7 | 1 | Append the low byte of the staging register to TX. |
| 7 | 2, then 3 | Read the unread RX count, low nibble first. A full buffer returns 0 then 1. |
| 6 | 14, then 15 | Read the low and high nibbles of the oldest RX byte. Reading 15 advances to the next byte. |

For example, to queue 0x9F, send the seven-bit command values 0x09, 0x0F, 0x71 in order. The request toggle still applies to each one.

An empty RX read returns zero, which is also a valid data byte. Use the count to tell them apart. A seventeenth TX write sets FAULT and keeps the first 16 bytes. An empty `pull` or a seventeenth `push` sets FAULT, stops execution and releases the pins. UO 5 carries FAULT and UO 6 carries BUSY.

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
