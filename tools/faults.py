"""Build one I2C target program and its host settings."""
import argparse

if __package__:
    from .hold import ROOT, assemble, commands
else:
    from hold import ROOT, assemble, commands

SCENARIOS = ("normal", "delay", "corrupt", "nack", "stuck", "intermittent", "setup")


def _periodic(every):
    # There's one loop counter. Spend program space on the bit loops so
    # REPEAT can count addressed reads without help from the host.
    address = "wait 0 1\nsample 1 0\nwait 0 0\n" * 8
    bits = []
    level = 0  # ACK already pulled SDA low.
    for bit in "00101010":
        if int(bit) != level:
            bits.append(f"drive 1 {bit}")
            level = int(bit)
        bits.extend(("wait 0 1", "wait 0 0"))
    body = "\n".join(bits)
    return f"""count {every}
idle:
wait 0 1
wait 1 1
wait 1 0
wait 0 0
{address}load 0x91
jne ninth
repeat reply
count {every}
mark 1
jump ninth
reply:
drive 1 0
wait 0 1
wait 0 0
{body}
ninth:
release 1
wait 0 1
wait 0 0
jump idle
"""


def sensor(fault="normal", *, value=42, cycles=None, mask=None, every=None):
    """Return keyword arguments for Host.run or commands. Arm on an idle bus."""
    if fault not in SCENARIOS:
        raise ValueError(f"unknown fault: {fault}")
    for name, option, mode, maximum in (
        ("cycles", cycles, "delay", 65535),
        ("mask", mask, "corrupt", 255),
        ("every", every, "intermittent", 255),
    ):
        if option is not None:
            if fault != mode:
                raise ValueError(f"{name} only applies to {mode}")
            if type(option) is not int or not 1 <= option <= maximum:
                raise ValueError(f"{name} must be 1..{maximum}")
    if type(value) is not int or not 0 <= value <= 255:
        raise ValueError("value must fit in a byte")
    if fault in ("intermittent", "stuck", "nack") and value != 42:
        raise ValueError(f"{fault} does not take a custom reply")
    if fault == "setup" and value >= 128:
        raise ValueError("setup needs a zero first bit so SDA actually falls")

    source = (ROOT / "examples/sensor.hp").read_text()
    address, rest = source.split("ack:\n")
    ack, rest = rest.split("reply:\n")
    _, rest = rest.split("prepare:\n")
    prepare, rest = rest.split("setup:\n")
    setup, clock = rest.split("clock:\n")
    stretch = 0
    if fault == "intermittent":
        source = _periodic(every or 100)
    elif fault == "nack":
        source = address + "mark 1\nwait 0 1\nwait 0 0\ndone:\nhalt"
    elif fault == "stuck":
        source = address + ack + "mark 1\nhold:\njump hold\ndone:\nhalt"
    else:
        if fault == "delay":
            stretch = cycles or 142
        elif fault == "corrupt":
            value ^= mask or 1
        elif fault == "setup":
            # Wait out the controller's low period, then release SCL one
            # cycle after the first data transition instead of eight.
            stretch = 142
            setup = ""
        source = address + ack + f"load {value}\n" + prepare + setup + clock
    return dict(program=assemble(source), drain=3, stretch=stretch, trigger=2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fault", choices=SCENARIOS)
    parser.add_argument("--value", type=lambda s: int(s, 0), default=42)
    parser.add_argument("--cycles", type=int, help="extra delay cycles (default 142)")
    parser.add_argument("--mask", type=lambda s: int(s, 0), help="XOR mask (default 1)")
    parser.add_argument("--every", type=int, help="NACK every Nth read (default 100)")
    try:
        settings = sensor(**vars(parser.parse_args()))
    except ValueError as error:
        parser.error(str(error))
    for cmd, payload in commands(**settings):
        print(f"{cmd << 4 | payload:02x}")
