"""Run a black-box Verilog regression on the assembled example programs."""
import argparse
import csv
import json
import random
import subprocess
from faults import SCENARIOS, sensor
from hold import ROOT, assemble, commands, examples, read_trace
from reference import compare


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


def build_viewer(build, update):
    viewer = ROOT / "viewer"
    runs = {speed: {name: [] for name in SCENARIOS} for speed in (100, 400)}
    # Most of the 201 reads are identical. Keep the read order and store each
    # distinct waveform once, including marker changes after the first NACK.
    waves = []
    for line in (build / "waves.txt").read_text().splitlines():
        key, value = line.split()
        if key in SCENARIOS:
            reads = runs[int(value)][key]
            edges = []
        elif key == "end":
            assert edges[0][0] == 0 and edges[-1][0] < int(value)
            assert all(a[0] < b[0] for a, b in zip(edges, edges[1:]))
            wave = dict(end=int(value), edges=edges)
            if wave not in waves:
                waves.append(wave)
            reads.append(waves.index(wave))
        else:
            edges.append([int(key), int(value)])
    for cases in runs.values():
        for name, reads in cases.items():
            assert len(reads) == (201 if name == "intermittent" else 1)
            for number, index in enumerate(reads, 1):
                edges = waves[index]["edges"]
                bits = [b >> 1 & 1 for (_, a), (_, b) in zip(edges, edges[1:])
                        if not a & 1 and b & 1]
                nack = name == "nack" or (name == "intermittent" and number % 100 == 0)
                assert bits[8] == nack
                if not nack and name != "stuck":
                    assert bits[9:17] == list(map(int, "10101111" if name == "corrupt" else "00101010"))
    data = "const captures = " + json.dumps(dict(runs=runs, waves=waves), separators=(",", ":")) + ";\n"
    fixture = viewer / "traces.js"
    if update:
        fixture.write_text(data, encoding="utf-8", newline="\n")
    elif fixture.read_text(encoding="utf-8") != data:
        raise ValueError("viewer traces changed, run python tools/check.py --faults --update-viewer")
    page = (viewer / "index.html").read_text(encoding="utf-8")
    html = page.replace('<script src="traces.js"></script>', f"<script>{data}</script>")
    assert html != page
    (build / "hold-please.html").write_text(html, encoding="utf-8")


def check(full, faults_only=False, update=False):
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
    # Scan set 2: press A, break prefix, release A.
    key = bytes.fromhex("1c f0 1c")
    payload = bytes(b for code in key for b in (code, 1 - code.bit_count() % 2))
    cases["ps2"] = dict(program=assemble((ROOT / "examples/ps2_keyboard.hp").read_text()),
                        drain=3, tx=payload)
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
    compare(build / "pins.log")
    build_viewer(build, update)
    if not faults_only:
        check_captures(build)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--full", action="store_true")
    mode.add_argument("--faults", action="store_true", help="only run the six I2C fault cases")
    cli.add_argument("--update-viewer", action="store_true", help="replace the bundled simulation traces")
    args = cli.parse_args()
    check(args.full, args.faults, args.update_viewer)
