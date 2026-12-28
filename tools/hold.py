"""Assembler, example firmware generator and four-bit host transport."""
import argparse
from pathlib import Path
import re
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
OPS = {
    "halt": (0x0000, ""), "drive": (0x1000, "pb"), "release": (0x2000, "p"),
    "wait": (0x3000, "pb"), "delay": (0x4000, "d"), "stretch": (0x5000, ""),
    "send": (0x6000, "pb"), "sample": (0x7000, "pb"), "load": (0x8000, "v"),
    "count": (0x9000, "v"), "repeat": (0xa000, "a"), "jne": (0xb000, "a"),
    "jump": (0xc000, "a"), "mark": (0xd000, "b"), "pull": (0xe000, ""),
    "push": (0xe100, ""), "more": (0xe200, "a"),
}
WIDTH = dict(p=3, b=1, d=12, v=8, a=6)


def assemble(source):
    labels, lines = {}, []
    for n, raw in enumerate(source.splitlines(), 1):
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        if line.endswith(":"):
            name = line[:-1]
            if not re.fullmatch(r"[A-Za-z_]\w*", name) or name in labels:
                raise ValueError(f"line {n}: invalid or duplicate label {name}")
            labels[name] = len(lines)
        else:
            lines.append((n, line))
    if not 1 <= len(lines) <= 64:
        raise ValueError("expected 1 to 64 instructions")
    result = []
    for n, line in lines:
        name, *args = line.split()
        if name not in OPS or len(args) != len(OPS[name][1]):
            raise ValueError(f"line {n}: bad instruction or operand count: {line}")
        word, fields = OPS[name]
        for field, arg in zip(fields, args):
            try:
                value = labels[arg] if field == "a" and arg in labels else int(arg, 0)
            except ValueError as e:
                raise ValueError(f"line {n}: unknown operand {arg}") from e
            if not 0 <= value < 1 << WIDTH[field] or (field == "a" and value >= len(lines)):
                raise ValueError(f"line {n}: out of range: {arg}")
            word |= value << (8 if field == "p" else 0)
        result.append(word)
    return result


def uart(baud, receive=False):
    period = round(20_000_000 / baud)
    if receive:
        return f"""# 8N1 receive on pin 1. Start with an idle line.
count 8
wait 1 0
delay {period + period // 2 - 2}
bits:
sample 1 1
delay {period - 3}
repeat bits
wait 1 1
halt"""
    return f"""# 8N1 on pin 0. RUN provides the byte.
drive 0 1
count 8
drive 0 0
delay {period - 2}
bits:
send 0 1
delay {period - 3}
repeat bits
drive 0 1
delay {period - 1}
halt"""


def spi(mode):
    idle = mode >> 1
    lead, trail = f"drive 1 {1-idle}", f"drive 1 {idle}"
    phase = ([f"{lead}", "send 2 0", "delay 7", trail, "delay 1", "sample 3 0", "delay 4"]
             if mode & 1 else
             ["send 2 0", "delay 6", lead, "delay 2", "sample 3 0", "delay 4", trail])
    lines = [f"# 1 MHz mode {mode}. CS, SCK, MOSI, MISO on pins 0..3.",
             "drive 0 1", trail, "drive 0 0", "count 8", "delay 8", "bits:",
             *phase, "repeat bits", "delay 9", "drive 0 1", "delay 9", "halt"]
    return "\n".join(lines)


def examples():
    for baud in (9600, 115200):
        for direction in ("tx", "rx"):
            yield f"uart_{direction}_{baud}", uart(baud, direction == "rx")
    for mode in range(4):
        yield f"spi_{mode}", spi(mode)


def transfer(command, value, payload=0):
    """Four staging nibbles, followed by the operation on that word."""
    if not 0 <= value <= 65535:
        raise ValueError("word out of range")
    return [(0, value >> s & 15) for s in (12, 8, 4, 0)] + [(command, payload)]


def commands(program, drain=0, stretch=0, tx=0, trigger=0):
    buffered = isinstance(tx, (bytes, bytearray))
    if buffered:
        if not 1 <= len(tx) <= 16:
            raise ValueError("TX buffer takes 1 to 16 bytes")
    elif not isinstance(tx, int) or not 0 <= tx <= 255:
        raise ValueError("tx must be a byte or a bytes object")
    if not (0 <= drain <= 255 and 1 <= len(program) <= 64):
        raise ValueError("bad pin mask, byte or program length")
    if trigger not in (0, 1, 2, *range(8, 16)):
        raise ValueError("invalid trigger")
    yield 2, 0
    yield from transfer(7, drain)
    for word in program:
        yield from transfer(1, word)
    yield from transfer(3, stretch)
    if buffered:
        for value in tx:
            yield (0, value >> 4)
            yield (0, value & 15)
            yield (7, 1)
        tx = 0
    yield from transfer(4, tx, trigger)


class Event(NamedTuple):
    cycle: int
    pins: int
    enables: int
    marker: int


def read_trace(read_page):
    """Read a stopped capture through command 6, including truncation flags."""
    header = read_page(2) | read_page(3) << 4
    count = header & 63
    if count > 32:
        raise ValueError("invalid trace length")
    events = []
    for _ in range(count):
        raw = sum(read_page(i+4) << (4*i) for i in range(10))
        events.append(Event(raw >> 16 & 0x7fffff, raw & 255, raw >> 8 & 255, raw >> 39))
    return events, bool(header & 64), bool(header & 128)


class Host:
    """Supply callbacks write_ui(byte), read_uo() and tick() after board reset."""
    def __init__(self, write_ui, read_uo, tick):
        self.write, self.read, self.tick = write_ui, read_uo, tick
        self.toggle = 0

    def send(self, cmd, payload=0):
        if not (0 <= cmd < 8 and 0 <= payload < 16):
            raise ValueError("invalid command or nibble")
        bus = cmd << 4 | payload
        self.write(self.toggle | bus)
        self.tick()
        self.tick()
        self.toggle ^= 128
        self.write(self.toggle | bus)
        for _ in range(32):
            self.tick()
            status = self.read()
            if status & 128 == self.toggle:
                return status
        raise TimeoutError("host command not acknowledged")

    def run(self, program, **settings):
        if self.read() & 64:
            raise RuntimeError("still running")
        # Reject bad input before clearing the program already on the device.
        for cmd in list(commands(program, **settings)):
            if self.send(*cmd) & 32:
                raise RuntimeError("load failed")

    def _wait(self, limit):
        for _ in range(limit):
            status = self.read()
            if not status & 64:
                if status & 32:
                    raise RuntimeError("sequencer fault")
                return
            self.tick()
        self.send(5)
        raise TimeoutError("program stopped by host")

    def result(self, limit=100000):
        self._wait(limit)
        return (self.send(6, 0) & 15) | ((self.send(6, 1) & 15) << 4)

    def read_bytes(self, limit=100000):
        """Wait for HALT, then drain the bytes saved by PUSH in program order."""
        self._wait(limit)
        size = (self.send(7, 2) & 15) | ((self.send(7, 3) & 15) << 4)
        if size > 16:
            raise ValueError("invalid RX length")
        return bytes((self.send(6, 14) & 15) | ((self.send(6, 15) & 15) << 4)
                     for _ in range(size))

    def trace(self):
        if self.read() & 64:
            raise RuntimeError("wait for capture to finish")
        return read_trace(lambda page: self.send(6, page) & 15)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("file", type=Path, nargs="?")
    parser.add_argument("--generate", action="store_true")
    parser.add_argument("--bus", action="store_true", help="emit command and payload bytes")
    tx = parser.add_mutually_exclusive_group()
    tx.add_argument("--tx", type=lambda s: int(s, 0), default=0)
    tx.add_argument("--tx-hex", dest="tx", type=bytes.fromhex, help="1 to 16 bytes for PULL")
    for name in ("stretch", "drain", "trigger"):
        parser.add_argument("--" + name, type=lambda s: int(s, 0), default=0)
    args = parser.parse_args()
    if args.generate:
        for name, source in examples():
            (ROOT / "examples" / f"{name}.hp").write_text(source + "\n", newline="\n")
    if args.file:
        program = assemble(args.file.read_text())
        if args.bus:
            try:
                stream = list(commands(program, args.drain, args.stretch, args.tx, args.trigger))
            except ValueError as error:
                parser.error(str(error))
            for cmd, nibble in stream:
                print(f"{cmd << 4 | nibble:02x}")
        else:
            for instruction in program:
                print(f"{instruction:04x}")
    elif not args.generate:
        parser.error("provide a .hp program or --generate")
