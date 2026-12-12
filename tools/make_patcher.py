"""Export the GPL code sections only. Always leave the 4096-byte camera page out."""
# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
import base64
import html
import json
from pathlib import Path

import r5_build as b
from contracts import thumb_branch

ROOT = b.ROOT
NAME = "Canon-R5-221-Video-Patcher.html"


def describe(build, data):
    # Both the image hash and the page location belong to this specific release.
    startup, _ = b.admit(data)
    b.plan(b.UHD_LONG, data)
    image = (build/"AUTOEXEC.BIN").read_bytes()
    b.require(len(image) == 48576 and b.sha(image) == b.IMAGE_SHA256, "Unexpected image")
    syms = json.loads((build/"symbols.json").read_bytes())
    page = syms["_resident_load_offset"] + syms["copied_startup"] - syms["_resident_start"]
    b.require(page == 1152 and len(startup) == 4096, "Unexpected page placement")
    fw, groups = b.rom.load_reference()
    original = fw["main_start"] - b.rom.BASE
    patches = []
    for p in fw["patches"]:
        off = p["offset"]
        change = thumb_branch(syms["copied_startup"] + off, syms[p["symbol"]] | 1, link=p["link"])
        b.require(len(change) == 4 and 0 <= off <= 4092, "Unexpected branch size")
        patches.append([off, change.hex()])
    b.require(len(patches) == 7, "Unexpected edit count")
    proof = bytearray(startup)
    for offset, branch in patches:
        proof[offset:offset+4] = bytes.fromhex(branch)
    b.require(bytes(proof) == image[page:page+4096], "Camera page does not match original with declared edits")
    checks = [[v["address"] - b.rom.BASE, v["bytes"], v["sha256"]]
              for group in groups.values() for v in group]
    pages = {int(key,16): value for key, value in json.loads((b.SRC/"pages.json").read_bytes()).items()}
    for extra in (b.LAYOUT_PAGES, b.LEVEL_PAGES, b.SINGLE35_PAGES, b.HEADER8_PAGES,
                  {b.PLAY35_PAGE:b.PLAY35_PAGE_SHA256}):
        pages.update(extra)
    b.require(len(checks) == 206 and len(pages) == 66, "Unexpected fingerprint inventory")
    checks.extend([va-b.rom.BASE,4096,digest] for va,digest in sorted(pages.items()))
    checks.append([original,4096,b.sha(startup)])
    # No startup bytes and no finished checksum in the distributable segments.
    parts = (image[:page], image[page+4096:-4])
    b.require(all(startup not in part and proof not in part for part in parts), "Embedded private page")
    spec = dict(version="1.0.0", target=fw["target"], inputBytes=fw["dump_bytes"],
                versionOffset=0x1008e8, pageSource=original, pageStart=page, pageBytes=4096,
                wordCount=fw["signature_words"], wordSum=fw["signature"],
                imageBytes=len(image), sha256=b.IMAGE_SHA256, edits=patches,
                upstreamRegions=206, runtimePages=66, checks=checks,
                segmentHashes=list(map(b.sha, parts)))
    return spec, [base64.b64encode(x).decode("ascii") for x in parts]


def render(spec, parts):
    source = (ROOT/"ui/engine.js").read_text(encoding="utf-8")
    template = (ROOT/"ui/patcher.template.html").read_text(encoding="utf-8")
    b.require(template.count("/*__EOS_ENGINE__*/") == 1 and source.count("/*__RECIPE__*/") == 1
              and template.count("__GPL_TEXT__") == 1,
              "Unexpected template")
    license_text = (ROOT/"LICENSE").read_text(encoding="utf-8")
    template = template.replace("__GPL_TEXT__", html.escape(license_text, quote=False))
    packed = json.dumps(dict(spec=spec,segments=parts),separators=(",",":"))
    code = source.replace("/*__RECIPE__*/",packed)
    return template.replace("/*__EOS_ENGINE__*/",code).encode("utf-8")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("build",type=Path)
    p.add_argument("--rom",type=Path,required=True)
    p.add_argument("--check",action="store_true")
    args = p.parse_args()
    b.pinned()
    recipe, segments = describe(args.build,b.rom.read_dump(args.rom))
    outputs = {ROOT/"patches/v1.json": (json.dumps(recipe,indent=2) + "\n").encode(),
               ROOT/NAME: render(recipe,segments)}
    for path, payload in outputs.items():
        if args.check:
            b.require(path.read_bytes() == payload, str(path.name)+" is stale")
        else:
            path.write_bytes(payload)
        print(b.sha(payload),path.name)
