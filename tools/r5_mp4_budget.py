"""Measure a finalized Canon MP4 and project its sample tables at the same settings.

The target is in decode seconds. Constant-rate sample counts use exact rational
arithmetic and round up. Chunking, frame reordering, sync samples, variable-rate
timelines and the unpadded moov size are projections, not capacity guarantees.
The parser reads sample tables only and never writes to the input.
"""
import argparse
from fractions import Fraction
import json
from math import ceil
from pathlib import Path
import stat
from struct import iter_unpack

from r5_mp4 import Box, count, one, track_info


ROW_BYTES = {b"stsz": 4, b"stts": 8, b"stsc": 12, b"ctts": 8,
             b"stss": 4, b"stco": 4, b"co64": 8, b"sdtp": 1}


def observed_table_rows(stream, stbl, info, *, allow_padding=False):
    unsupported = stbl.keys() - ROW_BYTES.keys() - {b"stsd"}
    if allow_padding:
        unsupported.discard(b"free")
    if unsupported:
        raise ValueError(f"unmodeled sample tables: {sorted(unsupported)}")

    observed = {b"stsz": info["stsz_size_entries"], b"stts": info["stts_rows"],
                b"stsc": info["stsc_rows"]}
    offset_kind = b"co64" if b"co64" in stbl else b"stco"
    observed[offset_kind] = info["chunks"]
    samples = info["stsz_samples"]
    if b"ctts" in stbl:
        box = one(stbl, b"ctts")
        if box.read(stream, 0, 4) not in (bytes(4), b"\x01\x00\x00\x00"):
            raise ValueError("unsupported ctts version or flags")
        rows = count(stream, box, 8)
        run_samples = 0
        for run, _ in iter_unpack(">II", box.read(stream, 8, rows * 8)):
            if not run:
                raise ValueError("empty ctts run")
            run_samples += run
        if run_samples != samples:
            raise ValueError("ctts and stsz sample counts differ")
        observed[b"ctts"] = rows
    if b"stss" in stbl:
        observed[b"stss"] = count(stream, one(stbl, b"stss"), 4)
    if b"sdtp" in stbl:
        box = one(stbl, b"sdtp")
        if box.end - box.payload - 4 != samples:
            raise ValueError("sdtp and stsz sample counts differ")
        observed[b"sdtp"] = samples
    return observed


def track_budget(stream, track, media, seconds):
    info = track_info(stream, track, media, include_auxiliary=True)
    mdia = one(track.children(stream), b"mdia").children(stream)
    stbl = one(one(mdia, b"minf").children(stream), b"stbl").children(stream)
    observed = observed_table_rows(stream, stbl, info)
    offset_kind = b"co64" if b"co64" in stbl else b"stco"
    samples = info["stsz_samples"]
    factor = Fraction(seconds * info["timescale"], info["decode_ticks"])
    target_samples = ceil(samples * factor)
    projected = {kind: ceil(rows * factor) for kind, rows in observed.items()}
    if observed[b"stts"] == 1:
        projected[b"stts"] = 1
    # Keep the mandatory initial mapping and one partial final chunk (if seen)
    # once per file. Extrapolate the rate of changes within the source clip.
    mapping = one(stbl, b"stsc")
    last_row = mapping.u32(stream, 8 + (observed[b"stsc"] - 1) * 12)
    ends = 1 + int(observed[b"stsc"] > 1 and last_row == info["chunks"])
    projected[b"stsc"] = min(projected[offset_kind], ends + ceil((observed[b"stsc"] - ends) * factor))
    return {
        "handler": info["handler"], "sample_entry": info["sample_entry"],
        "decode_seconds": info["decode_seconds"],
        "observed_samples": samples, "target_samples_ceil": target_samples,
        "sample_count_basis": "constant decode interval" if observed[b"stts"] == 1 else "mean decode interval",
        "tables": {kind.decode(): {"observed_rows": rows, "projected_rows": projected[kind]}
                   for kind, rows in observed.items()},
    }


def budget(stream, size, seconds):
    if seconds <= 0:
        raise ValueError("target seconds must be positive")
    root = Box(b"root", 0, 0, size).children(stream)
    movie = one(root, b"moov")
    inside = movie.children(stream)
    if b"moof" in root or b"mvex" in inside or b"mdat" not in root:
        raise ValueError("expected a finalized, non-fragmented MP4")
    tracks = [track_budget(stream, track, root[b"mdat"], seconds) for track in inside.get(b"trak", [])]
    if not any(track["handler"] == "vide" for track in tracks):
        raise ValueError("no video track")
    moov_bytes = movie.end - movie.start
    direct_padding = sum(box.end - box.start for box in inside.get(b"free", []))
    row_growth = sum((rows["projected_rows"] - rows["observed_rows"]) * ROW_BYTES[kind.encode()]
                     for track in tracks for kind, rows in track["tables"].items())
    return {
        "target_decode_seconds": seconds, "tracks": tracks,
        "observed_moov_bytes": moov_bytes, "observed_direct_moov_free_bytes": direct_padding,
        "estimated_moov_bytes_before_direct_padding": moov_bytes - direct_padding + row_growth,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=3599, help="target decode seconds (default 3599)")
    parser.add_argument("clips", nargs="+", type=Path)
    args = parser.parse_args()
    reports = []
    try:
        for path in args.clips:
            meta = path.stat()
            if not stat.S_ISREG(meta.st_mode):
                raise ValueError("only regular files are accepted")
            with path.open("rb") as stream:
                reports.append(budget(stream, meta.st_size, args.seconds))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(reports, indent=2))


if __name__ == "__main__":
    main()
