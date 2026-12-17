"""Check the stock SPARS emulator APK against the pinned upstream checkout."""
from pathlib import Path
import argparse
import hashlib
import os
import struct
import subprocess
import zipfile
import tempfile

HERE = Path(__file__).resolve().parent
PIN = "2127ad480d0466d1289c1386c6cf1eb761a85c37"


def run(*args):
    return subprocess.check_output(args, text=True).strip()


def require(condition, message):
    if not condition:
        raise SystemExit("FAIL " + message)


def verify(apk, upstream, tools):
    sha = run("git", "-C", upstream, "rev-parse", "HEAD")
    require(sha == PIN, "Unexpected revision")
    require(not run("git", "-C", upstream, "status", "--porcelain"), "Upstream tree differs")
    print(f"Original clean checkout: {sha}")
    main = upstream / "Spars/prf/app/src/main"
    with zipfile.ZipFile(apk) as archive:
        require(archive.testzip() is None, "APK CRC error")
        paths = archive.namelist()
        require("AndroidManifest.xml" in paths and "classes.dex" in paths, "Missing Android entrypoints")
        lib = archive.read("lib/x86_64/libprf-android.so")
        require(lib[:6] == b"\x7fELF\x02\x01" and struct.unpack_from("<H", lib, 18)[0] == 62,
                "Native library must be little-endian ELF64, x86_64")
        print("SPARS native library: ELF64 x86_64,", len(lib), "bytes")
        for directory in ("RSTree", "Texture"):
            files = [p for p in (main/"assets"/directory).rglob("*")
                     if p.is_file() and not p.name.startswith(".")]
            require(files, "No source assets")
            for p in files:
                require(archive.read(p.relative_to(main).as_posix()) == p.read_bytes(),
                        f"Asset mismatch: {p.name}")
            print(f"Byte-identical {directory} files: {len(files)}")
        shaders = [p for p in (main/"shaders").iterdir() if p.suffix in (".vert",".frag")]
        require(len(shaders) == 10, "Unexpected upstream shader count")
        validator = tools.parent.parent/"ndk/23.1.7779620/shader-tools/linux-x86_64/spirv-val"
        for shader in shaders:
            spv = archive.read("assets/shaders/" + shader.name + ".spv")
            require(spv[:4] == b"\x03\x02\x23\x07", "Invalid SPIR-V header: " + shader.name)
            with tempfile.NamedTemporaryFile(suffix=".spv") as tmp:
                tmp.write(spv)
                tmp.flush()
                run(validator, "--target-env", "vulkan1.0", tmp.name)
        print(f"SPIR-V shaders validated for Vulkan 1.0: {len(shaders)}")
    run(tools/"zipalign", "-c", "4", apk)
    print("4-byte alignment verified")
    manifest = run(tools/"aapt", "dump", "badging", apk)
    for expected in ("package: name='com.android.prf'", "launchable-activity: name='com.android.prf.MainActivity'",
                     "sdkVersion:'24'", "targetSdkVersion:'31'"):
        require(expected in manifest, "Unexpected APK manifest: " + expected)
    for line in manifest.splitlines():
        if line.startswith(("package:", "launchable-activity:", "sdkVersion:", "targetSdkVersion:", "native-code:")):
            print(line)
    print(run(tools/"apksigner", "verify", "--verbose", apk))
    print(f"SHA-256: {hashlib.sha256(apk.read_bytes()).hexdigest()}")
    print("PASS - static APK checks only. Runtime, graphics and performance remain untested.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("apk", type=Path)
    parser.add_argument("--upstream", type=Path, default=HERE.parent/"upstream")
    parser.add_argument("--tools", type=Path, default=Path(os.getenv("ANDROID_HOME","."))/"build-tools"/"30.0.2")
    args = parser.parse_args()
    verify(args.apk,args.upstream,args.tools)
