"""Offline replay of the archived Android measurements. No device is accessed."""
import argparse
import csv
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent


def replay(n, target):
    evidence = Path(f"management/phase{n}")
    reference = evidence / ("validated" if n == 5 else "parsed")
    script = {3: "parse", 4: "parse", 5: "validate", 6: "analyze"}[n]
    inputs = [evidence / "raw"]
    if n in (3, 4):
        pattern = "*/*/diagnostics.log" if n == 3 else "smoke/*/*/diagnostics.log"
        inputs = sorted(p.relative_to(ROOT) for p in (ROOT / evidence).glob(pattern))
    subprocess.run([sys.executable, "-B", f"code/phase{n}/{script}.py",
                    *inputs, "--out", target], cwd=ROOT, check=True)
    tables = sorted((ROOT / reference).glob("*.csv"))
    if not tables:
        raise FileNotFoundError(reference)
    for original in tables:
        if original.read_bytes() != (target / original.name).read_bytes():
            raise ValueError(f"Replay differs from {original.relative_to(ROOT)}")
    print(f"PASS  Phase {n}  {len(tables)} CSV files reproduced", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true", help="include diagnostics and pixel tests (requires ffmpeg)")
    args = parser.parse_args()
    records = (ROOT / "SHA256SUMS").read_text().splitlines()
    for record in records:
        expected, name = record.split("  ", 1)
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Checksum mismatch for {name}")
    print(f"PASS  {len(records)} files verified", flush=True)
    with tempfile.TemporaryDirectory() as work:
        for n in ([3, 4, 5, 6] if args.full else [6]):
            replay(n, Path(work) / str(n))
        target = Path(work) / "figure.svg"
        subprocess.run([sys.executable, "-B", "figure5.py", Path(work) / "6/pairs.csv", target],
                       cwd=ROOT, check=True)
        if target.read_bytes() != (ROOT / "figure5.svg").read_bytes():
            raise ValueError("Figure 5 differs from the archived SVG")
        print("PASS  Figure 5 reproduced from paired measurements")
        with (Path(work) / "6/runs.csv").open() as stream:
            runs = list(csv.DictReader(stream))
        print(f"{len(runs)} launches, {sum(int(r['frames']) for r in runs):,} measured frames")


if __name__ == "__main__":
    main()
