"""Check non-fragmented MP4 sample tables and chunk ranges without reading media data.

No file names, creation times, equipment identifiers or private metadata in JSON.
The counts describe finalized files, not in-memory allocations or seam continuity.
"""
from __future__ import annotations

import argparse
from bisect import bisect_right
from dataclasses import dataclass
from itertools import chain, islice, pairwise
import json
from pathlib import Path
from struct import iter_unpack, unpack
import stat

MAX_TABLE_ENTRIES = 1_000_000


@dataclass(frozen=True)
class Box:
    kind: bytes
    start: int
    payload: int
    end: int

    def read(self, stream, offset, length):
        if offset < 0 or length < 0 or self.payload + offset + length > self.end:
            raise ValueError("box data out of bounds")
        stream.seek(self.payload + offset)
        data = stream.read(length)
        if len(data) != length:
            raise ValueError("truncated box")
        return data

    def u32(self, stream, offset):
        return int.from_bytes(self.read(stream, offset, 4), "big")

    def children(self, stream):
        pos = self.payload
        result = {}
        for _ in range(4096):
            if pos == self.end:
                return result
            size, kind = unpack(">I4s", self.read(stream, pos - self.payload, 8))
            header = 8
            if size == 1:
                size = int.from_bytes(self.read(stream, pos - self.payload + 8, 8), "big")
                header = 16
            elif size == 0:
                size = self.end - pos
            if not header <= size <= self.end - pos:
                raise ValueError("invalid box size")
            result.setdefault(kind, []).append(Box(kind, pos, pos + header, pos + size))
            pos += size
        raise ValueError("box count out of range")


def one(boxes, key):
    matches = boxes.get(key, [])
    if len(matches) != 1:
        raise ValueError(f"expected one {key.decode()} box")
    return matches[0]


def count(stream, box, width, offset=4):
    n = box.u32(stream, offset)
    if width and n > MAX_TABLE_ENTRIES:
        raise ValueError(f"excessive {box.kind.decode()} table")
    if box.end - box.payload != offset + 4 + width * n:
        raise ValueError(f"invalid {box.kind.decode()} table length")
    return n


def check_chunks(stream, boxes, sizes, sample_count, fixed_sample_bytes, media_data, *, ranges=None):
    if (b"co64" in boxes) == (b"stco" in boxes):
        raise ValueError("expected one chunk offset format")
    chunk_type = b"co64" if b"co64" in boxes else b"stco"
    offset_box = one(boxes, chunk_type)
    wide = chunk_type == b"co64"
    width = 8 if wide else 4
    chunks = count(stream, offset_box, width)
    mapping_box = one(boxes, b"stsc")
    mapping_rows = count(stream, mapping_box, 12)
    if not 0 < mapping_rows <= chunks <= sample_count:
        raise ValueError("invalid chunk counts")

    offsets = iter_unpack(">Q" if wide else ">I", offset_box.read(stream, 8, width * chunks))
    mapping = iter_unpack(">III", mapping_box.read(stream, 8, 12 * mapping_rows))
    sample_sizes = None if fixed_sample_bytes else (
        value for (value,) in iter_unpack(">I", sizes.read(stream, 12, 4 * sample_count)))
    starts = [box.payload for box in media_data]
    expected_first_chunk = 1
    mapped_samples = 0
    for (first_chunk, samples_per_chunk, description), (next_first_chunk, _, _) in pairwise(
            chain(mapping, [(chunks + 1, 0, 0)])):
        if (first_chunk != expected_first_chunk or not first_chunk < next_first_chunk <= chunks + 1
                or not samples_per_chunk or description != 1):
            raise ValueError("invalid stsc chunk mapping")
        run_chunks = next_first_chunk - first_chunk
        expected_first_chunk = next_first_chunk
        mapped_samples += run_chunks * samples_per_chunk
        if mapped_samples > sample_count:
            raise ValueError("stsc and stsz sample counts differ")
        for (offset,) in islice(offsets, run_chunks):
            length = (samples_per_chunk * fixed_sample_bytes if sample_sizes is None
                      else sum(islice(sample_sizes, samples_per_chunk)))
            index = bisect_right(starts, offset) - 1
            if length <= 0 or index < 0 or length > media_data[index].end - offset:
                raise ValueError("chunk extends outside an mdat payload")
            if ranges is not None:
                ranges.append((offset, length))
    if mapped_samples != sample_count:
        raise ValueError("stsc and stsz sample counts differ")
    return chunks, mapping_rows


def track_info(stream, track, media_data, *, ranges=None, include_auxiliary=False):
    trak = track.children(stream)
    media = one(trak, b"mdia").children(stream)
    handler = one(media, b"hdlr").read(stream, 8, 4)
    if handler not in (b"vide", b"soun") and not include_auxiliary:
        return None
    mdhd = one(media, b"mdhd")
    version = mdhd.read(stream, 0, 1)[0]
    if version > 1:
        raise ValueError("unsupported mdhd")
    scale = mdhd.u32(stream, 20 if version else 12)
    if not scale:
        raise ValueError("invalid time scale")
    boxes = one(one(media, b"minf").children(stream), b"stbl").children(stream)
    stsd = one(boxes, b"stsd")
    if stsd.u32(stream, 4) != 1 or not 8 <= stsd.u32(stream, 8) <= stsd.end - stsd.payload - 8:
        raise ValueError("expected a single sample description")
    entry = stsd.read(stream, 12, 4).decode("ascii", "replace")
    dimensions = {}
    # VisualSampleEntry stores width/height 32 bytes from the entry start.
    # Never read beyond the declared entry, even if trailing bytes exist.
    if handler == b"vide" and entry in ("avc1", "avc3", "hvc1", "hev1") and stsd.u32(stream, 8) >= 36:
        width, height = unpack(">HH", stsd.read(stream, 8 + 32, 4))
        if width and height:
            dimensions = {"width": width, "height": height}
    sizes = one(boxes, b"stsz")
    fixed_sample_bytes = sizes.u32(stream, 4)
    sample_count = count(stream, sizes, 0 if fixed_sample_bytes else 4, 8)
    time_table = one(boxes, b"stts")
    rows = count(stream, time_table, 8)
    if not rows:
        raise ValueError("empty stts table")
    samples = ticks = 0
    for run, delta in iter_unpack(">II", time_table.read(stream, 8, rows * 8)):
        samples += run
        ticks += run * delta
    if not ticks or samples != sample_count:
        raise ValueError("sample count mismatch or empty timeline")
    chunks, stsc = check_chunks(stream, boxes, sizes, sample_count, fixed_sample_bytes, media_data,
                                ranges=ranges)
    return {"handler": handler.decode(), "sample_entry": entry, **dimensions, "stsz_samples": samples,
            "fixed_sample_bytes": fixed_sample_bytes, "stsz_size_entries": 0 if fixed_sample_bytes else samples,
            "timescale": scale, "stts_rows": rows, "stsc_rows": stsc, "chunks": chunks,
            **({"decode_ticks": ticks} if include_auxiliary else {}),
            "decode_seconds": round(ticks / scale, 6),
            "samples_per_second": round(samples * scale / ticks, 6),
            "has_edit_list_container": b"edts" in trak}


def inspect(stream, size, *, ranges=None):
    boxes = Box(b"root", 0, 0, size).children(stream)
    if b"moof" in boxes or b"mdat" not in boxes:
        raise ValueError("expected a finalized, non-fragmented MP4")
    movie = one(boxes, b"moov")
    inside = movie.children(stream)
    if b"mvex" in inside:
        raise ValueError("fragmented movie not supported")
    tracks = [info for track in inside.get(b"trak", [])
              if (info := track_info(stream, track, boxes[b"mdat"], ranges=ranges))]
    if not any(t["handler"] == "vide" for t in tracks):
        raise ValueError("no video track")
    return {"file_bytes": size, "moov_bytes": movie.end - movie.start, "tracks": tracks}


def inspect_file(path):
    meta = path.stat()
    if not stat.S_ISREG(meta.st_mode):
        raise ValueError("only regular files are accepted")
    with path.open("rb") as stream:
        return inspect(stream, meta.st_size)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clips", nargs="+", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps([inspect_file(path) for path in args.clips], indent=2))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
