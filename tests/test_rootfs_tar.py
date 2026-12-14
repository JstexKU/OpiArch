# SPDX-License-Identifier: GPL-3.0-only
import importlib.util
import io
import pathlib
import tarfile
import tempfile
import subprocess
import unittest

repo = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("filter_rootfs", repo / "scripts/filter-rootfs-tar.py")
filter_rootfs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(filter_rootfs)


class TarFilterTests(unittest.TestCase):
    def test_pax_metadata_and_multiple_markers(self):
        raw = io.BytesIO()
        payload = b"abc" * 1000
        long_name = "usr/lib/" + "a" * 180
        with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as archive:
            for name in (".dockerenv", "./run/.containerenv", "./run/systemd/container"):
                entry = tarfile.TarInfo(name)
                entry.size = 3
                archive.addfile(entry, io.BytesIO(b"bad"))
            entry = tarfile.TarInfo(long_name)
            entry.size = len(payload)
            entry.uid, entry.gid, entry.mode = 123, 456, 0o4755
            entry.pax_headers = {"SCHILY.xattr.security.capability": "a\x00\udcffb",
                                 "SCHILY.xattr.user.test": "value", "mtime": "123.456"}
            archive.addfile(entry, io.BytesIO(payload))
            link = tarfile.TarInfo("usr/lib/hardlink")
            link.type, link.linkname = tarfile.LNKTYPE, long_name
            archive.addfile(link)
            link = tarfile.TarInfo("usr/bin/symlink")
            link.type, link.linkname = tarfile.SYMTYPE, "../lib/hardlink"
            archive.addfile(link)
            device = tarfile.TarInfo("dev/test")
            device.type, device.devmajor, device.devminor = tarfile.CHRTYPE, 1, 3
            archive.addfile(device)
            entry = tarfile.TarInfo("etc/keep")
            entry.size = 4
            archive.addfile(entry, io.BytesIO(b"keep"))
        raw.seek(0)
        clean = io.BytesIO()
        self.assertEqual(filter_rootfs.filter_archive(raw, clean), 3)
        clean.seek(0)
        with tarfile.open(fileobj=clean) as archive:
            self.assertEqual(archive.getnames(), [long_name, "usr/lib/hardlink",
                                                 "usr/bin/symlink", "dev/test", "etc/keep"])
            entry = archive.getmember(long_name)
            self.assertEqual((entry.uid, entry.gid, entry.mode), (123, 456, 0o4755))
            self.assertEqual(entry.pax_headers["SCHILY.xattr.security.capability"], "a\x00\udcffb")
            self.assertEqual(entry.pax_headers["SCHILY.xattr.user.test"], "value")
            self.assertEqual(entry.pax_headers["mtime"], "123.456")
            self.assertEqual(archive.extractfile(entry).read(), payload)
            self.assertEqual(archive.extractfile("usr/lib/hardlink").read(), payload)
            self.assertEqual(archive.getmember("usr/bin/symlink").linkname, "../lib/hardlink")
            self.assertEqual(archive.getmember("dev/test").devminor, 3)
            self.assertEqual(archive.extractfile("etc/keep").read(), b"keep")
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "clean.tar"
            path.write_bytes(clean.getvalue())
            # The real image builder uses GNU tar, not Python extraction.
            subprocess.run(["tar", "-tf", str(path)], check=True, stdout=subprocess.DEVNULL)

    def test_reject_hardlink_to_marker(self):
        raw = io.BytesIO()
        with tarfile.open(fileobj=raw, mode="w") as archive:
            entry = tarfile.TarInfo("bad-link")
            entry.type, entry.linkname = tarfile.LNKTYPE, "./.dockerenv"
            archive.addfile(entry)
        raw.seek(0)
        with self.assertRaises(ValueError):
            filter_rootfs.filter_archive(raw, io.BytesIO())


if __name__ == "__main__":
    unittest.main()
