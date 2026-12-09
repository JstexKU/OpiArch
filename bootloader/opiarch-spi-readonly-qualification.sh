#!/bin/bash -p
# SPDX-License-Identifier: GPL-3.0-only
# The executable fixes its input roots. Tests source the functions with fixtures.
set -o pipefail
export LC_ALL=C PYTHONDONTWRITEBYTECODE=1
declare -A status detail
declare -A block_by_id nvme_block
declare -a missing nvme_devices
PROC=/proc SYS=/sys DEV=/dev
snapshot_parent= snapshot=
receipt_dir=/var/lib/opiarch/spi-used-approvals
spi_digest= board_digest=
export -n spi_digest board_digest
recovery_version=2026.01-opiarch-ram-recovery-1c4495317d5c+
mtd_sys=/sys/devices/platform/fe300000.spi/spi_master/spi4/spi4.0/mtd/mtd0

report() {
    status[$1]=$2
    detail[$1]=$3
    printf '%s | %s | %s\n' "$1" "$2" "$3"
}

have() {
    local cmd
    for cmd in "$@"; do command -v "$cmd" >/dev/null || return 1; done
}

# Suppress source paths, raw metadata and diagnostics that can disclose evidence.
capture() { timeout 15 "$@" 2>/dev/null; }
dt_value() { tr -d '\000' < "$SYS/firmware/devicetree/base/$1"; }

check_recovery() {
    local model compatible version root boot output
    if ! have timeout tr findmnt opiarch-boot ||
       ! model=$(dt_value model) || ! compatible=$(tr '\000' '\n' < "$SYS/firmware/devicetree/base/compatible") ||
       ! version=$(dt_value chosen/u-boot,version) ||
       ! root=$(capture findmnt -rn -o SOURCE,FSTYPE --mountpoint /) ||
       ! boot=$(capture findmnt -rn -o SOURCE,FSTYPE --mountpoint /boot) ||
       ! output=$(capture opiarch-boot status) || [[ -z $root || -z $boot || -z $version ]]; then
        report A 'NOT PROVEN' 'Recovery identity, mounts or backend status could not be collected.'
    elif [[ ${model,,} != *"orange pi 3b"* || ${model,,} != *"v2.1"* ||
         $'\n'$compatible$'\n' != *$'\nxunlong,orangepi-3b-v2.1\n'* ||
         $'\n'$compatible$'\n' != *$'\nrockchip,rk3566\n'* ||
         $version != "$recovery_version" || $root != '/dev/mmcblk1p2[/@] btrfs' ||
         $boot != '/dev/mmcblk1p1 vfat' ]]; then
        report A STOP 'Board, Recovery runtime marker or SD root/boot differs from the expected setup.'
    elif [[ $output =~ \"writes_enabled\"[[:space:]]*:[[:space:]]*true[,[:space:]] ||
            $output =~ \"physical_write_qualified\"[[:space:]]*:[[:space:]]*true[,[:space:]] ||
            $output =~ \"v2_1_detected\"[[:space:]]*:[[:space:]]*false[,[:space:]] ]]; then
        report A STOP 'Backend reported an open write gate or an unexpected board.'
    elif [[ ! $output =~ \"writes_enabled\"[[:space:]]*:[[:space:]]*false[,[:space:]] ||
            ! $output =~ \"physical_write_qualified\"[[:space:]]*:[[:space:]]*false[,[:space:]] ||
            ! $output =~ \"v2_1_detected\"[[:space:]]*:[[:space:]]*true[,[:space:]] ]]; then
        report A 'NOT PROVEN' 'Backend status lacks the required board or write-gate fields.'
    else
        report A PASS 'Board, expected Recovery marker, SD mounts and closed backend gates observed. The marker is not cryptographic attestation.'
    fi
}

block_inventory() {
    local inventory id name type transport extra k slave parent
    inventory=$(capture lsblk -nr -o MAJ:MIN,KNAME,TYPE,TRAN) || return 1
    [[ -n $inventory ]] || return 1
    while read -r id name type transport extra; do
        [[ $id =~ ^[0-9]+:[0-9]+$ && $name =~ ^[A-Za-z0-9._!+-]+$ && -n $type && -z $extra ]] || return 1
        [[ -z ${block_by_id[$id]+x} || ${block_by_id[$id]} == "$name" ]] || return 1
        block_by_id[$id]=$name
        if [[ $transport == nvme || $name =~ ^nvme[0-9] ]]; then nvme_block[$name]=1; fi
    done <<< "$inventory"

    # Validate that lsblk includes all sysfs block nodes and propagate NVMe
    # ancestry through partition parents and stacked block-device slaves.
    local changes=1
    for k in "$SYS"/class/block/*; do
        [[ -e $k && -r $k/dev ]] || return 1
        read -r id < "$k/dev" || return 1
        [[ $id =~ ^[0-9]+:[0-9]+$ && ${block_by_id[$id]-} == "${k##*/}" ]] || return 1
    done
    while ((changes)); do
        changes=0
        for name in "${block_by_id[@]}"; do
            [[ -z ${nvme_block[$name]+x} ]] || continue
            k=$SYS/class/block/$name
            if [[ -e $k/partition ]]; then
                parent=$(capture readlink -f -- "$k/..") || return 1
                if [[ -n ${nvme_block[${parent##*/}]+x} ]]; then nvme_block[$name]=1; changes=1; fi
            fi
            for slave in "$k"/slaves/*; do
                [[ -e $slave ]] || continue
                if [[ -n ${nvme_block[${slave##*/}]+x} ]]; then nvme_block[$name]=1; changes=1; fi
            done
        done
    done
    for name in "${!nvme_block[@]}"; do nvme_devices+=("$DEV/$name"); done
}

# Return 0 for an identified NVMe backing device, 1 for a known non-NVMe
# device, and 2 when an identity could not be resolved.
nvme_id() {
    local name=${block_by_id[$1]-}
    [[ -n $name ]] || return 2
    [[ -n ${nvme_block[$name]+x} ]]
}

namespace_inventory() {
    local list ns pid extra link proc num
    local -A seen=()
    list=$(capture lsns -nr -t mnt -o NS,PID) || return 1
    [[ -n $list ]] || return 1
    while read -r ns pid extra; do
        [[ $ns =~ ^[1-9][0-9]*$ && $pid =~ ^[1-9][0-9]*$ && -z $extra && -z ${seen[$ns]+x} ]] || return 1
        link=$(capture readlink -- "$PROC/$pid/ns/mnt") || return 1
        [[ $link == "mnt:[$ns]" ]] || return 1
        seen[$ns]=$pid
    done <<< "$list"
    # Cross-check all visible live processes, including privileges that could
    # prevent lsns from reporting their namespace.
    for proc in "$PROC"/[0-9]*; do
        [[ -d $proc ]] || continue
        link=$(capture readlink -- "$proc/ns/mnt") || return 1
        [[ $link =~ ^mnt:\[([1-9][0-9]*)\]$ ]] || return 1
        num=${BASH_REMATCH[1]}
        [[ -n ${seen[$num]+x} ]] || return 1
    done
    printf '%s\n' "$list"
}

# Examine all mounted Btrfs members, including filesystems with virtual
# mountinfo device numbers and multiple physical members.
btrfs_backing() {
    local fs member id found=0 rc uncertain=0
    [[ -d $SYS/fs/btrfs && -r $SYS/fs/btrfs && -x $SYS/fs/btrfs ]] || return 2
    for fs in "$SYS"/fs/btrfs/*/devices; do
        [[ -d $fs ]] || continue
        [[ -r $fs && -x $fs ]] || return 2
        for member in "$fs"/*; do
            [[ -e $member ]] || continue
            found=1
            if ! read -r id < "$member/dev" || [[ ! $id =~ ^[0-9]+:[0-9]+$ ]]; then uncertain=1; continue; fi
            nvme_id "$id"; rc=$?
            ((rc == 0)) && return 0
            ((rc == 2)) && uncertain=1
        done
    done
    ((found && ! uncertain)) && return 1
    return 2
}

check_namespaces() {
    local list=$1 ns pid link mounts line id fs rc separator i root_seen uncertain=0
    local -a fields
    while read -r ns pid; do
        if ! mounts=$(capture nsenter --target "$pid" --mount -- cat /proc/self/mountinfo) ||
           ! link=$(capture readlink -- "$PROC/$pid/ns/mnt") || [[ $link != "mnt:[$ns]" || -z $mounts ]]; then
            uncertain=1; continue
        fi
        root_seen=0
        while IFS= read -r line; do
            read -ra fields <<< "$line"
            id=${fields[2]-}
            separator=-1
            for ((i=6; i+3<${#fields[@]}; i++)); do
                if [[ ${fields[i]} == - ]]; then separator=$i; break; fi
            done
            if [[ ! $id =~ ^[0-9]+:[0-9]+$ ]] || ((separator < 0)); then uncertain=1; continue; fi
            [[ ${fields[4]} == / ]] && root_seen=1
            fs=${fields[separator+1]}
            nvme_id "$id"; rc=$?
            ((rc == 0)) && return 1
            if [[ $fs == btrfs ]]; then
                btrfs_backing; rc=$?
                ((rc == 0)) && return 1
                ((rc == 2)) && uncertain=1
            elif ((rc == 2)); then
                case $fs in
                    proc|sysfs|tmpfs|devtmpfs|devpts|cgroup|cgroup2|pstore|securityfs|debugfs|tracefs|configfs|hugetlbfs|mqueue|bpf|efivarfs|autofs|fusectl|ramfs|rpc_pipefs|binfmt_misc)
                        [[ $id == 0:* ]] || uncertain=1 ;;
                    *) uncertain=1 ;;
                esac
            fi
        done <<< "$mounts"
        ((root_seen)) || uncertain=1
    done <<< "$list"
    ((uncertain)) && return 2
    return 0
}

is_block_node() { [[ -b $1 && ! -L $1 ]]; }

check_consumers() {
    local data src type size used priority id a b rc ret=0 out name holder target
    local -a probes=("$DEV/mtd0" "$DEV/mtd0ro")
    data=$(capture cat "$PROC/swaps") || return 2
    [[ $data == Filename[[:space:]]* ]] || return 2
    if [[ $data != *$'\n'* ]]; then data=; else data=${data#*$'\n'}; fi
    while read -r src type size used priority; do
        [[ -n $src ]] || continue
        # A swapfile path is namespace-relative. Treat it as unproven here.
        if [[ $type != partition ]] || ! id=$(capture stat -Lc '%t:%T' -- "$src") ||
           [[ ! $id =~ ^([a-fA-F0-9]+):([a-fA-F0-9]+)$ ]]; then ret=2; continue; fi
        a=${BASH_REMATCH[1]} b=${BASH_REMATCH[2]}
        nvme_id "$((16#$a)):$((16#$b))"; rc=$?
        ((rc == 0)) && return 1
        ((rc == 2)) && ret=2
    done <<< "$data"
    for target in "${nvme_devices[@]}"; do
        name=${target##*/}
        [[ -d $SYS/class/block/$name/holders &&
           -r $SYS/class/block/$name/holders && -x $SYS/class/block/$name/holders ]] || { ret=2; continue; }
        for holder in "$SYS"/class/block/"$name"/holders/*; do
            [[ -e $holder || -L $holder ]] && return 1
        done
        if is_block_node "$target"; then probes+=("$target"); else ret=2; fi
    done
    for target in "$SYS"/class/nvme/nvme* "$SYS"/class/nvme-generic/ng*; do
        [[ -e $target ]] || continue
        name=${target##*/}
        if [[ -c $DEV/$name && ! -L $DEV/$name ]]; then
            probes+=("$DEV/$name")
        else
            ret=2
        fi
    done
    for target in "${probes[@]}"; do
        [[ -e $target ]] || { ret=2; continue; }
        out=$(timeout 15 fuser -- "$target" 2>&1); rc=$?
        if ((rc == 0)); then return 1; fi
        if ((rc != 1)) || [[ -n $out ]]; then ret=2; fi
    done
    return "$ret"
}

check_isolation() {
    local first again mounts_rc consumers_rc
    if ! have timeout lsblk lsns nsenter stat readlink cat fuser ||
       ! block_inventory || ! first=$(namespace_inventory); then
        report B 'NOT PROVEN' 'Block device, process or mount namespace inventory incomplete.'
        return
    fi
    check_namespaces "$first"; mounts_rc=$?
    check_consumers; consumers_rc=$?
    if ((mounts_rc == 1 || consumers_rc == 1)); then
        report B STOP 'Observed NVMe backing for a mount or swap, a block holder, or an active NVMe/MTD consumer.'
    elif ((mounts_rc != 0 || consumers_rc != 0)) || ! again=$(namespace_inventory) || [[ $first != "$again" ]]; then
        report B 'NOT PROVEN' 'A namespace, backing device or consumer check was inaccessible, ambiguous or changed.'
    else
        report B PASS 'No NVMe use or unexpected NVMe/MTD consumer observed across the enumerated namespaces. This is a point-in-time check.'
    fi
}

# dd verifies the byte count while sha256sum consumes the same read. A 4097th
# sector or an early EOF causes the records counters to differ from 4096+0.
full_nor_hash() {
    local output line hash= records=0
    output=$({ timeout 45 dd if="$DEV/mtd0ro" bs=4096 count=4097 iflag=fullblock status=noxfer 2>&3 |
               sha256sum; } 3>&1) || return 1
    while IFS= read -r line; do
        case $line in
            '4096+0 records in'|'4096+0 records out') records=$((records+1));;
            *)
                [[ $line =~ ^([[:xdigit:]]{64})[[:space:]]+-$ && -z $hash ]] || return 1
                hash=${BASH_REMATCH[1]} ;;
        esac
    done <<< "$output"
    [[ -n $hash && $records == 2 ]] || return 1
    printf '%s\n' "$hash"
}

readonly_nor_node() {
    [[ -c $DEV/mtd0ro && ! -L $DEV/mtd0ro && $(capture stat -c '%t:%T' -- "$DEV/mtd0ro") == 5a:1 ]]
}

check_nor() {
    local list name type size erase dev path first second
    local entry=$SYS/class/mtd/mtd0
    if ! have timeout cat readlink stat dd sha256sum || ! list=$(capture cat "$PROC/mtd"); then
        report C 'NOT PROVEN' 'MTD inventory or required read utilities unavailable.'
    elif [[ ! $list =~ ^dev:[[:space:]]+size[[:space:]]+erasesize[[:space:]]+name$'\n'mtd0:[[:space:]]+01000000[[:space:]]+00001000[[:space:]]+\"spi4\.0\"$ ]]; then
        report C STOP 'Expected one whole 16 MiB spi4.0 NOR with 4096-byte erase sectors.'
    elif ! name=$(capture cat "$entry/name") || ! type=$(capture cat "$entry/type") ||
         ! size=$(capture cat "$entry/size") || ! erase=$(capture cat "$entry/erasesize") ||
         ! dev=$(capture cat "$entry/dev") || ! path=$(capture readlink -f -- "$entry"); then
        report C 'NOT PROVEN' 'NOR sysfs identity could not be collected.'
    elif [[ $name != spi4.0 || $type != nor || $size != 16777216 || $erase != 4096 ||
            $dev != 90:0 || $path != "$mtd_sys" || -e $entry/offset || -L $entry/offset ]]; then
        report C STOP 'NOR geometry, whole-chip topology or identity differs from the reference.'
    elif ! readonly_nor_node; then
        report C 'NOT PROVEN' 'Expected read-only MTD character node unavailable.'
    elif ! first=$(full_nor_hash) || ! second=$(full_nor_hash); then
        report C 'NOT PROVEN' 'A complete 16 MiB read through the read-only node could not be verified.'
    elif ! readonly_nor_node || [[ $(capture readlink -f -- "$entry") != "$mtd_sys" ||
             $(capture cat "$entry/dev") != "$dev" || -e $entry/offset || -L $entry/offset ]]; then
        report C 'NOT PROVEN' 'NOR identity changed or could not be rechecked after the two reads.'
    elif [[ $first != "$second" ]]; then
        report C STOP 'Two complete SPI reads differ.'
    elif [[ ! $spi_digest =~ ^[[:xdigit:]]{64}$ ]]; then
        report C 'NOT PROVEN' 'Two entire reads match. Comparison with the private original needs its valid SHA256.'
    elif [[ $first != "${spi_digest,,}" ]]; then
        report C STOP 'Both complete SPI reads differ from the supplied original digest.'
    else
        report C PASS 'Two complete reads agree with the locally supplied digest. Custody of the original copy is checked separately.'
    fi
}

check_board() {
    local result
    if ! have timeout sha256sum || ! result=$(capture sha256sum "$SYS/firmware/devicetree/base/serial-number"); then
        report D 'NOT PROVEN' 'DT identity unavailable. Independent hardware identity evidence required.'
    elif [[ ! $board_digest =~ ^[[:xdigit:]]{64}$ ]]; then
        report D 'NOT PROVEN' 'DT identity present. No valid private reference or independent hardware identity evidence supplied.'
    elif [[ ${result%% *} != "${board_digest,,}" ]]; then
        report D STOP 'Device Tree identity differs from the supplied private reference.'
    else
        report D 'NOT PROVEN' 'DT identity matches the private reference. Independent hardware source and instance binding still require evidence.'
    fi
}

safe_path() {
    local path=$1 kind=$2 item current=/ meta uid mode extra
    local -a parts
    [[ $path == /* && $path != / && $path != *//* && $path != */ &&
       $path != *$'\n'* && $path != *$'\t'* ]] || return 1
    IFS=/ read -ra parts <<< "${path#/}"
    for item in "" "${parts[@]}"; do
        [[ $item != . && $item != .. ]] || return 1
        if [[ -n $item ]]; then current="${current%/}/$item"; fi
        [[ ! -L $current ]] || return 1
        if [[ $current == "$path" && $kind == file ]]; then
            [[ -f $current ]] || return 1
        else
            [[ -d $current ]] || return 1
        fi
        meta=$(capture stat -c '%u %a' -- "$current") || return 1
        read -r uid mode extra <<< "$meta"
        [[ $uid == 0 && $mode =~ ^[0-7]{3,4}$ && -z $extra ]] || return 1
        (( (8#$mode & 8#022) == 0 )) || return 1
        if [[ $current == "$path" && ( $kind == private || $kind == file ) ]]; then
            (( (8#$mode & 8#077) == 0 )) || return 1
        fi
    done
}

on_expected_sd() {
    local path=$1 where mountpoint info row count=0 total=0 root_dev card id node
    local hex_major hex_minor
    where=$(capture findmnt -rn -T "$path" -o SOURCE,FSTYPE) || return 1
    [[ $where == '/dev/mmcblk1p2 btrfs' || $where == '/dev/mmcblk1p2['*'] btrfs' ]] || return 1
    root_dev=$(capture readlink -f -- "$SYS/class/block/mmcblk1p2/..") || return 1
    card=$(capture cat "$root_dev/device/type") || return 1
    [[ ${root_dev##*/} == mmcblk1 && $card == SD ]] || return 1
    is_block_node "$DEV/mmcblk1p2" || return 1
    read -r id < "$SYS/class/block/mmcblk1p2/dev" || return 1
    node=$(capture stat -c '%t:%T' -- "$DEV/mmcblk1p2") || return 1
    [[ $node =~ ^([a-fA-F0-9]+):([a-fA-F0-9]+)$ ]] || return 1
    hex_major=${BASH_REMATCH[1]} hex_minor=${BASH_REMATCH[2]}
    [[ $id == "$((16#$hex_major)):$((16#$hex_minor))" ]] || return 1
    mountpoint=$(capture findmnt -rn -T "$path" -o TARGET) || return 1
    [[ $mountpoint == /* && -d $mountpoint ]] || return 1
    info=$(capture btrfs filesystem show --mounted --raw "$mountpoint") || return 1
    while IFS= read -r row; do
        if [[ $row =~ ^[[:space:]]*Total[[:space:]]+devices[[:space:]]+([0-9]+) ]]; then
            [[ ${BASH_REMATCH[1]} == 1 ]] || return 1
            total=$((total+1))
        elif [[ $row =~ ^[[:space:]]*devid[[:space:]]+ ]]; then
            [[ $row == *' path /dev/mmcblk1p2' ]] || return 1
            count=$((count+1))
        fi
    done <<< "$info"
    ((count == 1 && total == 1))
}

check_storage() {
    local receipt=$receipt_dir phase
    local parent_state='not checked' snapshot_state='absent or unspecified' journal_state=absent receipt_state=absent
    local unsafe=0 all=1
    if ! have timeout stat readlink cat findmnt btrfs; then
        report E 'NOT PROVEN' 'SD filesystem or path inspection utilities unavailable.'
        return
    fi
    if [[ -z $snapshot_parent || ( ! -e $snapshot_parent && ! -L $snapshot_parent ) ]]; then
        parent_state='absent or unspecified'; all=0
    elif safe_path "$snapshot_parent" directory && on_expected_sd "$snapshot_parent"; then
        parent_state='verified SD'
    else
        parent_state='unsafe or indeterminate'; unsafe=1
    fi
    if [[ -n $snapshot && ( -e $snapshot || -L $snapshot ) ]]; then
        if [[ ${snapshot%/*} == "$snapshot_parent" ]] &&
           safe_path "$snapshot" private && on_expected_sd "$snapshot"; then
            snapshot_state='verified SD'
            for phase in prepared writing verified failed-stop-and-recover; do
                [[ -e $snapshot/$phase.json || -L $snapshot/$phase.json ]] || continue
                if safe_path "$snapshot/$phase.json" file && on_expected_sd "$snapshot/$phase.json"; then
                    [[ $journal_state == absent ]] && journal_state='verified SD'
                else
                    journal_state='unsafe or indeterminate'; unsafe=1
                fi
            done
        else
            snapshot_state='unsafe or indeterminate'; unsafe=1
        fi
    else
        all=0
    fi
    [[ $journal_state != absent ]] || all=0
    if [[ ! -e $receipt && ! -L $receipt ]]; then
        all=0
    elif safe_path "$receipt" private && [[ $(capture stat -c '%a' -- "$receipt") == 700 ]] && on_expected_sd "$receipt"; then
        receipt_state='verified SD'
    else
        receipt_state='unsafe or indeterminate'; unsafe=1
    fi
    local text="Parent: $parent_state. Snapshot: $snapshot_state. Journal: $journal_state. Receipts: $receipt_state. Durability after interruption was not tested."
    if ((unsafe)); then report E 'NOT PROVEN' "$text"
    elif ((all)); then report E PASS "$text"
    else report E 'NOT PROVEN' "$text"; fi
}

check_console() {
    local term groups pgid foreground extra
    if ! have timeout tty ps || ! term=$(capture tty) ||
       ! groups=$(capture ps -o pgid=,tpgid= -p "$$") ||
       ! read -r pgid foreground extra <<< "$groups"; then
        report F 'NOT PROVEN' 'TTY or foreground process-group evidence unavailable.'
    elif [[ ! $term =~ ^/dev/tty[1-9][0-9]*$ || -n ${SSH_CONNECTION-}${SSH_CLIENT-}${SSH_TTY-} ||
            ! $pgid =~ ^[1-9][0-9]*$ || $pgid != "$foreground" || -n $extra ]]; then
        report F STOP 'Expected foreground local Linux VT. SSH, serial and pseudo-terminals do not qualify.'
    else
        report F PASS 'Foreground local Linux virtual terminal observed.'
    fi
}

prompt_private_digests() {
    [[ ${status[F]} == PASS && -r /dev/tty ]] || return 0
    printf 'Private original SPI SHA256 (hidden, Enter to skip):\n'
    IFS= read -rs -t 90 spi_digest < /dev/tty || spi_digest=
    printf 'Private reference SHA256 of raw DT serial property (hidden, Enter to skip):\n'
    IFS= read -rs -t 90 board_digest < /dev/tty || board_digest=
}

summary() {
    local step overall=PASS
    printf '\nStage | Status | Evidence\n'
    for step in A B C D E F G; do
        printf '%s | %s | %s\n' "$step" "${status[$step]}" "${detail[$step]}"
        if [[ ${status[$step]} == STOP ]]; then overall=STOP
        elif [[ ${status[$step]} == 'NOT PROVEN' && $overall != STOP ]]; then overall='NOT PROVEN'; fi
    done
    printf '\nRead-only qualification: %s\nOpen blockers:' "$overall"
    for step in A B C D E F G; do [[ ${status[$step]} == PASS ]] || printf ' %s' "$step"; done
    printf '\nWorkstation: verify pinned Recovery archive and loader, original image size and digest, private permissions and physically separate backup.\n'
    printf 'After a separate cold RAM Recovery boot: repeat the observations and compare them privately. Confirm board identity provenance and journal/receipt durability separately.\n'
    printf 'This report cannot qualify writes, key enrollment or power-loss recovery.\n'
    case $overall in PASS) return 0;; 'NOT PROVEN') return 1;; STOP) return 2;; esac
}

main() {
    # Never trace private terminal input, even when invoked with bash -x.
    set +vx
    while (($#)); do
        case $1 in
            --snapshot-parent|--snapshot)
                if (($# < 2)) || [[ $2 != /* ]]; then printf '%s\n' 'Expected an absolute path for the requested option.'; return 2; fi
                if [[ $1 == --snapshot-parent ]]; then snapshot_parent=$2; else snapshot=$2; fi
                shift 2 ;;
            *) printf '%s\n' 'Usage: opiarch-spi-readonly-qualification.sh [--snapshot-parent ABSOLUTE_PATH] [--snapshot ABSOLUTE_PATH]'; return 2 ;;
        esac
    done
    printf 'OpiArch SPI read-only qualification v1 (sanitized)\n'
    local step
    if ((EUID != 0)); then
        for step in A B C D E F G; do
            report "$step" 'NOT PROVEN' 'Run from an existing root session on the local HDMI Linux VT.'
        done
        summary
        return $?
    fi
    check_console
    prompt_private_digests
    check_recovery
    check_isolation
    check_nor
    check_board
    check_storage
    unset spi_digest board_digest
    report G 'NOT PROVEN' 'Off-board backup must be checked on the workstation. No backup was created on the board.'
    summary
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    set +vx
    export PATH=/usr/sbin:/usr/bin:/sbin:/bin
    main "$@" 2>/dev/null
fi
