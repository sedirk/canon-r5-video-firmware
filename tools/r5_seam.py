"""Compare two R5 MP4s in capture order. Read sample tables and tmcd only.

Rec Run can connect separate recordings. This cannot prove a seamless take.
The timecode differences are raw counter differences, not elapsed wall time.
"""
from __future__ import annotations

import argparse
from itertools import pairwise
import json
from pathlib import Path
import stat
from struct import iter_unpack, unpack

from r5_mp4 import Box, MAX_TABLE_ENTRIES, check_chunks, count, inspect, one


def timecode(stream, boxes, mdhd, media_data, frames, av_ranges):
    desc = one(boxes, b"stsd")
    if (desc.u32(stream, 4) != 1 or desc.u32(stream, 8) != 34 or
            desc.read(stream, 12, 4) != b"tmcd"):
        raise ValueError("unsupported timecode sample description")
    flags, scale, step, nominal = unpack(">IIIB", desc.read(stream, 28, 13))
    version = mdhd.read(stream, 0, 1)[0]
    if version > 1 or not nominal or not step or not scale or mdhd.u32(stream, 20 if version else 12) != scale:
        raise ValueError("invalid timecode rate")
    sizes, timeline = one(boxes, b"stsz"), one(boxes, b"stts")
    if (not 0 < frames <= MAX_TABLE_ENTRIES or sizes.u32(stream, 4) != 4 or
            count(stream, sizes, 0, 8) != frames or count(stream, timeline, 8) != 1 or
            unpack(">II", timeline.read(stream, 8, 8)) != (frames, step)):
        raise ValueError("expected one four-byte timecode sample per video frame")
    ranges = []
    check_chunks(stream, boxes, sizes, frames, 4, media_data, ranges=ranges)
    ordered = sorted(av_ranges + ranges)
    if any(start+length > following for (start,length),(following,_) in pairwise(ordered)):
        raise ValueError("overlapping timecode or media chunks")
    values = []
    for offset, length in ranges:
        stream.seek(offset)
        chunk = stream.read(length)
        if len(chunk) != length:
            raise ValueError("short timecode chunk")
        values.extend(n for n, in iter_unpack(">I", chunk))
    return dict(first=values[0], last=values[-1], nonunit_steps=sum(y-x != 1 for x,y in pairwise(values)),
                flags=flags, timescale=scale, frame_ticks=step, nominal_fps=nominal)


def segment(stream, size):
    av_ranges = []
    result = inspect(stream, size, ranges=av_ranges)
    top = Box(b"root", 0, 0, size).children(stream)
    tables = {}
    for track in one(top, b"moov").children(stream).get(b"trak", []):
        media = one(track.children(stream), b"mdia").children(stream)
        handler = one(media, b"hdlr").read(stream, 8, 4)
        if handler in (b"vide", b"soun", b"tmcd"):
            if handler in tables:
                raise ValueError("duplicate track")
            stbl = one(one(media, b"minf").children(stream), b"stbl")
            tables[handler] = stbl.children(stream), one(media, b"mdhd")
    if set(tables) != {b"vide", b"soun", b"tmcd"}:
        raise ValueError("expected video, audio and per-frame timecode")
    video = next(t for t in result["tracks"] if t["handler"] == "vide")
    frames = video["stsz_samples"]
    tc = timecode(stream, *tables[b"tmcd"], top[b"mdat"], frames, av_ranges)
    boxes, _ = tables[b"vide"]
    timeline = one(boxes, b"stts")
    if (video["stts_rows"] != 1 or
            timeline.u32(stream, 12)*tc["timescale"] != tc["frame_ticks"]*video["timescale"]):
        raise ValueError("video and timecode rates differ")
    first_sync = None
    if b"stss" in boxes:
        sync = one(boxes, b"stss")
        n = count(stream, sync, 4)
        entries = [v for v, in iter_unpack(">I", sync.read(stream, 8, 4*n))]
        if not entries or not 1 <= entries[0] <= entries[-1] <= frames or any(
                y <= x for x,y in pairwise(entries)):
            raise ValueError("invalid sync sample table")
        first_sync = entries[0]
    return dict(**result, timecode=tc, first_sync_sample=first_sync)


def compare(first, second):
    def formats(item):
        return {t["handler"]: tuple(t.get(k) for k in ("sample_entry", "timescale", "width",
                "height", "samples_per_second", "fixed_sample_bytes")) for t in item["tracks"]}
    a, b = first["timecode"], second["timecode"]
    if formats(first) != formats(second) or any(a[k] != b[k] for k in (
            "flags", "timescale", "frame_ticks", "nominal_fps")):
        raise ValueError("incompatible segment formats")
    return dict(segments=[first, second], raw_counter_delta=b["first"]-a["last"],
                next_counter_is_adjacent=b["first"]==a["last"]+1,
                second_starts_with_declared_sync=second["first_sync_sample"]==1,
                wall_time_continuity="unverified", audio_continuity="unverified")


def read_segment(path):
    meta = path.stat()
    if not stat.S_ISREG(meta.st_mode):
        raise ValueError("expected a regular file")
    with path.open("rb") as stream:
        return segment(stream, meta.st_size)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    args = parser.parse_args()
    try:
        if args.first.samefile(args.second):
            raise ValueError("expected two different files")
        print(json.dumps(compare(read_segment(args.first), read_segment(args.second)), indent=2))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
