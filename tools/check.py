"""Run a black-box Verilog regression on the assembled example programs."""
import argparse
import csv
import random
import subprocess
from faults import SCENARIOS, sensor
from hold import ROOT, assemble, commands, examples, read_trace


def check_captures(build):
    runs = [(speed, reader) for speed in (100, 400) for reader in ("early", "corrected")]
    with (build / "recorder.csv").open("w", newline="") as f:
        out = csv.writer(f)
        out.writerow(["kHz", "reader", "cycle", "SCL", "SDA", "sample", "marker", "enables"])
        for (speed, reader), line in zip(runs, (build / "captures.hex").read_text().splitlines(), strict=True):
            nibbles = iter(line)
            events, overflow, expired = read_trace(lambda _: int(next(nibbles), 16))
            assert not (overflow or expired) and next(nibbles, None) is None
            assert events[0].cycle == 0 and events[0].marker == 1
            assert all(a.cycle < b.cycle for a, b in zip(events, events[1:]))
            for e in events:
                out.writerow([speed, reader, e.cycle, e.pins & 1, e.pins >> 1 & 1,
                              int(not (e.pins & 4)), e.marker, e.enables])
            sample, = (e for e in events if not e.pins & 4)
            valid = next(e for e in events if not e.pins & 2)
            rise = next(e for e in events if e.pins & 1)
            assert valid.enables == 3 and rise.enables == 2
            if reader == "early":
                assert sample.cycle + 1 == valid.cycle and sample.pins & 3 == 2
            else:
                assert sample.cycle > rise.cycle and sample.pins & 3 == 1
            print(f"{speed} kHz {reader}: sample {sample.cycle}, "
                  f"SDA valid {valid.cycle}, SCL rise {rise.cycle} (cycles after marker)")


def check(full, faults_only=False):
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    for name, src in examples():
        if src != (ROOT / "examples" / f"{name}.hp").read_text().strip():
            raise ValueError(f"stale example: {name}")
    for path in (ROOT / "examples").glob("*.hp"):
        (build / path.with_suffix(".hex").name).write_text(
            "".join(f"{w:04x}\n" for w in assemble(path.read_text())))
    assert sensor()["program"] == assemble((ROOT / "examples/sensor.hp").read_text())
    cases = {name: sensor(name) for name in SCENARIOS}
    cases["corrupt"] = sensor("corrupt", mask=0x85)
    cases["every3"] = sensor("intermittent", every=3)
    for name, settings in cases.items():
        (build / f"{name}.bus").write_text(
            "".join(f"{cmd << 4 | payload:02x}\n" for cmd, payload in commands(**settings)))
    n = 2500 if full else 5
    rng = random.Random(1531)
    (build / "vectors.hex").write_text("".join(
        f"{rng.randrange(256):02x} {rng.randrange(256):02x}\n" for _ in range(4*n+16)))
    subprocess.run(["iverilog", "-g2012", "-s", "protocols", "-o", "protocols.vvp",
                    "../src/project.v", "../test/protocols.sv"], cwd=build, check=True)
    option = "+faults-only" if faults_only else f"+N={n}"
    subprocess.run(["vvp", "protocols.vvp", option], cwd=build, check=True)
    if not faults_only:
        check_captures(build)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--full", action="store_true")
    mode.add_argument("--faults", action="store_true", help="only run the six I2C fault cases")
    args = cli.parse_args()
    check(args.full, args.faults)
