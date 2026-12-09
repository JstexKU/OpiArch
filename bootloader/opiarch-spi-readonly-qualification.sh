#!/bin/bash -p
# SPDX-License-Identifier: GPL-3.0-only
# The executable fixes its input roots. Tests source the functions with fixtures.
set -o pipefail
export LC_ALL=C PYTHONDONTWRITEBYTECODE=1
declare -A status detail
declare -A block_by_id nvme_block
declare -a missing nvme_devices
PROC=/proc SYS=/sys DEV=/dev RAM=/run
bundle= manifest_sha= expected_commit= reference_file= reference_error=0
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

backend_state() {
    local output=$1
    if [[ $output =~ \"writes_enabled\"[[:space:]]*:[[:space:]]*true[,[:space:]\}] ||
          $output =~ \"physical_write_qualified\"[[:space:]]*:[[:space:]]*true[,[:space:]\}] ||
          $output =~ \"v2_1_detected\"[[:space:]]*:[[:space:]]*false[,[:space:]\}] ]]; then
        return 2
    fi
    [[ $output =~ \"writes_enabled\"[[:space:]]*:[[:space:]]*false[,[:space:]\}] &&
       $output =~ \"physical_write_qualified\"[[:space:]]*:[[:space:]]*false[,[:space:]\}] &&
       $output =~ \"v2_1_detected\"[[:space:]]*:[[:space:]]*true[,[:space:]\}] ]]
}

manifest_entry() {
    local manifest=$1 wanted=$2 line found=
    while IFS= read -r line; do
        if [[ $line =~ ^([0-9a-f]{64})[[:space:]][[:space:]]([^[:space:]]+)$ &&
              ${BASH_REMATCH[2]} == "$wanted" ]]; then
            [[ -z $found ]] || return 1
            found=${BASH_REMATCH[1]}
        fi
    done <<< "$manifest"
    [[ -n $found ]] || return 1
    printf '%s\n' "$found"
}

temporary_backend() {
    local manifest marker code actual expected
    [[ $manifest_sha =~ ^[0-9a-f]{64}$ && $expected_commit =~ ^[0-9a-f]{40}$ ]] || return 1
    have python3 sha256sum head stat findmnt timeout || return 1
    manifest=$(tmpfs_snapshot "$bundle/SHA256SUMS" 65536) || return 1
    actual=$(printf %s "${manifest%.}" | capture sha256sum) || return 1
    [[ ${actual%% *} == "$manifest_sha" ]] || return 1
    marker=$(tmpfs_snapshot "$bundle/git-commit.txt" 41) || return 1
    expected=$(manifest_entry "${manifest%.}" git-commit.txt) || return 1
    actual=$(printf %s "${marker%.}" | capture sha256sum) || return 1
    [[ ${actual%% *} == "$expected" && $marker == "$expected_commit"$'\n.' ]] || return 1
    code=$(tmpfs_snapshot "$bundle/bootloader/opiarch-boot.py" 262144) || return 1
    expected=$(manifest_entry "${manifest%.}" bootloader/opiarch-boot.py) || return 1
    actual=$(printf %s "${code%.}" | capture sha256sum) || return 1
    [[ ${actual%% *} == "$expected" ]] || return 1
    # Feed the exact verified bytes to the system Python, with stdlib only.
    printf %s "${code%.}" | capture python3 -I -S -B - status
}

check_recovery() {
    local model compatible version root boot output installed=1 temporary=1
    if ! have timeout tr findmnt ||
       ! model=$(dt_value model) || ! compatible=$(tr '\000' '\n' < "$SYS/firmware/devicetree/base/compatible") ||
       ! version=$(dt_value chosen/u-boot,version) ||
       ! root=$(capture findmnt -rn -o SOURCE,FSTYPE --mountpoint /) ||
       ! boot=$(capture findmnt -rn -o SOURCE,FSTYPE --mountpoint /boot) ||
       [[ -z $root || -z $boot || -z $version ]]; then
        report A 'NOT PROVEN' 'Recovery identity or mounts could not be collected.'
        return
    fi
    if [[ ${model,,} != *"orange pi 3b"* || ${model,,} != *"v2.1"* ||
         $'\n'$compatible$'\n' != *$'\nxunlong,orangepi-3b-v2.1\n'* ||
         $'\n'$compatible$'\n' != *$'\nrockchip,rk3566\n'* ||
         $version != "$recovery_version" || $root != '/dev/mmcblk1p2[/@] btrfs' ||
         $boot != '/dev/mmcblk1p1 vfat' ]]; then
        report A STOP 'Board, Recovery runtime marker or SD root/boot differs from the expected setup.'
        return
    fi
    if have opiarch-boot && output=$(capture opiarch-boot status); then
        backend_state "$output"; installed=$?
    fi
    case $installed in
        0) report A.installed PASS 'Installed backend reported both write gates closed.' ;;
        1) report A.installed 'NOT PROVEN' 'Installed backend unavailable or lacks the required board or write-gate fields.' ;;
        2) report A.installed STOP 'Installed backend reported an open write gate or an unexpected board.' ;;
    esac
    if [[ -n $bundle ]]; then
        if output=$(temporary_backend); then backend_state "$output"; temporary=$?; fi
        case $temporary in
            0) report A.temporary PASS 'Pinned temporary backend reported both write gates closed.' ;;
            1) report A.temporary 'NOT PROVEN' 'Temporary backend provenance, tmpfs permissions, dependencies or status could not be verified.' ;;
            2) report A.temporary STOP 'Temporary backend reported an open write gate or an unexpected board.' ;;
        esac
    fi
    if ((installed == 2 || temporary == 2)); then
        report A STOP 'A backend reported a disqualifying state.'
    elif [[ -n $bundle ]] && ((temporary != 0)); then
        report A 'NOT PROVEN' 'Requested temporary backend verification did not pass.'
    elif ((installed == 0 || temporary == 0)); then
        report A PASS 'Board, Recovery marker, SD mounts and closed gates observed. The marker is not cryptographic attestation.'
    else
        report A 'NOT PROVEN' 'Recovery mounts and marker match. No backend proved both write gates closed.'
    fi
}

block_inventory() {
    local inventory id name type transport extra k slave parent
    inventory=$(capture lsblk -nr -o MAJ:MIN,KNAME,TYPE,TRAN) || return $?
    [[ -n $inventory ]] || return 1
    block_generation=$inventory
    block_by_id=() nvme_block=() nvme_devices=()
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
        block_generation+=$'\n'"$id:$k"
        for slave in "$k"/slaves/*; do
            [[ -e $slave ]] || continue
            block_generation+=$'\n'"$slave"
        done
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

process_starttime() {
    local pid=$1 data
    local -a fields
    data=$(capture cat "$PROC/$pid/stat") || return $?
    [[ $data == "$pid ("*") "* ]] || return 1
    # comm can contain spaces and parentheses. The fields after its last
    # closing delimiter start at field 3, making starttime (22) index 19.
    read -ra fields <<< "${data##*) }"
    [[ ${fields[19]-} =~ ^[0-9]+$ ]] || return 1
    printf '%s\n' "${fields[19]}"
}

process_root_view() (
    local pid=$1 fd owner=$BASHPID root_id field value
    exec {fd}< "$PROC/$pid/root" || return 1
    root_id=$(capture stat -Lc '%d:%i' -- "/proc/$owner/fd/$fd") || return $?
    [[ $root_id =~ ^[0-9]+:[0-9]+$ ]] || return 1
    while read -r field value; do
        if [[ $field == mnt_id: && $value =~ ^[1-9][0-9]*$ ]]; then
            printf '%s:%s\n' "$root_id" "$value"
            return 0
        fi
    done < "/proc/$owner/fdinfo/$fd"
    return 1
)

process_view() {
    local ns=$1 pid=$2 before after link root
    before=$(process_starttime "$pid") || return $?
    link=$(capture readlink -- "$PROC/$pid/ns/mnt") || return $?
    [[ $link == "mnt:[$ns]" ]] || return 1
    root=$(process_root_view "$pid") || return $?
    after=$(process_starttime "$pid") || return $?
    link=$(capture readlink -- "$PROC/$pid/ns/mnt") || return $?
    [[ $before == "$after" && $link == "mnt:[$ns]" ]] || return 1
    printf '%s %s\n' "$before" "$root"
}

mountinfo_snapshot() {
    local pid=$1
    # Preserve the last newline and detect overlong or partial reads. The
    # observer reads the target's proc file without executing in its root.
    capture head -c 4194305 -- "$PROC/$pid/mountinfo" && printf .
}

namespace_inventory() {
    local list ns pid extra link proc num view
    local -A seen=()
    local -a rows=()
    list=$(capture lsns -nr -t mnt -o NS,PID) || return $?
    [[ -n $list ]] || return 1
    while read -r ns pid extra; do
        [[ $ns =~ ^[1-9][0-9]*$ && $pid =~ ^[1-9][0-9]*$ && -z $extra && -z ${seen[$ns]+x} ]] || return 1
        view=$(process_view "$ns" "$pid") || return $?
        seen[$ns]=$pid
        rows+=("$ns $pid $view")
    done <<< "$list"
    # Cross-check all visible live processes, including privileges that could
    # prevent lsns from reporting their namespace.
    for proc in "$PROC"/[0-9]*; do
        [[ -d $proc ]] || continue
        link=$(capture readlink -- "$proc/ns/mnt") || return $?
        [[ $link =~ ^mnt:\[([1-9][0-9]*)\]$ ]] || return 1
        num=${BASH_REMATCH[1]}
        [[ -n ${seen[$num]+x} ]] || return 1
    done
    printf '%s\n' "${rows[@]}"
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

failure_reason() {
    case $1 in
        124|137) printf 'timeout or forced termination (exit %s)' "$1" ;;
        126|127) printf 'tool could not run (exit %s)' "$1" ;;
        *) printf 'inaccessible, changed or unexpected result (exit %s)' "$1" ;;
    esac
}

check_namespaces() {
    local list=$1 ns pid start root view mounts again line id fs rc separator i root_seen proc link
    local access_errors=0 access_reason= backing_unknown=0 backing_nvme=0 btrfs_seen=0
    local -a fields
    local -A roots=()
    while read -r ns pid start root; do
        roots[$ns]=$root
        view=$(process_view "$ns" "$pid"); rc=$?
        if ((rc != 0)) || [[ $view != "$start $root" ]]; then
            access_errors=$((access_errors+1)); access_reason="PID, root or namespace changed before read: $(failure_reason "$rc")"; continue
        fi
        mounts=$(mountinfo_snapshot "$pid"); rc=$?
        if ((rc != 0)); then
            access_errors=$((access_errors+1)); access_reason=$(failure_reason "$rc"); continue
        fi
        again=$(mountinfo_snapshot "$pid"); rc=$?
        if ((rc != 0)) || [[ $again != "$mounts" ]]; then
            access_errors=$((access_errors+1)); access_reason="mountinfo changed or could not be reread: $(failure_reason "$rc")"; continue
        fi
        view=$(process_view "$ns" "$pid"); rc=$?
        if ((rc != 0)) || [[ $view != "$start $root" ]]; then
            access_errors=$((access_errors+1)); access_reason="PID, root or namespace changed after read: $(failure_reason "$rc")"; continue
        fi
        if [[ $mounts != *$'\n.' || $mounts == $'\n.' ]] || (("${#mounts}" > 4194305)); then
            access_errors=$((access_errors+1)); access_reason='mountinfo was empty, incomplete or exceeded the read limit'; continue
        fi
        mounts=${mounts%$'\n.'}
        root_seen=0
        while IFS= read -r line; do
            read -ra fields <<< "$line"
            id=${fields[2]-}
            separator=-1
            for ((i=6; i+3<${#fields[@]}; i++)); do
                if [[ ${fields[i]} == - ]]; then separator=$i; break; fi
            done
            if [[ ! $id =~ ^[0-9]+:[0-9]+$ || ! ${fields[0]-} =~ ^[1-9][0-9]*$ ||
                  ! ${fields[1]-} =~ ^[0-9]+$ || ${fields[3]-} != /* || ${fields[4]-} != /* ]] ||
               ((separator < 0 || separator+4 != ${#fields[@]})); then
                backing_unknown=1
                access_errors=$((access_errors+1)); access_reason='malformed mountinfo record'; continue
            fi
            [[ ${fields[4]} == / && ${fields[0]} == "${root##*:}" ]] && root_seen=1
            fs=${fields[separator+1]}
            nvme_id "$id"; rc=$?
            ((rc == 0)) && backing_nvme=1
            if [[ $fs == btrfs ]]; then
                btrfs_seen=1
            elif ((rc == 2)); then
                case $fs in
                    proc|sysfs|tmpfs|devtmpfs|devpts|cgroup|cgroup2|pstore|securityfs|debugfs|tracefs|configfs|hugetlbfs|mqueue|bpf|efivarfs|autofs|fusectl|ramfs|rpc_pipefs|binfmt_misc)
                        [[ $id == 0:* ]] || backing_unknown=1 ;;
                    *) backing_unknown=1 ;;
                esac
            fi
        done <<< "$mounts"
        if ((!root_seen)); then
            backing_unknown=1
            access_errors=$((access_errors+1)); access_reason='root mount record did not match the observed process root'
        fi
    done <<< "$list"
    # mountinfo is filtered to the target process root. A representative
    # cannot prove coverage for a different root in the same namespace.
    for proc in "$PROC"/[0-9]*; do
        [[ -d $proc ]] || continue
        pid=${proc##*/}
        if ! link=$(capture readlink -- "$proc/ns/mnt") || [[ ! $link =~ ^mnt:\[([1-9][0-9]*)\]$ ]]; then
            access_errors=$((access_errors+1)); access_reason='visible process namespace could not be rechecked'; continue
        fi
        ns=${BASH_REMATCH[1]}
        if ! view=$(process_view "$ns" "$pid") || [[ ${view##* } != "${roots[$ns]-}" ]]; then
            access_errors=$((access_errors+1)); access_reason='a visible process has a different or unverified root view'
        fi
    done
    if ((access_errors)); then
        report B.access 'NOT PROVEN' "$access_errors namespace reads unverified. Last issue: $access_reason."
    else
        report B.access PASS 'Stable rooted mountinfo read for all enumerated namespaces.'
    fi
    if ((backing_nvme)); then report B.mounts STOP 'NVMe-backed mount observed, including mapped or bound devices.'
    elif ((backing_unknown || access_errors)); then report B.mounts 'NOT PROVEN' 'Unresolved mount backing or incomplete namespace coverage.'
    else report B.mounts PASS 'Visible mount device numbers resolved without NVMe backing.'; fi

    if ((btrfs_seen)); then
        btrfs_backing; rc=$?
        case $rc in
            0) report B.btrfs STOP 'An observed Btrfs filesystem has an NVMe-backed member.' ;;
            1)
                if ((access_errors || backing_unknown)); then report B.btrfs 'NOT PROVEN' 'Observed members resolved, but mount coverage is incomplete.'
                else report B.btrfs PASS 'Observed Btrfs members resolved without NVMe backing.'; fi ;;
            *) report B.btrfs 'NOT PROVEN' 'Btrfs member inventory missing, unreadable or unresolved.' ;;
        esac
    elif ((access_errors || backing_unknown)); then
        report B.btrfs 'NOT PROVEN' 'Btrfs mount coverage incomplete.'
    else
        report B.btrfs PASS 'No Btrfs mounts observed.'
    fi
}

check_swap() {
    local data src type size used priority id a b rc uncertain=0
    data=$(capture cat "$PROC/swaps"); rc=$?
    if ((rc != 0)) || [[ $data != Filename[[:space:]]* ]]; then
        report B.swap 'NOT PROVEN' "Swap inventory unavailable: $(failure_reason "$rc")."
        return
    fi
    if [[ $data != *$'\n'* ]]; then data=; else data=${data#*$'\n'}; fi
    while read -r src type size used priority; do
        [[ -n $src ]] || continue
        if [[ $type != partition ]] || ! id=$(capture stat -Lc '%t:%T' -- "$src") ||
           [[ ! $id =~ ^([a-fA-F0-9]+):([a-fA-F0-9]+)$ ]]; then uncertain=1; continue; fi
        a=${BASH_REMATCH[1]} b=${BASH_REMATCH[2]}
        nvme_id "$((16#$a)):$((16#$b))"; rc=$?
        if ((rc == 0)); then report B.swap STOP 'NVMe-backed swap observed.'; return; fi
        ((rc == 2)) && uncertain=1
    done <<< "$data"
    if ((uncertain)); then report B.swap 'NOT PROVEN' 'Swapfile backing or swap block identity could not be resolved.'
    else report B.swap PASS 'No NVMe-backed swap observed. Resolved non-NVMe devices such as zram are permitted.'; fi
}

is_block_node() { [[ -b $1 && ! -L $1 ]]; }

check_holders() {
    local target name holder uncertain=0
    for target in "${nvme_devices[@]}"; do
        name=${target##*/}
        [[ -d $SYS/class/block/$name/holders &&
           -r $SYS/class/block/$name/holders && -x $SYS/class/block/$name/holders ]] || { uncertain=1; continue; }
        for holder in "$SYS"/class/block/"$name"/holders/*; do
            if [[ -e $holder || -L $holder ]]; then
                report B.holders STOP 'An NVMe-backed block device has a holder.'
                return
            fi
        done
    done
    if ((uncertain)); then report B.holders 'NOT PROVEN' 'One or more block holder directories could not be read.'
    else report B.holders PASS 'No holders observed for enumerated NVMe-backed block devices.'; fi
}

expected_device_node() {
    local kind=$1 target=$2 name=${2##*/} sys_id reported major minor
    [[ $target == "$DEV/$name" && $name =~ ^[A-Za-z0-9._!+-]+$ ]] || return 1
    case $kind in
        block)
            [[ -n ${nvme_block[$name]+x} ]] && is_block_node "$target" || return 1
            read -r sys_id < "$SYS/class/block/$name/dev" || return 1
            [[ $sys_id =~ ^[0-9]+:[0-9]+$ && ${block_by_id[$sys_id]-} == "$name" ]] || return 1 ;;
        controller)
            [[ $name =~ ^nvme[0-9]+$ ]] && is_character_node "$target" || return 1
            read -r sys_id < "$SYS/class/nvme/$name/dev" || return 1 ;;
        generic)
            [[ $name =~ ^ng[0-9]+n[0-9]+$ ]] && is_character_node "$target" || return 1
            read -r sys_id < "$SYS/class/nvme-generic/$name/dev" || return 1 ;;
        mtd)
            [[ $name == mtd0 || $name == mtd0ro ]] || return 1
            is_character_node "$target" || return 1
            read -r sys_id < "$SYS/class/mtd/mtd0/dev" || return 1
            [[ $sys_id == 90:0 ]] || return 1
            [[ $name != mtd0ro ]] || sys_id=90:1 ;;
        *) return 1 ;;
    esac
    reported=$(capture stat -c '%t:%T' -- "$target") || return 1
    [[ $reported =~ ^([a-fA-F0-9]{1,8}):([a-fA-F0-9]{1,8})$ ]] || return 1
    major=${BASH_REMATCH[1]} minor=${BASH_REMATCH[2]}
    [[ $sys_id == "$((16#$major)):$((16#$minor))" ]]
}

check_consumers() {
    local step=$1 kind=$2 target rc out issue=
    shift 2
    for target; do
        if ! expected_device_node "$kind" "$target"; then
            issue='Expected device path, type or major/minor could not be verified.'
            continue
        fi
        out=$(timeout 15 fuser "$target" 2>&1); rc=$?
        if ((rc == 0)); then report "$step" STOP 'An active device consumer was observed.'; return; fi
        if ((rc != 1)) || [[ -n $out ]]; then issue="fuser: $(failure_reason "$rc")."
        elif ! expected_device_node "$kind" "$target"; then issue='Device identity changed after the consumer check.'; fi
    done
    if [[ -n $issue ]]; then report "$step" 'NOT PROVEN' "$issue"
    else report "$step" PASS 'No consumer reported for enumerated nodes. This is not proof of exclusive access.'; fi
}

is_character_node() { [[ -c $1 && ! -L $1 ]]; }

check_controller_nodes() {
    local target
    local -a controllers=() generic=()
    for target in "$SYS"/class/nvme/nvme*; do
        [[ -e $target || -L $target ]] && controllers+=("$DEV/${target##*/}")
    done
    for target in "$SYS"/class/nvme-generic/ng*; do
        [[ -e $target || -L $target ]] && generic+=("$DEV/${target##*/}")
    done
    if ((${#nvme_devices[@]} && ! ${#controllers[@]})); then
        report B.controllers 'NOT PROVEN' 'NVMe block devices exist but no controller was enumerated.'
    else
        check_consumers B.controllers controller "${controllers[@]}"
    fi
    if ((${#generic[@]})); then check_consumers B.generic generic "${generic[@]}"
    elif ((${#nvme_devices[@]})) && [[ ! -r $SYS/class/nvme-generic || ! -x $SYS/class/nvme-generic ]]; then
        report B.generic 'NOT PROVEN' 'NVMe generic class unavailable for inspection.'
    else report B.generic PASS 'No NVMe generic class entries observed.'; fi
}

check_isolation() {
    local first again first_blocks rc step overall=PASS
    local -a stages=(inventory namespaces access mounts btrfs swap holders block controllers generic mtd repeat)
    if ! have timeout lsblk lsns stat readlink cat head fuser; then
        report B.inventory 'NOT PROVEN' 'One or more required inventory or consumer utilities are missing.'
    else
        block_inventory; rc=$?
        if ((rc != 0)); then
            report B.inventory 'NOT PROVEN' "Block inventory or sysfs ancestry incomplete: $(failure_reason "$rc")."
        else
            report B.inventory PASS 'lsblk devices cross-checked against sysfs; block dependencies resolved.'
            first=$(namespace_inventory); rc=$?
            if ((rc != 0)); then
                report B.namespaces 'NOT PROVEN' "Namespace enumeration failed: $(failure_reason "$rc")."
            else
                report B.namespaces PASS 'lsns and visible process namespace links agree.'
                check_namespaces "$first"

            fi
            check_swap
            check_holders
            check_consumers B.block block "${nvme_devices[@]}"
            check_controller_nodes
            check_consumers B.mtd mtd "$DEV/mtd0" "$DEV/mtd0ro"
            if [[ ${status[B.namespaces]} == PASS ]]; then
                first_blocks=$block_generation
                again=$(namespace_inventory); rc=$?
                if ((rc != 0)); then report B.repeat 'NOT PROVEN' "Repeat namespace enumeration failed: $(failure_reason "$rc")."
                elif [[ $first != "$again" ]]; then report B.repeat 'NOT PROVEN' 'Namespace or representative PID, start time or root changed between observations.'
                elif ! block_inventory || [[ $first_blocks != "$block_generation" ]]; then
                    report B.repeat 'NOT PROVEN' 'Block device inventory or dependencies changed or could not be rechecked.'
                else report B.repeat PASS 'Namespace and block device inventories stable across the observations.'; fi
            fi
        fi
    fi
    for step in "${stages[@]}"; do
        if [[ -z ${status[B.$step]+x} ]]; then report "B.$step" 'NOT PROVEN' 'Required preceding inventory did not pass.'; fi
        if [[ ${status[B.$step]} == STOP ]]; then overall=STOP
        elif [[ ${status[B.$step]} == 'NOT PROVEN' && $overall != STOP ]]; then overall='NOT PROVEN'; fi
    done
    case $overall in
        STOP) report B STOP 'Disqualifying isolation observation. See the B subchecks.' ;;
        PASS) report B PASS 'No unexpected consumers observed in the checks above. Point-in-time evidence only.' ;;
        *) report B 'NOT PROVEN' 'Isolation evidence is incomplete. See the B subchecks.' ;;
    esac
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
    elif ((reference_error)); then
        report C 'NOT PROVEN' 'Reference file rejected. Check tmpfs location, owner, permissions, format and file stability.'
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

# Retain a sentinel so command substitution cannot strip final newlines.
# Root-owned non-writable ancestors exclude replacement by unprivileged users.
tmpfs_snapshot() (
    local path=$1 limit=$2 state linked data actual size device fd
    [[ $path == "$RAM/"* ]] && safe_path "$path" file || return 1
    [[ $(capture findmnt -rn -T "$path" -o FSTYPE,TARGET) == "tmpfs $RAM" ]] || return 1
    state=$(capture stat -c '%d:%i:%s:%f:%u:%h:%y:%z' -- "$path") || return 1
    IFS=: read -r device actual size _ <<< "$state"
    [[ $size =~ ^[0-9]+$ ]] && ((size > 0 && size <= limit)) || return 1
    exec {fd}< "$path" || return 1
    linked="/proc/$BASHPID/fd/$fd"
    [[ $(capture stat -Lc '%d:%i:%s:%f:%u:%h:%y:%z' -- "$linked") == "$state" ]] || return 1
    [[ $(capture stat -Lc '%h' -- "$linked") == 1 ]] || return 1
    data=$(capture head -c "$((limit+1))" <&"$fd" && printf .) || return 1
    (("${#data}" == size+1)) || return 1
    [[ $(capture stat -Lc '%d:%i:%s:%f:%u:%h:%y:%z' -- "$linked") == "$state" &&
       $(capture stat -c '%d:%i:%s:%f:%u:%h:%y:%z' -- "$path") == "$state" ]] || return 1
    printf %s "$data"
)

load_reference() {
    local input
    input=$(tmpfs_snapshot "$reference_file" 65) || return 1
    input=${input%.}
    input=${input%$'\n'}
    [[ $input =~ ^[[:xdigit:]]{64}$ ]] || return 1
    spi_digest=${input,,}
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
    if [[ -z $reference_file ]]; then
        printf 'Private original SPI SHA256 (hidden, Enter to skip):\n'
        IFS= read -rs -t 90 spi_digest < /dev/tty || spi_digest=
    fi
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
            --snapshot-parent|--snapshot|--bundle|--reference-file)
                if (($# < 2)) || [[ $2 != /* ]]; then printf '%s\n' 'Expected an absolute path for the requested option.'; return 2; fi
                case $1 in
                    --snapshot-parent) snapshot_parent=$2 ;;
                    --snapshot) snapshot=$2 ;;
                    --bundle) bundle=$2 ;;
                    --reference-file) reference_file=$2 ;;
                esac
                shift 2 ;;
            --manifest-sha256|--commit)
                if (($# < 2)); then printf '%s\n' 'Expected a public artifact identifier.'; return 2; fi
                if [[ $1 == --manifest-sha256 ]]; then manifest_sha=$2; else expected_commit=$2; fi
                shift 2 ;;
            *) printf '%s\n' 'Usage: opiarch-spi-readonly-qualification.sh [--snapshot-parent ABSOLUTE_PATH] [--snapshot ABSOLUTE_PATH] [--reference-file ABSOLUTE_PATH] [--bundle ABSOLUTE_PATH --manifest-sha256 PUBLIC_HASH --commit SHA]'; return 2 ;;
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
    if [[ -n $reference_file ]] && ! load_reference; then reference_error=1; fi
    check_nor
    unset spi_digest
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
