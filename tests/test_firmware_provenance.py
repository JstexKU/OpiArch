# SPDX-License-Identifier: GPL-3.0-only
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("fw", root / "firmware/check-provenance.py")
fw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fw)


class ProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.m = json.loads(fw.MANIFEST.read_text())

    def test_pins_and_block(self):
        fw.validate(self.m)
        for key, value in (("redistribution", "approved"), ("local_match", "verified")):
            m = copy.deepcopy(self.m)
            m["files"][0][key] = value
            with self.assertRaises(ValueError):
                fw.validate(m)
        m = copy.deepcopy(self.m)
        m["decision"] = "GO"
        with self.assertRaises(ValueError):
            fw.validate(m)

    def test_compare_matches_unknown_and_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for f in self.m["files"]:
                payload = f["name"].encode()
                (directory / f["name"]).write_bytes(payload)
                f["candidates"][0].update(size=len(payload), sha256=hashlib.sha256(payload).hexdigest())
            self.assertTrue(all(r["status"] == "matched" for r in fw.compare(directory, self.m)))
            name = self.m["files"][0]["name"]
            (directory / name).write_bytes(b"wrong")
            self.assertEqual(fw.compare(directory, self.m)[0]["status"], "unknown")
            (directory / name).unlink()
            (directory / name).symlink_to(self.m["files"][1]["name"])
            self.assertEqual(fw.compare(directory, self.m)[0]["status"], "missing_or_symlink")


if __name__ == "__main__":
    unittest.main()
