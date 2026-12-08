#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Run real loopback SSH sessions inside a disposable Base container."""
import errno
import os
from pathlib import Path
import pty
import re
import select
import signal
import subprocess
import time

PORT = 2222
STATE = Path("/var/lib/opiarch")
ADMIN = "opiarchtest"
PASSWORD = "TestOnly-Admin-3981"
KNOWN = Path("/tmp/opiarch-test-known-hosts")
SSH = ["ssh", "-p", str(PORT), "-o", "StrictHostKeyChecking=yes",
       "-o", f"UserKnownHostsFile={KNOWN}", "-o", "PreferredAuthentications=password",
       "-o", "PubkeyAuthentication=no", "-o", "NumberOfPasswordPrompts=1",
       "-o", "ConnectTimeout=5", "-o", "LogLevel=ERROR"]


def run(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


def terminal_text(output):
    """Remove OSC (BEL/ST terminated) and CSI controls, not command output."""
    output = re.sub(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)", "", output)
    output = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", output)
    return output.replace("\r\n", "\n")


def root_uid_reported(output):
    return any(line == "0" for line in terminal_text(output).splitlines())


def test_terminal_parser():
    # Reproduce the exact failure shape from CI 48093571649: systemd's
    # OSC 3008 session start/end sequences wrap sudo's actual UID output.
    wrapped = "\x1b]3008;start=abc;targetuser=root;type=session\x1b\\0\r\n\x1b]3008;end=abc\x1b\\"
    assert root_uid_reported(wrapped)
    assert root_uid_reported("\x1b]3008;start=abc\x07\x1b[32m0\x1b[0m\r\n")
    assert not root_uid_reported("\x1b]3008;start=0\x1b\\1000\r\n")
    assert not root_uid_reported("sudo: password required\r\n")
    assert not root_uid_reported("1000\r\n")
    print("PASS: terminal parser handles OSC-wrapped UID without accepting non-root output", flush=True)


def session(args, prompts=(), timeout=45):
    """Match prompts in sequence through a local PTY; never echo test passwords."""
    pid, fd = pty.fork()
    if pid == 0:
        os.environ.update(LC_ALL="C", TERM="xterm")
        os.execvp(args[0], args)
    output = bytearray()
    position = 0
    prompts = list(prompts)
    deadline = time.monotonic() + timeout
    status = None
    try:
        while time.monotonic() < deadline:
            ready, _, _ = select.select([fd], [], [], 0.2)
            if ready:
                try:
                    chunk = os.read(fd, 65536)
                except OSError as exc:
                    if exc.errno != errno.EIO:
                        raise
                    break
                if not chunk:
                    break
                output.extend(chunk)
                if prompts:
                    pattern, answer = prompts[0]
                    match = re.search(pattern, output[position:], re.I)
                    if match:
                        position += match.end()
                        prompts.pop(0)
                        os.write(fd, answer.encode() + b"\n")
            if len(output) > 1024 * 1024:
                raise RuntimeError("excessive terminal output")
        else:
            raise TimeoutError("SSH session timed out")
        _, status = os.waitpid(pid, 0)
        cleaned = output.decode(errors="replace").replace(PASSWORD, "[redacted]").replace("opiarch\n", "[redacted]\n")
        if prompts:
            raise AssertionError(f"missing expected prompt {prompts[0][0]!r}: {cleaned}")
        return os.waitstatus_to_exitcode(status), cleaned
    finally:
        os.close(fd)
        if status is None:
            try:
                os.kill(pid, signal.SIGKILL)
                os.waitpid(pid, 0)
            except ProcessLookupError:
                pass


def ssh(user, *args, prompts=(), mode="-T"):
    return session([*SSH, mode, f"{user}@127.0.0.1", *args], prompts)


def expect_failure(result, label):
    code, output = result
    assert code != 0, f"{label} unexpectedly allowed"
    assert "BYPASS_MARKER" not in output, f"{label}: command executed"
    print("PASS:", label, flush=True)


def ready():
    import socket
    for _ in range(50):
        try:
            with socket.create_connection(("127.0.0.1", PORT), timeout=0.2):
                return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("sshd did not listen")


def main():
    test_terminal_parser()
    assert Path("/.dockerenv").exists()
    assert os.geteuid() == 0
    assert not (STATE / "admin-ready").exists()
    assert not Path("/boot/opiarch-bootstrap.allow-shared").exists()
    assert not Path("/boot/opiarch-bootstrap.hash").exists()
    assert not list(Path("/etc/ssh").glob("ssh_host_*_key"))
    assert not Path("/etc/machine-id").read_text().strip()
    run("opiarch-firstboot", "prepare")
    assert "PermitRootLogin no" in Path("/etc/ssh/sshd_config").read_text()
    assert not (STATE / "bootstrap-attempted").exists()
    hostkey = Path("/etc/ssh/ssh_host_ed25519_key.pub").read_text().split()
    KNOWN.write_text(f"[127.0.0.1]:{PORT} {hostkey[0]} {hostkey[1]}\n")
    Path("/run/sshd").mkdir(exist_ok=True)
    # No systemd PID1 here; explicitly exercise the real sshd binary and
    # reload it with SIGHUP after config changes. Physical service wiring
    # and getty remain a separate boot acceptance.
    with open("/tmp/opiarch-sshd-test.log", "w") as log:
        daemon = subprocess.Popen(["/usr/bin/sshd", "-D", "-e", "-p", str(PORT),
                                   "-o", "ListenAddress=127.0.0.1",
                                   "-o", "PidFile=/run/opiarch-test-sshd.pid"],
                                  stderr=log)
        try:
            ready()
            expect_failure(ssh("root", "printf BYPASS_MARKER", prompts=[(rb"password:", "opiarch")]),
                           "unprovisioned root denied")
            Path("/boot/opiarch-bootstrap.allow-shared").write_text("I ACCEPT TRUSTED LAN ONLY\n")
            run("opiarch-firstboot", "prepare")
            assert not Path("/boot/opiarch-bootstrap.allow-shared").exists()
            daemon.send_signal(signal.SIGHUP)
            time.sleep(1)
            ready()
            auth = [(rb"password:", "opiarch")]
            expect_failure(ssh("root", "printf BYPASS_MARKER", prompts=auth),
                           "root noninteractive command denied")
            expect_failure(ssh("root", "printf BYPASS_MARKER", prompts=auth, mode="-tt"),
                           "root PTY command denied")
            expect_failure(session([*SSH, "-T", "-s", "root@127.0.0.1", "sftp"], auth),
                           "root SFTP denied")
            expect_failure(session([*SSH, "-W", f"127.0.0.1:{PORT}", "root@127.0.0.1"], auth),
                           "root direct TCP forwarding denied")
            # Interrupted setup: persist the selected username then terminate.
            code, output = ssh("root", mode="-tt", prompts=[
                *auth, (rb"Administrator username:", ADMIN),
                (rb"New administrator password", "\x03")])
            assert code != 0
            assert (STATE / "pending-admin").read_text().strip() == ADMIN
            assert not (STATE / "admin-ready").exists()
            print("PASS: interrupted setup persists pending account", flush=True)
            code, output = ssh("root", mode="-tt", prompts=[
                *auth, (rb"New administrator password", PASSWORD),
                (rb"Confirm password:", PASSWORD)])
            assert code == 0, output
            assert "Administrator opiarchtest created" in output, output
            assert (STATE / "admin-ready").read_text().strip() == ADMIN
            assert "PermitRootLogin no" in Path("/etc/ssh/sshd_config").read_text()
            daemon.send_signal(signal.SIGHUP)
            time.sleep(1)
            ready()
            code, output = ssh(ADMIN, "id -un", prompts=[(rb"password:", PASSWORD)])
            assert code == 0 and ADMIN in output, output
            code, output = ssh(ADMIN, "sudo -k -n /usr/bin/id -u",
                               prompts=[(rb"password:", PASSWORD)])
            assert code != 0 and not root_uid_reported(output), (code, terminal_text(output))
            print("PASS: sudo without authentication denied", flush=True)
            code, output = ssh(ADMIN, "sudo -k /usr/bin/id -u", mode="-tt", prompts=[
                (rb"password:", PASSWORD), (rb"\[sudo\] password for .*:", PASSWORD)])
            assert code == 0 and root_uid_reported(output), (code, terminal_text(output))
            print("PASS: real administrator SSH login and password-protected sudo", flush=True)
            expect_failure(ssh("root", "printf BYPASS_MARKER", prompts=auth),
                           "old root password denied after creation")
            run("opiarch-firstboot", "prepare")
            assert Path("/etc/shadow").read_text().splitlines()[0].startswith("root:!")
            assert Path("/etc/ssh/ssh_host_ed25519_key.pub").read_text().split()[:2] == hostkey[:2]
            assert "PermitRootLogin no" in Path("/etc/ssh/sshd_config").read_text()
            print("PASS: repeat preparation does not regenerate host key or rearm root", flush=True)
        finally:
            daemon.terminate()
            daemon.wait(timeout=10)
    print("OPI-005 real loopback SSH acceptance PASS (systemd/physical boot not tested)")


if __name__ == "__main__":
    main()
