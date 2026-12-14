#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Consolidate the last acquisition receipts, without pretending Newt is accepted."""
import hashlib
import json
from pathlib import Path
import sys
import zipfile

def sha(data):
    return hashlib.sha256(data).hexdigest()

def main():
    pinned, out = map(Path, sys.argv[1:])
    pins = json.loads((Path(__file__).parent / "source-receipts/exception-pins.json").read_text())
    def open_pin(label):
        file = pinned / (label + ".zip")
        assert sha(file.read_bytes()) == pins[label]["sha256"]
        return zipfile.ZipFile(file)
    with open_pin("catalogue") as z:
        data = json.loads(z.read("catalogue.json"))
        pending = json.loads(z.read("missing.json"))
    assert len(data["sources"]) == 334 and len(pending) == 2
    assert data["outstanding"] == pending and not data["release_approved"]
    for i, name in enumerate(("libgcrypt", "libnewt")):
        label = "exception-" + str(i)
        with open_pin(label) as z:
            result, = json.loads(z.read("RESULTS.json"))["results"]
            row, = [r for r in pending if r["base"] == name]
            assert all(result[k] == v for k,v in row.items())
            assert not result["corresponding_arm_source_proven"]
            if name == "libgcrypt":
                assert result["status"] == "VERSIONED_SOURCE_ARCHIVE_OBTAINED_REVIEW_REQUIRED"
                evidence = result["upstream_verification"]
                assert evidence["official_upstream_signature_passed"] and evidence["original_recipe_sha256_check_passed"]
                assert not evidence["original_recipe_key_allowlist_passed"]
                path = "000-libgcrypt/" + result["filename"]
                payload = z.read(path)
                assert len(payload) == result["bytes"] and sha(payload) == result["sha256"]
                data["sources"].append({**result, "artifact": pins[label], "artifact_member": path,
                    "release_asset_name": result["filename"], "catalogue_evidence": "ZIP_AND_MEMBER_SHA256_VERIFIED",
                    "release_approved": False})
            else:
                assert result["status"] == "SOURCE_ACQUISITION_FAILED" and result["alternate_upstream_candidate_only"]
                path = "000-libnewt/alternate-upstream.tar.gz"
                payload = z.read(path)
                assert sha(payload) == result["alternate_upstream_candidate_sha256"]
                assert hashlib.sha512(payload).hexdigest() == "23f239ff599f63fdfec83ba32256a4b4e081d84fe7844a32a9770a0776df7e200315f794d031bca0f7c3526a9730fb3f62973bad40bf96618de6e336e97a8096"
                data["newt_replacement_input"] = {"artifact": pins[label], "artifact_member": path,
                    "sha256": sha(payload), "historical_recipe_checksum_verified": False,
                    "candidate_replacement_version": "0.52.25-2.1", "release_approved": False}
                remaining = [row]
    assert len(data["sources"]) == 335 and len(remaining) == 1
    assert len({(r["base"],r["version"]) for r in data["sources"] + remaining}) == 336
    data.update(candidate_count=335, outstanding=remaining)
    out.mkdir()
    for name, payload in (("catalogue.json",data),("missing.json",remaining),
                         ("STATUS.json",{"retained":335,"remaining":1,"release_approved":False})):
        (out/name).write_text(json.dumps(payload,indent=2,sort_keys=True)+"\n")
    print((out/"STATUS.json").read_text())
if __name__ == "__main__":
    main()
