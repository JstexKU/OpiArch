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
PROC=$fixture/proc SYS=$fixture/sys DEV=$fixture/dev RAM=$fixture/ram
receipt_dir=$fixture/receipts
snapshot_parent=$fixture/snapshots snapshot=$snapshot_parent/run
spi_digest=$(command sha256sum "$DEV/mtd0ro"); spi_digest=${spi_digest%% *}

have() {
    [[ $scenario == missing-tool ]] && return 1
    return 0
}

capture() {
    case $1 in
        lsblk) printf '179:2 mmcblk1p2 part\n259:0 nvme0n1 disk nvme\n253:0 dm-0 crypt\n251:0 zram0 disk\n' ;;
        findmnt)
            if [[ $* == *'--mountpoint /boot' ]]; then printf '%s\n' '/dev/mmcblk1p1 vfat'
            elif [[ ${*: -1} == OPTIONS ]]; then
                if [[ $scenario == storage-readonly ]]; then printf 'ro,relatime\n'
                else printf 'rw,relatime\n'; fi
            elif [[ ${*: -1} == TARGET ]]; then printf '/\n'
            elif [[ ${*: -1} == FSTYPE,TARGET ]]; then
                if [[ $scenario == reference-not-tmpfs ]]; then printf 'btrfs /\n'
                else printf 'tmpfs %s\n' "$RAM"; fi
            elif [[ $scenario == storage-foreign ]]; then printf '%s\n' '/dev/nvme0n1p2 btrfs'
            else printf '%s\n' '/dev/mmcblk1p2[/@] btrfs'; fi ;;
        opiarch-boot)
            [[ $# == 2 && $2 == status ]] || return 92
            if [[ $scenario == incomplete-backend-status || $scenario == temporary-* ]]; then printf '%s\n' '{"writes_enabled": false}'; return; fi
            if [[ $scenario == first-write-open ]]; then
                printf '%s\n' '{"writes_enabled": false, "physical_write_qualified": false, "first_write_qualification_enabled": true, "v2_1_detected": true}'
            else printf '%s\n' '{"writes_enabled": false, "physical_write_qualified": false, "v2_1_detected": true, "private": "do-not-disclose-status"}'; fi ;;
        tty)
            [[ $scenario != no-tty ]] || return 1
            if [[ $scenario == pty ]]; then printf '/dev/pts/3\n'; else printf '/dev/tty8\n'; fi ;;
        ps) printf '42 42\n' ;;
        readlink)
            if [[ ${4-} == "$SYS/class/mtd/mtd0" ]]; then printf '%s\n' "$mtd_sys"
            else command "$@"; fi ;;
        stat)
            if [[ $2 == -f && $4 == '%a %S' ]]; then printf '500000 4096\n'; return; fi
            case $3:$5 in
                '%t:%T':/dev/zram0) printf 'fb:0\n' ;;
                '%t:%T':/dev/nvme0n1|'%t:%T':"$DEV/nvme0n1")
                    if [[ $scenario == wrong-devt && $5 == "$DEV/nvme0n1" ]]; then printf '103:1\n'
                    else printf '103:0\n'; fi ;;
                '%t:%T':"$DEV/dm-0") printf 'fd:0\n' ;;
                '%t:%T':"$DEV/nvme0") printf 'f2:0\n' ;;
                '%t:%T':"$DEV/ng0n1") printf 'f3:0\n' ;;
                '%t:%T':"$DEV/mtd0") printf '5a:0\n' ;;
                '%t:%T':"$DEV/mtd0ro") printf '5a:1\n' ;;
                '%t:%T':*) printf 'b3:2\n' ;;
                *) case $2 in
                    -c)
                        case $3 in
                            '%u %a')
                                if [[ $scenario == bad-reference-permissions && $5 == "$RAM/original.sha256" ]]; then
                                    printf '0 644\n'
                                elif [[ $scenario == bad-reference-owner && $5 == "$RAM/original.sha256" ]]; then
                                    printf '1000 600\n'
                                elif [[ $scenario == unsafe-permissions && $5 == "$snapshot_parent" ]]; then
                                    printf '0 777\n'
                                else
                                    printf '0 700\n'
                                fi ;;
                            '%a') printf '700\n' ;;
                            *) command "$@" ;;
                        esac ;;
                    *) command "$@" ;;
                esac ;;
            esac ;;
        btrfs)
            if [[ $scenario == storage-multi ]]; then
                printf 'Total devices 2 FS bytes used 10\n  devid 1 size 100 used 10 path /dev/mmcblk1p2\n  devid 2 size 100 used 10 path /dev/nvme0n1p2\n'
            else printf 'Total devices 1 FS bytes used 10\n  devid 1 size 100 used 10 path /dev/mmcblk1p2\n'; fi ;;
        *) command "$@" ;;
    esac
}

evidence_probe() {
    case $1 in
        proc)
            printf '%s\n' 'B.namespaces | PASS | Fixture namespace coverage.'
            case $scenario in
                timeout-namespace|inaccessible-namespace|pid-disappeared|pid-reused|namespace-changed|mountinfo-changed|root-changed|different-process-root|partial-mountinfo|malformed-mountinfo|empty-mountinfo|missing-root-mount|unstable-namespaces)
                    printf '%s\n' 'B.access | NOT PROVEN | Fixture procfs race.' ;;
                *) printf '%s\n' 'B.access | PASS | Fixture rooted views.' ;;
            esac
            case $scenario in
                remote-nvme|one-row-nvme) printf '%s\n' 'B.mounts | STOP | Fixture NVMe backing.' ;;
                one-row-unknown) printf '%s\n' 'B.mounts | NOT PROVEN | Unknown backing.' ;;
                *) printf '%s\n' 'B.mounts | PASS | Fixture known backing.' ;;
            esac
            printf '%s\n' 'B.btrfs | PASS | Fixture SD.' 'B.fd | PASS | Fixture readers.' ;;
        otp) printf '%s\n' 'D.otp | NOT PROVEN | Fixture no OTP.' ;;
        *) return 1 ;;
    esac
}

readonly_nor_node() { [[ -f $DEV/mtd0ro ]]; }
is_block_node() { [[ -f $1 ]]; }
is_character_node() { [[ -f $1 ]]; }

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
    if [[ $# != 1 || $1 != "$DEV/"* || $1 == -- ]]; then
        printf 'No process specification given\n' >&2
        return 1
    fi
    if [[ $scenario == consumer-timeout ]]; then return 124; fi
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
    zram) printf '/dev/zram0 partition 1048576 0 100\n' >> "$PROC/swaps" ;;
    nvme-swap) printf '/dev/nvme0n1 partition 1048576 0 100\n' >> "$PROC/swaps" ;;
    holder) touch "$SYS/class/block/nvme0n1/holders/dm-0" ;;
    symlink-path)
        mkdir "$fixture/alternate"
        ln -s "$fixture/alternate" "$fixture/link"
        snapshot_parent=$fixture/link ;;
    absent-snapshot) rm -- "$snapshot/prepared.json"; rmdir -- "$snapshot" ;;
    absent-journal) rm -- "$snapshot/prepared.json" ;;
    temporary-*)
        bundle=$RAM/artifact
        expected_commit=0123456789012345678901234567890123456789
        mkdir -p "$bundle/bootloader"
        printf '%s\n' "$expected_commit" > "$bundle/git-commit.txt"
        cat > "$bundle/bootloader/opiarch-boot.py" <<'BACKEND'
import json
import sys
assert sys.argv[1:] == ["status"]
print(json.dumps({"writes_enabled": False, "physical_write_qualified": False, "v2_1_detected": True}))
BACKEND
        (cd "$bundle" && sha256sum bootloader/opiarch-boot.py git-commit.txt > SHA256SUMS)
        manifest_sha=$(sha256sum "$bundle/SHA256SUMS"); manifest_sha=${manifest_sha%% *}
        if [[ $scenario == temporary-tampered ]]; then printf 'raise RuntimeError()\n' >> "$bundle/bootloader/opiarch-boot.py"; fi
        if [[ $scenario == temporary-wrong-commit ]]; then expected_commit=1111111111111111111111111111111111111111; fi ;;
    reference-*|bad-reference-*)
        mkdir "$RAM"
        reference_file=$RAM/original.sha256
        printf '%s\n' "$spi_digest" > "$reference_file"
        chmod 600 "$reference_file"
        case $scenario in
            reference-symlink)
                mv "$reference_file" "$RAM/actual"
                ln -s "$RAM/actual" "$reference_file" ;;
            reference-malformed) printf '%064d\n\n' 0 > "$reference_file" ;;
            reference-nul) printf '\0%s' "${spi_digest:1}" > "$reference_file" ;;
        esac
        spi_digest=
        if ! load_reference; then reference_error=1; fi ;;
    inactive-vt) printf 'tty7\n' > "$SYS/class/tty/tty0/active" ;;
    ssh) export SSH_CONNECTION='mock ssh' ;;
    unknown-recovery) printf 'unknown\000' > "$SYS/firmware/devicetree/base/chosen/u-boot,version" ;;
esac

if [[ $scenario == storage-* ]]; then
    case $scenario in
        storage-other) storage_probe "$fixture";;
        storage-child) storage_probe "$snapshot";;
        *) storage_probe "$snapshot_parent";;
    esac
    exit $?
fi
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

            write("proc/swaps", b"Filename Type Size Used Priority\n")
            write("sys/class/tty/tty0/active", b"tty8\n")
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
            write("sys/class/block/zram0/dev", b"251:0\n")
            for name in ("nvme0n1", "dm-0"):
                (d / f"sys/class/block/{name}/holders").mkdir()
                write(f"dev/{name}", b"")
            (d / "sys/class/block/dm-0/slaves").mkdir()
            (d / "sys/class/block/dm-0/slaves/nvme0n1").symlink_to(d / "sys/class/block/nvme0n1")
            write("dev/mtd0", b"")
            write("sys/class/nvme/nvme0/dev", b"242:0\n")
            write("sys/class/nvme-generic/ng0n1/dev", b"243:0\n")
            write("dev/nvme0", b"")
            write("dev/ng0n1", b"")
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
            if not scenario.startswith("storage-"):
                self.assertIn("Open blockers:", result.stdout)
            return result

    def test_baseline(self):
        for scenario in ("baseline", "zram"):
            with self.subTest(scenario=scenario):
                result = self.run_scenario(scenario)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                for stage in "ABCF":
                    self.assertIn(f"{stage} | PASS |", result.stdout)
                for subcheck in ("access", "mounts", "swap", "block", "controllers", "generic", "mtd"):
                    self.assertIn(f"B.{subcheck} | PASS |", result.stdout)
                self.assertIn("E.readiness | PASS |", result.stdout)
                for stage in "DEG":
                    self.assertIn(f"{stage} | NOT PROVEN |", result.stdout)

    def test_transaction_storage_probe(self):
        for scenario in ("storage-ok", "storage-child"):
            with self.subTest(scenario=scenario):
                result = self.run_scenario(scenario)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), "E.runtime | PASS | Qualified private SD storage.")
        for scenario in ("storage-readonly", "storage-other", "storage-multi", "storage-foreign"):
            with self.subTest(scenario=scenario):
                result = self.run_scenario(scenario)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("E.runtime | PASS |", result.stdout)

    def test_temporary_backend_and_private_reference(self):
        result = self.run_scenario("temporary-backend")
        self.assertIn("A.installed | NOT PROVEN |", result.stdout)
        self.assertIn("A.temporary | PASS |", result.stdout)
        self.assertIn("A | PASS |", result.stdout)
        result = self.run_scenario("reference-ok")
        self.assertIn("C | PASS |", result.stdout)

    def test_report_pipeline_keeps_collector_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.txt"
            fixture = 'if (printf "%s\n" "sanitized"; exit 2) | tee "$1"; then rc=("${PIPESTATUS[@]}"); else rc=("${PIPESTATUS[@]}"); fi; ((rc[1] == 0)) || exit 125; exit "${rc[0]}"'
            result = subprocess.run(["bash", "-o", "pipefail", "-c", fixture, "_", str(report)],
                                    capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(report.read_text(), "sanitized\n")

    def test_negative_scenarios(self):
        cases = {
            "absent-mtd": ("C", "NOT PROVEN"), "wrong-geometry": ("C", "STOP"),
            "bad-original-hash": ("C", "STOP"), "short-nor": ("C", "NOT PROVEN"),
            "different-nor-reads": ("C", "STOP"), "extra-nor-sector": ("C", "NOT PROVEN"), "absent-original-hash": ("C", "NOT PROVEN"),
            "inaccessible-namespace": ("B B.access", "NOT PROVEN"),
            "timeout-namespace": ("B B.access", "NOT PROVEN"),
            "pid-disappeared": ("B B.access", "NOT PROVEN"),
            "pid-reused": ("B B.access", "NOT PROVEN"),
            "namespace-changed": ("B B.access", "NOT PROVEN"),
            "mountinfo-changed": ("B B.access", "NOT PROVEN"),
            "root-changed": ("B B.access", "NOT PROVEN"),
            "different-process-root": ("B B.access", "NOT PROVEN"),
            "partial-mountinfo": ("B B.access", "NOT PROVEN"),
            "malformed-mountinfo": ("B B.access", "NOT PROVEN"),
            "empty-mountinfo": ("B B.access", "NOT PROVEN"),
            "missing-root-mount": ("B B.access", "NOT PROVEN"),
            "one-row-unknown": ("B B.mounts", "NOT PROVEN"),
            "one-row-nvme": ("B B.mounts", "STOP"),
            "wrong-devt": ("B B.block", "NOT PROVEN"),
            "consumer-timeout": ("B B.block B.controllers B.generic B.mtd", "NOT PROVEN"),
            "unstable-namespaces": ("B B.repeat", "NOT PROVEN"), "remote-nvme": ("B", "STOP"),
            "nvme-swap": ("B B.swap", "STOP"), "holder": ("B B.holders", "STOP"), "active-consumer": ("B", "STOP"),
            "consumer-error": ("B", "NOT PROVEN"), "symlink-path": ("E", "NOT PROVEN"),
            "unsafe-permissions": ("E", "NOT PROVEN"), "absent-snapshot": ("E", "NOT PROVEN"),
            "absent-journal": ("E", "NOT PROVEN"), "unknown-recovery": ("A", "STOP"),
            "bad-reference-permissions": ("C", "NOT PROVEN"), "bad-reference-owner": ("C", "NOT PROVEN"),
            "reference-symlink": ("C", "NOT PROVEN"), "reference-malformed": ("C", "NOT PROVEN"),
            "reference-nul": ("C", "NOT PROVEN"), "reference-not-tmpfs": ("C", "NOT PROVEN"),
            "temporary-tampered": ("A A.temporary", "NOT PROVEN"), "temporary-wrong-commit": ("A A.temporary", "NOT PROVEN"),
            "pty": ("F", "STOP"), "ssh": ("F", "STOP"), "inactive-vt": ("F", "STOP"),
            "first-write-open": ("A A.installed", "STOP"),
            "incomplete-backend-status": ("A", "NOT PROVEN"), "no-tty": ("F", "NOT PROVEN"), "missing-tool": ("A B C D E F", "NOT PROVEN"),
        }
        for scenario, (stages, state) in cases.items():
            with self.subTest(scenario=scenario):
                result = self.run_scenario(scenario)
                for stage in stages.split():
                    self.assertIn(f"{stage} | {state} |", result.stdout)
                    self.assertNotIn(f"{stage} | PASS |", result.stdout)
                if "B" in stages.split() and scenario != "missing-tool":
                    for unaffected in "ACF":
                        self.assertIn(f"{unaffected} | PASS |", result.stdout)
                self.assertNotIn("Read-only qualification: PASS", result.stdout)


if __name__ == "__main__":
    unittest.main()
