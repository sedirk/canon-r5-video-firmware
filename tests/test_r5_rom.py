"""Offline checks. All ROM bytes used here are synthetic."""
from hashlib import sha256
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import r5_rom as rom

sys.path.insert(0, str(rom.UPSTREAM / "tools"))
from contracts import thumb_branch


class ReferenceTests(unittest.TestCase):
    def test_public_coverage_is_not_a_dump(self):
        report = rom.analyze()
        self.assertEqual(report["mode"], "reference_only")
        self.assertNotIn("sha256", report)
        sites = report["site_coverage"]
        self.assertFalse(sites["duration_getter_candidate"]["covering_regions"])
        self.assertFalse(sites["append_check_not_proven_stop"]["covering_regions"])
        self.assertIn("record_indicator_page_e07c6000",
                      sites["gui_set_recording_state"]["covering_regions"])

    def test_thumb_decoder_forward_backward_and_jump(self):
        site = rom.BASE + 0x1000000
        for delta in (-0x1000000, -0x600002, -4, 0, 2, 0x700400, 0xfffffe):
            dest = site + 4 + delta
            bl = thumb_branch(site, dest | 1, link=True)
            self.assertEqual(rom.thumb_bl_target(bl, 0, site), dest)
            b = thumb_branch(site, dest | 1, link=False)
            self.assertIsNone(rom.thumb_bl_target(b, 0, site))
        self.assertIsNone(rom.thumb_bl_target(bytes(4), 0))

    def test_bl_scanner_obeys_alignment(self):
        target = rom.BASE + 0x5a0
        call = thumb_branch(rom.BASE + 2, target | 1, link=True)
        self.assertEqual(rom.bl_candidates(b"xx" + call, [target])[rom.address(target)],
                         [rom.address(rom.BASE + 2)])
        self.assertEqual(rom.bl_candidates(b"x" + call, [target])[rom.address(target)], [])

    def test_ascii_literals_and_pair_distance(self):
        blob = struct.pack("<II", 1799000, 449000) + b"FaCeYuV" + bytes(301) + struct.pack("<I", 449000)
        leads = rom.scan(blob)
        self.assertEqual(leads["ascii_case_insensitive"]["FaceYuv"], ["0xE0000008"])
        self.assertEqual(leads["duration_pairs_within_256_bytes"], [["0xE0000000", "0xE0000004"]])
        self.assertEqual(len(rom.offsets(b"x" * 999, b"x")), rom.LIMIT)

    def test_fir_or_truncated_rom_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("EOSR5221.FIR", "eosr5.zip", "bad.bin"):
                path = Path(folder, name)
                path.write_bytes(b"abc")
                with self.assertRaises(ValueError):
                    rom.read_dump(path)
                self.assertEqual(path.read_bytes(), b"abc")

    def test_synthetic_positive_mutation_and_version_gate(self):
        data = struct.pack("<II", 0xffffffff, 2)
        fw = {"main_start": rom.BASE, "signature_words": 2, "signature": 1,
              "target": "synthetic", "patches": [{"offset": 4, "expected": "02000000"}]}
        groups = {"fake": [{"address": rom.BASE, "bytes": 8, "name": "sample",
                            "sha256": sha256(data).hexdigest()}]}
        self.assertTrue(rom.check_fingerprints(data, fw, groups)["all_listed_checks_match"])
        changed = rom.check_fingerprints(bytes(8), fw, groups)
        self.assertEqual(changed["startup_mismatch_offsets"], [4])
        self.assertEqual(changed["mismatch_names"]["fake"], ["sample"])
        with patch.object(rom, "load_reference", return_value=(fw, groups)), \
             patch.object(rom, "read_dump", return_value=data):
            for version in ("2.2.0", "2.2.1"):
                result = rom.analyze(Path("dummy"), version)
                self.assertEqual("candidate_thumb_bl_to_221_sites" in result, version == "2.2.1")
                self.assertEqual(result["device_compatibility"], "not_established")

    def test_blank_full_size_rejected_by_fingerprints(self):
        fw, groups = rom.load_reference()
        checks = rom.check_fingerprints(bytes(rom.SIZE), fw, groups)
        self.assertFalse(checks["all_listed_checks_match"])
        self.assertFalse(checks["word_sum_matches"])
        self.assertEqual(len(checks["mismatch_names"]["record"]), 3)
