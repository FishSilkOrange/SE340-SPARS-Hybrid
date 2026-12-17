"""Compare the browsable C++ files with a clean application of timing.patch."""
import argparse
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
REVISION = "2127ad480d0466d1289c1386c6cf1eb761a85c37"
PREFIX = Path("Spars/prf/app/src/main/cpp")
FILES = ("utils/DrawResourceCollectorQueue.cpp", "utils/DrawResourceCollectorQueue.h",
         "engine2d/DrawTask.h", "VulkanMain.cpp")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, default=HERE.parent/"upstream")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        subprocess.run(["git","init","-q"], cwd=work, check=True)
        for file in FILES:
            target = work/PREFIX/file
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(subprocess.check_output(
                ["git","-C",args.upstream,"show",f"{REVISION}:{PREFIX/file}"]))
        subprocess.run(["git","apply",*[f"--include={PREFIX/file}" for file in FILES],
                        HERE/"timing.patch"], cwd=work, check=True)
        for file in FILES:
            if (work/PREFIX/file).read_bytes() != (HERE/"src"/file).read_bytes():
                raise SystemExit(f"Snapshot mismatch: {file}")
            print("PASS", file)


if __name__ == "__main__":
    main()
