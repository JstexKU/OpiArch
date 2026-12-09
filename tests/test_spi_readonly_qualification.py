# SPDX-License-Identifier: GPL-3.0-only
"""Run the collector with regular-file fixtures. Never open a real block/MTD node."""

import hashlib
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "bootloader/opiarch-spi-readonly-qualification.sh"

HARNESS = r"""
source "$1"
fixture=$2 scenario=$3
PROC=$fixture/proc SYS=$fixture/sys DEV=$fixture/dev
receipt_dir=$fixture/receipts
snapshot_parent=$fixture/snapshots snapshot=$snapshot_parent/run
spi_digest=$(command sha256sum "$DEV/mtd0ro"); spi_digest=${spi_digest%% *}

have() {
    [[ $scenario == missing-tool ]] && return 1
    return 0
}

capture() {
    case $1 in
        lsblk) printf '179:2 mmcblk1p2 part\n259:0 nvme0n1 disk nvme\n253:0 dm-0 crypt\n' ;;
        lsns) printf '10 1\n20 2\n' ;;
        nsenter)
            if [[ $3 == 2 && $scenario == inaccessible-namespace ]]; then
                printf 'do-not-disclose-diagnostic' >&2
                return 1
            fi
            printf '%s\n' '21 20 179:2 / / rw - ext4 /dev/mmcblk1p2 rw'
            if [[ $3 == 2 && $scenario == remote-nvme ]]; then
                printf '%s\n' '22 21 253:0 /subdir /bind rw - ext4 /dev/dm-0 rw'
            fi ;;
        findmnt)
            if [[ $* == *'--mountpoint /boot' ]]; then printf '%s\n' '/dev/mmcblk1p1 vfat'
            elif [[ ${*: -1} == TARGET ]]; then printf '/\n'
            else printf '%s\n' '/dev/mmcblk1p2[/@] btrfs'; fi ;;
        opiarch-boot)
            [[ $# == 2 && $2 == status ]] || return 92
            if [[ $scenario == incomplete-backend-status ]]; then printf '%s\n' '{"writes_enabled": false}'; return; fi
            printf '%s\n' '{"writes_enabled": false, "physical_write_qualified": false, "v2_1_detected": true, "private": "do-not-disclose-status"}' ;;
        tty)
            [[ $scenario != no-tty ]] || return 1
            printf '/dev/tty1\n' ;;
        ps) printf '42 42\n' ;;
        readlink)
            if [[ ${4-} == "$SYS/class/mtd/mtd0" ]]; then printf '%s\n' "$mtd_sys"
            else command "$@"; fi ;;
        stat)
            case $3:$5 in
                '%t:%T':*) printf 'b3:2\n' ;;
                *) case $2 in
                    -c)
                        case $3 in
                            '%u %a')
                                if [[ $scenario == unsafe-permissions && $5 == "$snapshot_parent" ]]; then
                                    printf '0 777\n'
                                else
                                    printf '0 700\n'
                                fi ;;
                            '%a') printf '700\n' ;;
                            *) return 93 ;;
                        esac ;;
                    *) return 93 ;;
                esac ;;
            esac ;;
        btrfs) printf 'Total devices 1 FS bytes used 10\n  devid 1 size 100 used 10 path /dev/mmcblk1p2\n' ;;
        *) command "$@" ;;
    esac
}

readonly_nor_node() { [[ -f $DEV/mtd0ro ]]; }
is_block_node() { [[ -f $1 ]]; }

timeout() {
    if [[ $2 == fuser ]]; then
        shift 2
        fuser "$@"
    elif [[ $2 == dd && $scenario == different-nor-reads ]]; then
        if [[ -e $fixture/first-read ]]; then
            command timeout "$1" dd "if=$fixture/alternate-nor" "${@:4}"
        else
            touch "$fixture/first-read"
            command timeout "$@"
        fi
    else
        command timeout "$@"
    fi
}

fuser() {
    if [[ $scenario == active-consumer ]]; then return 0; fi
    if [[ $scenario == consumer-error ]]; then printf 'do-not-disclose-diagnostic' >&2; return 1; fi
    return 1
}

case $scenario in
    absent-mtd) rm -- "$PROC/mtd" ;;
    wrong-geometry) printf '8192\n' > "$SYS/class/mtd/mtd0/erasesize" ;;
    bad-original-hash) printf -v spi_digest '%064d' 0 ;;
    short-nor)
        truncate -s 4096 "$DEV/mtd0ro"
        spi_digest=$(command sha256sum "$DEV/mtd0ro"); spi_digest=${spi_digest%% *} ;;
    different-nor-reads)
        truncate -s 16777216 "$fixture/alternate-nor"
        printf x | command dd of="$fixture/alternate-nor" conv=notrunc status=none ;;
    extra-nor-sector) truncate -s 16781312 "$DEV/mtd0ro" ;;
    absent-original-hash) spi_digest= ;;
    holder) touch "$SYS/class/block/nvme0n1/holders/dm-0" ;;
    symlink-path)
        mkdir "$fixture/alternate"
        ln -s "$fixture/alternate" "$fixture/link"
        snapshot_parent=$fixture/link ;;
    absent-snapshot) rm -- "$snapshot/prepared.json"; rmdir -- "$snapshot" ;;
    absent-journal) rm -- "$snapshot/prepared.json" ;;
    unknown-recovery) printf 'unknown\000' > "$SYS/firmware/devicetree/base/chosen/u-boot,version" ;;
esac

check_recovery
check_isolation
check_nor
check_board
check_storage
check_console
report G 'NOT PROVEN' 'Workstation evidence required.'
summary
"""


class CollectorTests(unittest.TestCase):
    def run_scenario(self, scenario):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)

            def write(path, data):
                p = d / path
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)

            for pid, ns in [(1, 10), (2, 20)]:
                link = d / f"proc/{pid}/ns/mnt"
                link.parent.mkdir(parents=True)
                link.symlink_to(f"mnt:[{ns}]")
            write("proc/swaps", b"Filename Type Size Used Priority\n")
            write("proc/mtd", b'dev:    size   erasesize  name\nmtd0: 01000000 00001000 "spi4.0"\n')
            for key, value in {"name": "spi4.0", "type": "nor", "size": "16777216",
                               "erasesize": "4096", "dev": "90:0"}.items():
                write(f"sys/class/mtd/mtd0/{key}", (value + "\n").encode())
            for key, value in {
                "model": b"Xunlong Orange Pi 3B v2.1\0",
                "compatible": b"xunlong,orangepi-3b-v2.1\0rockchip,rk3566\0",
                "chosen/u-boot,version": b"2026.01-opiarch-ram-recovery-1c4495317d5c+\0",
                "serial-number": b"do-not-disclose-serial\0",
            }.items():
                write(f"sys/firmware/devicetree/base/{key}", value)

            write("sys/class/block/mmcblk1/device/type", b"SD\n")
            write("sys/class/block/mmcblk1/mmcblk1p2/dev", b"179:2\n")
            # Move the physical parent out of the flat class inventory.
            (d / "sys/devices").mkdir()
            (d / "sys/class/block/mmcblk1").rename(d / "sys/devices/mmcblk1")
            (d / "sys/class/block/mmcblk1p2").symlink_to(d / "sys/devices/mmcblk1/mmcblk1p2")
            write("sys/class/block/nvme0n1/dev", b"259:0\n")
            write("sys/class/block/dm-0/dev", b"253:0\n")
            for name in ("nvme0n1", "dm-0"):
                (d / f"sys/class/block/{name}/holders").mkdir()
                write(f"dev/{name}", b"")
            (d / "sys/class/block/dm-0/slaves").mkdir()
            (d / "sys/class/block/dm-0/slaves/nvme0n1").symlink_to(d / "sys/class/block/nvme0n1")
            write("dev/mtd0", b"")
            write("dev/mmcblk1p2", b"")
            write("dev/mtd0ro", b"")
            with (d / "dev/mtd0ro").open("r+b") as spi:
                spi.truncate(16 * 1024 * 1024)
            digest = hashlib.sha256(bytes(16 * 1024 * 1024)).hexdigest()
            write("snapshots/run/prepared.json", b"do-not-disclose-journal")
            (d / "receipts").mkdir()
            result = subprocess.run(
                ["bash", "-c", HARNESS, "_", str(SCRIPT), str(d), scenario],
                capture_output=True, text=True, timeout=15,
            )
            for secret in ("do-not-disclose", digest, str(d)):
                self.assertNotIn(secret, result.stdout)
            self.assertIn("Open blockers:", result.stdout)
            return result

    def test_baseline(self):
        result = self.run_scenario("baseline")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        for stage in "ABCEF":
            self.assertIn(f"{stage} | PASS |", result.stdout)
        for stage in "DG":
            self.assertIn(f"{stage} | NOT PROVEN |", result.stdout)

    def test_negative_scenarios(self):
        cases = {
            "absent-mtd": ("C", "NOT PROVEN"), "wrong-geometry": ("C", "STOP"),
            "bad-original-hash": ("C", "STOP"), "short-nor": ("C", "NOT PROVEN"),
            "different-nor-reads": ("C", "STOP"), "extra-nor-sector": ("C", "NOT PROVEN"), "absent-original-hash": ("C", "NOT PROVEN"),
            "inaccessible-namespace": ("B", "NOT PROVEN"), "remote-nvme": ("B", "STOP"),
            "holder": ("B", "STOP"), "active-consumer": ("B", "STOP"),
            "consumer-error": ("B", "NOT PROVEN"), "symlink-path": ("E", "NOT PROVEN"),
            "unsafe-permissions": ("E", "NOT PROVEN"), "absent-snapshot": ("E", "NOT PROVEN"),
            "absent-journal": ("E", "NOT PROVEN"), "unknown-recovery": ("A", "STOP"),
            "incomplete-backend-status": ("A", "NOT PROVEN"), "no-tty": ("F", "NOT PROVEN"), "missing-tool": ("A B C D E F", "NOT PROVEN"),
        }
        for scenario, (stages, state) in cases.items():
            with self.subTest(scenario=scenario):
                result = self.run_scenario(scenario)
                for stage in stages.split():
                    self.assertIn(f"{stage} | {state} |", result.stdout)
                    self.assertNotIn(f"{stage} | PASS |", result.stdout)
                self.assertNotIn("Read-only qualification: PASS", result.stdout)


if __name__ == "__main__":
    unittest.main()
