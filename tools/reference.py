"""Replay a testbench pin log against a separate interpreter for the wire format."""
from collections import deque


class Sequencer:
    def __init__(self):
        self.program = []
        self.payload = []
        self.received = deque()
        self.inputs = deque([(0, 0), (0, 0)])
        self.ack = self.stage = self.stretch = self.drain = 0
        self.busy = self.fault = self.marker = self.page = 0
        self.data = self.driving = self.rx = self.pc = 0
        self.readback = None
        self.reset_trace(0)

    def reset_trace(self, trigger):
        self.trigger = trigger
        self.events = []
        self.origin = None
        self.flags = 0
        self.index = 0

    def record(self, now, bus, enables):
        if self.origin is None:
            rising = bus & ~self.previous_bus
            if not (self.trigger == 1 or (self.trigger == 2 and self.marker)
                    or (self.trigger >= 8 and rising & (1 << (self.trigger - 8)))):
                return
            self.origin = now
            self.last = None
        age = now - self.origin
        state = self.marker << 39 | enables << 8 | bus
        if state != self.last:
            if len(self.events) == 32:
                self.flags |= 4
            else:
                self.events.append(state | age << 16)
                self.last = state
        if age == 0x7fffff:
            self.flags |= 8

    def read(self, page):
        self.page = page & 1
        if page < 2:
            return None  # live RX register
        if page == 2:
            self.index = 0
            return len(self.events) % 16
        if page == 3:
            return self.flags | len(self.events) // 16
        if page < 14:
            if self.index == len(self.events):
                return 0
            event = self.events[self.index]
            if page == 13:
                self.index += 1
            return event >> (4 * (page - 4)) & 15
        if self.busy or not self.received:
            return 0
        return self.received.popleft() >> 4 if page == 15 else self.received[0] & 15

    def command(self, host, now):
        self.ack = host & 128
        cmd, arg = divmod(host & 127, 16)
        if cmd == 6:
            self.readback = self.read(arg)
        elif cmd == 5:
            self.busy = False
        elif self.busy:
            return
        elif cmd == 0:
            self.stage = (self.stage * 16 + arg) % 65536
        elif cmd == 1:
            if len(self.program) == 64:
                self.fault = True
            else:
                self.program.append(self.stage)
        elif cmd == 2:
            if arg != 1:
                self.program.clear()
            self.payload.clear()
            self.received.clear()
            self.fault = False
        elif cmd == 3:
            self.stretch = self.stage
        elif cmd == 4:
            self.busy = bool(self.program)
            self.fault = not self.busy
            self.pc = self.data = self.driving = self.rx = self.counter = self.marker = 0
            self.tx = self.stage % 256
            self.pending = deque(self.payload)
            self.received.clear()
            self.ready = now + 1
            self.deadline = None
            self.readback = None
            self.reset_trace(arg)
        elif arg == 0:
            self.drain = self.stage % 256
        elif arg == 1:
            if len(self.payload) == 16:
                self.fault = True
            else:
                self.payload.append(self.stage % 256)
        elif arg in (2, 3):
            self.readback = len(self.received) >> (4 * (arg - 2)) & 15

    def execute(self, now, pins):
        if self.pc >= len(self.program):
            self.busy, self.fault = False, True
            return
        word = self.program[self.pc]
        op, arg = divmod(word, 4096)
        pin = 1 << (arg >> 8 & 7)
        bit = arg & 1
        dest = arg & 63
        self.pc += 1
        if op == 0:
            self.busy = False
        elif op in (1, 6):
            if op == 6:
                if bit:
                    self.tx, bit = divmod(self.tx, 2)
                else:
                    bit, self.tx = divmod(2 * self.tx, 256)
            self.driving |= pin
            self.data = self.data | pin if bit else self.data & ~pin
        elif op == 2:
            self.driving &= ~pin
        elif op == 3:
            if bool(pins & pin) == bit:
                self.deadline = None
            else:
                self.pc -= 1
                if self.deadline is None:
                    self.deadline = now + 65535
                if now == self.deadline:
                    self.busy, self.fault = False, True
        elif op in (4, 5):
            self.ready = now + 1 + (arg if op == 4 else self.stretch)
        elif op == 7:
            value = int(bool(pins & pin))
            self.rx = self.rx // 2 + value * 128 if bit else (2 * self.rx + value) % 256
        elif op == 8:
            self.tx = arg % 256
        elif op == 9:
            self.counter = arg % 256
        elif op == 10:
            self.counter = (self.counter - 1) % 256
            if self.counter:
                self.pc = dest
        elif op in (11, 12):
            if op == 12 or self.tx != self.rx:
                self.pc = dest
        elif op == 13:
            self.marker = bit
        elif word == 0xe000 and self.pending:
            self.tx = self.pending.popleft()
        elif word == 0xe100 and len(self.received) < 16:
            self.received.append(self.rx)
        elif 0xe200 <= word < 0xe240:
            if self.pending:
                self.pc = dest
        else:
            self.busy, self.fault = False, True

    def tick(self, now, inputs):
        # The bench logs the state just before the edge. This tick returns
        # those outputs, then advances the interpreter for the next sample.
        enabled = inputs >> 16 == 3
        data = self.data & ~self.drain
        oe = self.driving & ~(self.data & self.drain) if enabled and self.busy else 0
        result = self.readback
        if result is None:
            result = self.rx >> (4 * self.page) & 15
        status = self.ack | self.busy << 6 | self.fault << 5 | self.marker << 4 | result
        outputs = status << 16 | data << 8 | oe
        if not enabled:
            self.__init__()
            return outputs

        bus = inputs & 255 & (data | ~oe)
        host, pins = self.inputs.popleft()
        self.inputs.append((inputs >> 8 & 255, bus))
        running = self.busy
        # Capture in pin time. The host reads the trace only after HALT,
        # once the hardware's two synchronization stages have drained.
        if running and self.trigger and not self.flags:
            self.record(now, bus, oe)
        self.previous_bus = bus
        if host & 128 != self.ack:
            self.command(host, now)
        if running and self.busy and now >= self.ready:
            self.execute(now, pins)
        return outputs


def compare(path):
    """Expand intervals of unchanged pins, checking every cycle after initial reset."""
    chip = Sequencer()
    with path.open() as log:
        first, stimulus, observed = next(log).split()
        if first != "1":
            raise ValueError("missing initial reset sample")
        start = 1
        for line in log:
            end, *fields = line.split()
            end = int(end)
            if end <= start:
                raise ValueError(f"invalid interval {start}..{end}")
            inputs, actual = int(stimulus, 16), int(observed, 16)
            for cycle in range(start, end):
                pc = chip.pc
                expected = chip.tick(cycle, inputs)
                if expected != actual:
                    raise AssertionError(
                        f"cycle {cycle}, PC {pc}, inputs {stimulus}, status/data/OE "
                        f"expected {expected:06x}, got {actual:06x}")
            if fields == ["end"]:
                print(f"Reference matched {end-1:,} cycles")
                return
            start, (stimulus, observed) = end, fields
    raise ValueError("incomplete pin log")
