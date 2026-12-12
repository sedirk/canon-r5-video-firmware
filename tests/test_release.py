"""Run without a ROM, a camera or an ARM toolchain."""
# SPDX-License-Identifier: GPL-3.0-or-later
import base64
import hashlib
import html
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import make_patcher
import r5_build as builder


class ReleaseTests(unittest.TestCase):
    def test_offline_license(self):
        page = (ROOT/make_patcher.NAME).read_text(encoding="utf-8")
        license_text = (ROOT/"LICENSE").read_text(encoding="utf-8")
        self.assertIn("Version 3, 29 June 2007", license_text)
        self.assertIn("SPDX-License-Identifier: GPL-3.0-or-later", page)
        self.assertIn(html.escape(license_text, quote=False), page)

    def test_source_lock(self):
        builder.pinned()
        self.assertEqual(builder.PIN,"623ddf2adfc260bb100470fb0a983bb2416e534a")

    def test_one_profile(self):
        with self.assertRaisesRegex(ValueError, "Only the v1"):
            builder.build("hist2",None,None,None)

    def test_original_page_is_absent(self):
        page = (ROOT/make_patcher.NAME).read_bytes()
        match = re.search(rb'const \{spec:s,segments\} = (.+);',page)
        package = json.loads(match.group(1))
        spec = json.loads((ROOT/"patches/v1.json").read_bytes())
        self.assertEqual(package["spec"],spec)
        self.assertEqual(make_patcher.render(spec,package["segments"]),page)
        self.assertEqual(spec["sha256"],builder.IMAGE_SHA256)
        self.assertEqual(len(spec["checks"]),273)
        self.assertEqual(len(spec["edits"]),7)
        prefix, suffix = [base64.b64decode(x,validate=True) for x in package["segments"]]
        self.assertEqual([hashlib.sha256(p).hexdigest() for p in (prefix,suffix)],spec["segmentHashes"])
        self.assertEqual(len(prefix),1152)
        self.assertEqual(len(prefix)+len(suffix)+4+4096,48576)
        self.assertIn(b"connect-src 'none'",page)
        self.assertNotIn(b'<script src=',page)

    def test_guide(self):
        sys.path.insert(0,str(ROOT/"experiments/high-resolution"))
        import mode_guide
        self.assertEqual(mode_guide.OUT.read_text(encoding="utf-8"),mode_guide.build())

    def test_supported_target(self):
        fw, regions = builder.rom.load_reference()
        self.assertEqual(fw["target"], "Canon EOS R5 firmware 2.2.1")
        self.assertEqual(sum(map(len,regions.values())),206)
        self.assertEqual(fw["dump_bytes"],64*1024*1024)
