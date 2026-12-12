"""Build and check the single public EOS R5 target. Never install it or open a device."""
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def run(script, *args):
    subprocess.run([sys.executable, "-X", "utf8", "-B", str(ROOT/"tools"/script), *map(str,args)],
                   check=True, cwd=ROOT)


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--rom", type=Path, required=True, help="your original EOS R5 2.2.1 main ROM")
    args.add_argument("--llvm", type=Path, required=True, help="LLVM 22.1.3 bin directory")
    options = args.parse_args()
    rom, llvm = options.rom.resolve(), options.llvm.resolve()
    work = ROOT/"build"/datetime.now().strftime("v1-%Y%m%d-%H%M%S-%f")
    if not __debug__:
        args.error("Run with assertions enabled.")
    run("r5_build.py", "single_uhd120_display", "--rom", rom, "--llvm", llvm, "--output", work)
    run("r5_verify.py", work, "--rom", rom)
    run("make_patcher.py", work, "--rom", rom, "--check")
    reference = json.loads((ROOT/"patches/v1.json").read_bytes())
    test = json.loads((work/"verification.json").read_bytes())
    data = (work/"AUTOEXEC.BIN").read_bytes()
    if (len(test["passed"]) != 299 or len(data) != 48576 or
            hashlib.sha256(data).hexdigest() != test["image_sha256"] or
            test["image_sha256"] != reference["sha256"]):
        raise SystemExit("Verification failed. Do not install any intermediate files.")
    # Write only after all checks pass. No overwrite and no implicit device selection.
    out = ROOT/"dist"/work.name/"AUTOEXEC.BIN"
    out.parent.mkdir(parents=True,exist_ok=False)
    with out.open("xb") as handle:
        handle.write(data)
    if out.read_bytes() != data:
        raise SystemExit("Readback failed. Do not install.")
    print("Verified local file:", out)
    print("SHA-256:", reference["sha256"])


if __name__ == "__main__":
    main()
