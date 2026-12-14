# SPDX-License-Identifier: GPL-3.0-only
import sys
import unittest
from pathlib import Path
import importlib.machinery
import importlib.util
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/"release"))
loader=importlib.machinery.SourceFileLoader("image_release",str(root/"release/image-release.py"))
spec=importlib.util.spec_from_loader(loader.name,loader)
m=importlib.util.module_from_spec(spec)
loader.exec_module(m)

class ReleaseImages(unittest.TestCase):
    def test_asset_limit(self):
        self.assertEqual(m.asset_names("image",m.LIMIT-1),["image"])
        self.assertEqual(m.asset_names("image",m.LIMIT),["image.part001","image.part002"])
        self.assertEqual(m.asset_names("image",m.LIMIT+1),["image.part001","image.part002","image.part003"])
        with self.assertRaises(ValueError):
            m.asset_names("image",0)
    def test_sources(self):
        m.INPUTS = root / "release/history/alpha-inputs-opi022.json"
        for v in ("base","touch"):
            release,row=m.source(v)
            self.assertEqual(release,"v0.1.0-alpha.1")
            self.assertEqual(len(row["zip_sha256"]),64)
            self.assertEqual(row["variant"],v)

if __name__=="__main__":
    unittest.main()
