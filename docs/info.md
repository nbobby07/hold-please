## How it works

Hold Please runs a 64-word program at 20 MHz. Each 16-bit instruction can drive or release a pin, shift data, branch, mark an event, or wait. An adjustable delay lets you reproduce a timing failure without changing the program. Each bidirectional pin can operate in open-drain mode.

## How to test

Set all inputs low and hold reset low for at least three clocks. Release reset. Put the command in UI 6 through 4 and payload in UI 3 through 0. Allow two clocks of setup, toggle UI 7, and hold until UO 7 matches. Use command 0 for each of four nibbles, most significant first, then command 1 to append the word.

Load 0x1001, 0x3100, 0x0000. Drive protocol pin 1 high and use command 4 to start. Pin 0 goes high. Drive pin 1 low to finish and release pin 0. Command 5 stops execution. Reset or deselection requires reloading.

## External hardware

Use a 3.3 V host to load programs and read status. For I2C connect external pull-ups to SCL and SDA and use open-drain mode on both pins. Check the program and wiring before enabling push-pull outputs.
