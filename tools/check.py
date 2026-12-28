"""Run a black-box Verilog regression on the assembled example programs."""
import argparse
import random
import subprocess
from hold import ROOT, assemble, examples


def check(full):
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    for name, src in examples():
        if src != (ROOT / "examples" / f"{name}.hp").read_text().strip():
            raise ValueError(f"stale example: {name}")
    for path in (ROOT / "examples").glob("*.hp"):
        (build / path.with_suffix(".hex").name).write_text(
            "".join(f"{w:04x}\n" for w in assemble(path.read_text())))
    n = 2500 if full else 5
    rng = random.Random(1531)
    (build / "vectors.hex").write_text("".join(
        f"{rng.randrange(256):02x} {rng.randrange(256):02x}\n" for _ in range(4*n+16)))
    subprocess.run(["iverilog", "-g2012", "-s", "protocols", "-o", "protocols.vvp",
                    "../src/project.v", "../test/protocols.sv"], cwd=build, check=True)
    subprocess.run(["vvp", "protocols.vvp", f"+N={n}"], cwd=build, check=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--full", action="store_true")
    check(cli.parse_args().full)
