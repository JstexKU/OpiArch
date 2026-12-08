#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Acceptance policy for available filesystem capacity, not apparent tar size."""
import argparse
import json
import os

MIB = 1024**2


def check(total, available, minimum=768 * MIB, percent=15):
    if total <= 0 or not 0 <= available <= total:
        raise ValueError("invalid filesystem counters")
    if available < minimum or available * 100 < total * percent:
        raise ValueError(f"insufficient free space: {available} of {total} bytes; "
                         f"need {minimum} bytes and {percent}%")
    return {"total_bytes": total, "available_bytes": available,
            "available_percent": round(100 * available / total, 2)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root")
    parser.add_argument("boot")
    args = parser.parse_args()
    results = {}
    for name, path, minimum in (("root", args.root, 768 * MIB),
                                ("boot", args.boot, 256 * MIB)):
        info = os.statvfs(path)
        results[name] = check(info.f_blocks * info.f_frsize,
                              info.f_bavail * info.f_frsize, minimum)
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
