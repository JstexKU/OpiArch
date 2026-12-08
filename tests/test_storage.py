# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
from pathlib import Path
import copy
import unittest

root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("storage", root / "installer/opiarch-storage.py")
storage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(storage)


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.table = {"label": "gpt", "sectorsize": 512, "partitions": [
            {"start": 32768, "size": 2097152, "type": storage.FAT, "name": "OPIARCH_BOOT"},
            {"start": 2129920, "size": 400000, "type": storage.LINUX, "name": "OPIARCH_ROOT"}]}

    def test_growth(self):
        _, p, end = storage.geometry(self.table, 4000000)
        self.assertEqual(p["start"], 2129920)
        self.assertEqual(end, 3999966)

    def test_reject(self):
        for mutate in (lambda t: t.update(label="dos"),
                       lambda t: t.update(sectorsize=4096),
                       lambda t: t["partitions"].append({}),
                       lambda t: t["partitions"][0].update(start=2048),
                       lambda t: t["partitions"][1].update(attrs="RequiredPartition"),
                       lambda t: t["partitions"][1].update(size=9999999)):
            t = copy.deepcopy(self.table)
            mutate(t)
            with self.assertRaises(ValueError):
                storage.geometry(t, 4000000)


if __name__ == "__main__":
    unittest.main()
