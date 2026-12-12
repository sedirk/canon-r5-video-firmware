"""Offline EOS R5 research. Read one regular ROM file, print only metadata as JSON.

No file writes, device I/O, executable generation or firmware compatibility decision.
Without a dump, audit what the pinned public fingerprints actually cover.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import stat
import struct

UPSTREAM = Path(__file__).resolve().parents[1] / "references/upstream/canon-r5-mod"
BASE = 0xE0000000
SIZE = 64 * 1024 * 1024
# VA + provenance, applicable to the 2.2.1 reference only.
SITES = {
    "gui_get_recording_state": (0xE07C6FB8, "rec_state.h"),
    "rec_state_accessor": (0xE0A98D0E, "rec_state.h"),
    "gui_dispatch": (0xE04A8028, "screenshot-hooks.json"),
    "review_background_draw_bl": (0xE05FDF68, "xpan_review_gate.h"),
    "aspect_set_visible_bl": (0xE0A95708, "xpan_review_gate.h"),
    "gui_set_recording_state": (0xE07C6FBC, "rec_state.h"),
    "rec_button_bl": (0xE0B0B87E, "rec_state.h"),
    "normal_movie_confirm_bl": (0xE0B0BD28, "rec_state.h"),
    "rec_state_store": (0xE0A98D2C, "rec_state.h"),
    "duration_getter_candidate": (0xE07700C6, "issue-12-6895309019"),
    "append_check_not_proven_stop": (0xE0787DA8, "issue-12-6895309019"),
}
TERMS = (b"MVR_APPENDCHECK_30MINOVER", b"FileBreak", b"ClipBreak", b"MmLibCompose",
         b"mp4wInitializeMmlibParam", b"Histogram", b"FaceYuv", b"LvFaceYuvController",
         b"OrcaSubWfm", b"GUI_SetRecordingState", b"LOCAL_MOVIE_RECORD_STOP")
LITERALS = (1799000, 449000, 108000, 86400)
LIMIT = 32


def address(number):
    return f"0x{number:08X}"


def load_reference():
    def read(name):
        return json.loads((UPSTREAM / name).read_text(encoding="utf-8"))

    fw = read("config/firmware.json")
    target = read("config/target_contract.json")
    xp = read("config/xpan_target_contract.json")
    if (fw["target"], fw["rom_base"], fw["dump_bytes"]) != (
            "Canon EOS R5 firmware 2.2.1", BASE, SIZE):
        raise ValueError("Unexpected reference target")
    for contract in (target, xp):
        if contract["target"] != fw["target"] or any(
                fw[k] != v for k, v in contract["rom_layout"].items()):
            raise ValueError("Inconsistent upstream references")
    groups = {"base": target["code_fingerprints"],
              "xpan": xp["extra_code_fingerprints"],
              "record": xp["record_indicator_code_fingerprints"],
              "screenshot": xp["screenshot_code_fingerprints"],
              "tables": [*xp["boot_tables"], xp["framing_table"], xp["menu_vector_resource"]]}
    for entries in groups.values():
        if not entries:
            raise ValueError("Missing fingerprint entries")
        for e in entries:
            if not (BASE <= e["address"] < e["address"] + e["bytes"] <= BASE + SIZE
                    and re.fullmatch("[0-9a-f]{64}", e["sha256"])):
                raise ValueError("Invalid fingerprint")
    return fw, groups


def coverage(groups):
    return {
        key: {"va_221": address(va), "source": source,
              "covering_regions": [e["name"] for entries in groups.values() for e in entries
                                   if e["address"] <= va and va + 4 <= e["address"] + e["bytes"]]}
        for key, (va, source) in SITES.items()
    }


def check_fingerprints(data, fw, groups):
    offset = fw["main_start"] - BASE
    window = data[offset:offset + fw["signature_words"] * 4]
    checksum = sum(n for n, in struct.iter_unpack("<I", window)) & 0xffffffff
    startup = [p["offset"] for p in fw["patches"]
               if data[offset+p["offset"]:offset+p["offset"]+4].hex() != p["expected"]]
    mismatched = {}
    for group, entries in groups.items():
        failed = []
        for e in entries:
            start = e["address"] - BASE
            if sha256(data[start:start+e["bytes"]]).hexdigest() != e["sha256"]:
                failed.append(e["name"])
        mismatched[group] = failed
    return {"word_sum_matches": checksum == fw["signature"],
            "startup_mismatch_offsets": startup, "mismatch_names": mismatched,
            "all_listed_checks_match": not any(mismatched.values()) and not startup
            and checksum == fw["signature"]}


def thumb_branch_target(data, offset, *, link, base=BASE):
    """Decode Thumb-2 BL T1 or unconditional B.W T4. Data may mimic code."""
    a, b = struct.unpack_from("<HH", data, offset)
    if a & 0xf800 != 0xf000 or b & 0xd000 != (0xd000 if link else 0x9000):
        return None
    s = (a >> 10) & 1
    i1 = 1 ^ s ^ ((b >> 13) & 1)
    i2 = 1 ^ s ^ ((b >> 11) & 1)
    displacement = ((i1 << 23) | (i2 << 22) | ((a & 1023) << 12) | ((b & 2047) << 1))
    return base + offset + 4 + displacement - (s << 24)


def thumb_bl_target(data, offset, base=BASE):
    return thumb_branch_target(data, offset, link=True, base=base)


def iter_bl_calls(data, targets):
    """Yield (site VA, target VA) pairs. Callers choose their own reporting limits."""
    targets = set(targets)
    # Byte 1 and 3 restrict the set. A lookahead also finds adjacent candidates.
    for m in re.finditer(rb"(?=.[\xf0-\xf7].[\xd0-\xdf\xf0-\xff])", data, flags=re.DOTALL):
        if m.start() % 2 == 0:
            target = thumb_bl_target(data, m.start())
            if target in targets:
                yield BASE + m.start(), target


def bl_candidates(data, targets):
    hits = {va: [] for va in targets}
    for site, target in iter_bl_calls(data, hits):
        if len(hits[target]) < LIMIT:
            hits[target].append(address(site))
    return {address(k): v for k, v in hits.items()}


def offsets(data, pattern, alignment=1):
    found = []
    pos = 0
    while len(found) < LIMIT:
        pos = data.find(pattern, pos)
        if pos < 0:
            break
        if pos % alignment == 0:
            found.append(pos)
        pos += 1
    return found


def scan(data):
    """No fixed firmware offsets here. Hits are leads, not identified functions."""
    lowered = data.lower()
    strings = {}
    for term in TERMS:
        hits = offsets(lowered, term.lower())
        if hits:
            strings[term.decode()] = [address(BASE + pos) for pos in hits]
    literals = {n: offsets(data, struct.pack("<I", n), 4) for n in LITERALS}
    pairs = [[address(BASE + a), address(BASE + b)] for a in literals[1799000]
             for b in literals[449000] if abs(a - b) <= 256][:LIMIT]
    return {"ascii_case_insensitive": strings, "aligned_u32_le": {
        str(n): [address(BASE + p) for p in hits] for n, hits in literals.items()},
        "duration_pairs_within_256_bytes": pairs, "hit_limit_per_key": LIMIT}


def read_dump(path):
    if path.suffix.lower() in (".fir", ".zip"):
        raise ValueError("Canon update package is not a main ROM dump")
    if not stat.S_ISREG(path.stat().st_mode) or path.stat().st_size != SIZE:
        raise ValueError("Expected a regular 67,108,864-byte main ROM file")
    with path.open("rb") as handle:
        data = handle.read(SIZE + 1)
    if len(data) != SIZE:
        raise ValueError("File changed while reading")
    return data


def analyze(path=None, version=None):
    fw, groups = load_reference()
    report = {"reference": fw["target"], "site_coverage": coverage(groups),
              "fingerprint_counts": {k: len(v) for k, v in groups.items()},
              "mode": "reference_only", "device_compatibility": "not_established"}
    if path is None:
        return report
    data = read_dump(path)
    checks = check_fingerprints(data, fw, groups)
    report.update(mode="offline_dump", declared_version=version, sha256=sha256(data).hexdigest(),
                  comparison_to_221=checks, search_leads=scan(data))
    # Suppress fixed-address interpretations on arbitrary or conflicting input.
    if version == "2.2.1" and checks["all_listed_checks_match"]:
        report["candidate_thumb_bl_to_221_sites"] = bl_candidates(
            data, [SITES[k][0] for k in ("gui_set_recording_state", "duration_getter_candidate")])
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom", type=Path, help="Local 64 MiB main ROM, not the update package")
    parser.add_argument("--version", choices=["2.2.0", "2.2.1"], help="Version observed in menu")
    args = parser.parse_args()
    if bool(args.rom) != bool(args.version):
        parser.error("Give both --rom and --version, or neither for a reference-only audit")
    try:
        print(json.dumps(analyze(args.rom, args.version), indent=2))
    except (ValueError, OSError, KeyError) as exc:
        parser.error(str(exc))
