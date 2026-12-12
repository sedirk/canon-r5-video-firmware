from io import BytesIO
from pathlib import Path
from struct import pack
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from r5_mp4 import MAX_TABLE_ENTRIES, inspect
from r5_mp4_budget import budget
from r5_seam import compare, segment


def box(kind, payload):
    return pack(">I4s", 8 + len(payload), kind) + payload


def table(kind, *words):
    return box(kind, bytes(4) + pack(">" + "I"*len(words), *words))


def track(n=60, description=None, *, fixed=2, sizes=(), timeline=(1, 60, 1001),
          mapping=(1, 1, 60, 1), offsets=(16,), offset_type=b"co64", handler=b"vide", timescale=60000,
          extra_boxes=b""):
    description = description or box(b"avc1", b"")
    offset_format = "Q" if offset_type == b"co64" else "I"
    offset_box = box(offset_type, pack(">II" + offset_format*len(offsets), 0, len(offsets), *offsets))
    stbl = (box(b"stsd", pack(">II", 0, 1) + description) + table(b"stts", *timeline)
            + table(b"stsz", fixed, n, *sizes) + table(b"stsc", *mapping) + offset_box + extra_boxes)
    mdia = (box(b"hdlr", bytes(8) + handler) +
            box(b"mdhd", b"\x01" + bytes(19) + pack(">I", timescale)) +
            box(b"minf", box(b"stbl", stbl)))
    return box(b"trak", box(b"mdia", mdia))


def sample(n=60, description=None, **options):
    # Tiny synthetic boxes exercise metadata parsing only.
    return pack(">I4sQ", 1, b"mdat", 136) + bytes(120) + box(b"moov", track(n, description, **options))


class MovieBudgetTests(unittest.TestCase):
    def test_target_counts_padding_and_fixed_timecode(self):
        media = box(b"mdat", bytes(100))
        video = track(3, fixed=0, sizes=(4, 5, 3), offsets=(8,), timeline=(1, 3, 1001),
                      mapping=(1, 1, 3, 1), timescale=30000,
                      extra_boxes=table(b"ctts", 2, 2, 5, 1, 0) + table(b"stss", 1, 1)
                      + box(b"sdtp", bytes(4 + 3)))
        tc = track(3, box(b"tmcd", b""), fixed=4, offsets=(20, 28), timeline=(1, 3, 1001),
                   mapping=(2, 1, 2, 1, 2, 1, 1), handler=b"tmcd", timescale=30000)
        padding = box(b"free", bytes(20))
        moov = box(b"moov", video + tc + padding)
        clip = media + moov
        report = budget(BytesIO(clip), len(clip), 3599)
        vid, tc = report["tracks"]
        self.assertEqual(vid["target_samples_ceil"], 107863)
        self.assertEqual(vid["tables"]["ctts"], {"observed_rows": 2, "projected_rows": 71909})
        self.assertEqual(tc["tables"]["stsc"]["projected_rows"], 2)
        self.assertEqual(tc["tables"]["stsz"]["projected_rows"], 0)
        # New serialized rows: video size + dependency, video chunks + sync
        # samples, video ctts and timecode chunks. Retain all other structure.
        row_growth = (107863 - 3) * 5 + (35955 - 1) * 12 + (71909 - 2) * 16
        self.assertEqual(report["estimated_moov_bytes_before_direct_padding"],
                         len(moov) - len(padding) + row_growth)

    def test_target_rejects_inconsistent_or_unmodeled_rows(self):
        for extra in (table(b"ctts", 1, 59, 0), table(b"ctts", 2, 0, 0, 60, 1),
                      box(b"sdtp", bytes(4 + 59)), table(b"sbgp", 0)):
            clip = sample(extra_boxes=extra)
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                budget(BytesIO(clip), len(clip), 3599)


class SeamTests(unittest.TestCase):
    def clip(self, codes=(40, 41, 42), sync=(1,), offsets=(32, 40), step=1001, with_tc=True):
        # Two media tracks occupy [8,32). Two tmcd chunks occupy [32,44).
        class Guard(BytesIO):
            def read(self, n=-1):
                if self.tell() < 32 and (n < 0 or self.tell()+n > 8):
                    raise AssertionError("read audio or video payload")
                return super().read(n)
        media = box(b"mdat", bytes(24)+pack(">III", *codes))
        video = track(3, fixed=4, timeline=(1,3,1001), mapping=(1,1,3,1), offsets=(8,),
                      extra_boxes=table(b"stss",len(sync),*sync))
        audio = track(3, box(b"twos",b""), fixed=4, timeline=(1,3,1), mapping=(1,1,3,1),
                      offsets=(20,), handler=b"soun", timescale=48000)
        desc = box(b"tmcd",bytes(12)+pack(">IIIBB",3,60000,step,60,0))
        tc = track(3,desc,fixed=4,timeline=(1,3,step),mapping=(2,1,2,1,2,1,1),
                   offsets=offsets,handler=b"tmcd",offset_type=b"stco")
        clip = media+box(b"moov",video+audio+(tc if with_tc else b""))
        return segment(Guard(clip),len(clip))

    def test_adjacent_counters_never_prove_a_continuous_take(self):
        result = compare(self.clip(),self.clip((43,44,45)))
        self.assertEqual(result["raw_counter_delta"],1)
        self.assertTrue(result["next_counter_is_adjacent"])
        self.assertTrue(result["second_starts_with_declared_sync"])
        self.assertEqual(result["audio_continuity"],"unverified")
        self.assertEqual(result["wall_time_continuity"],"unverified")

    def test_missing_repeated_counter_and_non_sync_start(self):
        result = compare(self.clip(),self.clip((45,45,47),sync=(2,)))
        self.assertEqual(result["raw_counter_delta"],3)
        self.assertFalse(result["next_counter_is_adjacent"])
        self.assertFalse(result["second_starts_with_declared_sync"])
        self.assertEqual(result["segments"][1]["timecode"]["nonunit_steps"],2)

    def test_invalid_or_unavailable_tables(self):
        for args in (dict(offsets=(32,41)),dict(offsets=(8,40)),dict(offsets=(32,36)),
                     dict(sync=(2,1)),dict(sync=(4,)),
                     dict(step=1000),dict(with_tc=False)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.clip(**args)


class SampleTableTests(unittest.TestCase):
    def test_skip_media_and_read_timing(self):
        class Guard(BytesIO):
            def read(self, n=-1):
                if self.tell() < 136 and (n < 0 or self.tell() + n > 16):
                    raise AssertionError("read mdat payload")
                return super().read(n)
        clip = sample()
        video = inspect(Guard(clip), len(clip))["tracks"][0]
        self.assertEqual(video["stsz_samples"], 60)
        self.assertEqual(video["fixed_sample_bytes"], 2)
        self.assertEqual(video["stsz_size_entries"], 0)
        self.assertEqual(video["decode_seconds"], 1.001)
        self.assertEqual(video["sample_entry"], "avc1")
        self.assertNotIn("width", video)

    def test_read_visual_sample_dimensions_within_entry(self):
        for codec, width, height in ((b"avc1", 1920, 1080), (b"hvc1", 3840, 2160)):
            extra = bytes(24) + pack(">HH", width, height) + bytes(50)
            clip = sample(description=box(codec, extra))
            video = inspect(BytesIO(clip), len(clip))["tracks"][0]
            self.assertEqual((video["width"], video["height"]), (width, height))
            truncated = sample(description=box(codec, b"") + extra)
            self.assertNotIn("width", inspect(BytesIO(truncated), len(truncated))["tracks"][0])

    def test_variable_sizes_across_multiple_mdats(self):
        # Chunks cover a run of two chunks of two samples, then one single sample.
        first = box(b"mdat", bytes(17))
        second = box(b"mdat", bytes(12))
        second_start = len(first) + 8
        video = track(5, fixed=0, sizes=(3, 5, 4, 7, 8), timeline=(1, 5, 1001),
                      mapping=(2, 1, 2, 1, 3, 1, 1), offsets=(8, second_start, 16), offset_type=b"stco")
        clip = first + second + box(b"moov", video)
        entry = inspect(BytesIO(clip), len(clip))["tracks"][0]
        self.assertEqual(entry["fixed_sample_bytes"], 0)
        self.assertEqual(entry["stsz_size_entries"], 5)
        self.assertEqual((entry["stsc_rows"], entry["chunks"]), (2, 3))

    def test_large_fixed_pcm_table_uses_sample_count_without_sizes(self):
        pcm_samples = 1_446_244
        mdat_size = 8 + 120 + 4 * pcm_samples
        video = track(offsets=(8,))
        audio = track(pcm_samples, box(b"twos", b""), fixed=4,
                      timeline=(1, pcm_samples, 1), mapping=(2, 1, 24024, 1, 61, 4804, 1),
                      offsets=tuple(128 + 4 * 24024 * i for i in range(61)),
                      handler=b"soun", timescale=48000)
        clip = pack(">I4s", mdat_size, b"mdat") + bytes(mdat_size-8) + box(b"moov", video + audio)
        entry = inspect(BytesIO(clip), len(clip))["tracks"][1]
        self.assertEqual(entry["stsz_samples"], pcm_samples)
        self.assertEqual(entry["fixed_sample_bytes"], 4)
        self.assertEqual(entry["stsz_size_entries"], 0)
        self.assertEqual((entry["stsc_rows"], entry["chunks"]), (2, 61))

    def test_reject_invalid_mapping_entries(self):
        for mapping in ((1, 2, 60, 1), (1, 1, 0, 1), (1, 1, 60, 2),
                        (2, 1, 30, 1, 1, 30, 1), (2, 1, 30, 1, 3, 30, 1)):
            clip = sample(mapping=mapping, offsets=(16, 76))
            with self.subTest(mapping=mapping), self.assertRaisesRegex(ValueError, "invalid stsc"):
                inspect(BytesIO(clip), len(clip))

    def test_reject_mismatched_mapping_sample_counts(self):
        for per_chunk in (29, 31):
            clip = sample(mapping=(1, 1, per_chunk, 1), offsets=(16, 76))
            with self.subTest(per_chunk=per_chunk), self.assertRaisesRegex(ValueError, "sample counts differ"):
                inspect(BytesIO(clip), len(clip))

    def test_reject_chunk_header_overlap_and_outside_media(self):
        for offset in (0, 15, 17, 136, 0x1_0000_0010):
            clip = sample(offsets=(offset,))
            with self.subTest(offset=offset), self.assertRaisesRegex(ValueError, "outside an mdat"):
                inspect(BytesIO(clip), len(clip))
        # The same checks apply to audio chunks and to variable sample sizes.
        clip = box(b"mdat", bytes(120)) + box(
            b"moov", track(offsets=(8,)) + track(2, box(b"mp4a", b""), fixed=0, sizes=(4, 5),
                                                 timeline=(1, 2, 1), mapping=(1, 1, 2, 1),
                                                 offsets=(120,), handler=b"soun"))
        with self.assertRaisesRegex(ValueError, "outside an mdat"):
            inspect(BytesIO(clip), len(clip))

    def test_reject_zero_byte_chunk_from_variable_sizes(self):
        for offset in (16, 136):
            clip = sample(2, fixed=0, sizes=(0, 0), timeline=(1, 2, 1001),
                          mapping=(1, 1, 2, 1), offsets=(offset,))
            with self.subTest(offset=offset), self.assertRaisesRegex(ValueError, "outside an mdat"):
                inspect(BytesIO(clip), len(clip))

    def test_limit_declared_table_entries(self):
        for table_type, clip in ((b"stsz", sample(MAX_TABLE_ENTRIES + 1, fixed=0)),
                                 (b"stts", sample(timeline=(MAX_TABLE_ENTRIES + 1,))),
                                 (b"stsc", sample(mapping=(MAX_TABLE_ENTRIES + 1,))),
                                 (b"co64", sample().replace(pack(">I4sIIQ", 24, b"co64", 0, 1, 16),
                                                            pack(">I4sIIQ", 24, b"co64", 0, MAX_TABLE_ENTRIES+1, 16)))):
            with self.subTest(table_type=table_type), self.assertRaisesRegex(
                    ValueError, f"excessive {table_type.decode()} table"):
                inspect(BytesIO(clip), len(clip))

    def test_reject_inconsistent_tables_and_fragments(self):
        for blob in (sample(59), sample()[:-1], sample()+box(b"moof", b""),
                     sample().replace(b"stts", b"xxxx"), b"\0\0\0\x02ftyp"):
            with self.subTest(size=len(blob)), self.assertRaises(ValueError):
                inspect(BytesIO(blob), len(blob))
