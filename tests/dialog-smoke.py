#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Exercise real dialog with the frontend's stdin/tty stderr + captured stdout."""
import fcntl
import os
import pty
import select
import struct
import subprocess
import termios
import time

master, slave = pty.openpty()
fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
proc = subprocess.Popen(
    ["/usr/bin/dialog", "--stdout", "--clear", "--no-collapse",
     "--backtitle", "OpiArch Setup", "--ok-label", "Next", "--cancel-label", "Back",
     "--default-item", "1", "--menu", "Choose", "0", "0", "4", "0", "CLI", "1", "Phosh"],
    stdin=slave, stderr=slave, stdout=subprocess.PIPE,
    env={**os.environ, "TERM": "xterm", "LC_ALL": "C.UTF-8"})
try:
    output = b""
    deadline = time.monotonic() + 8
    while b"Phosh" not in output and time.monotonic() < deadline:
        if select.select([master], [], [], 0.2)[0]:
            output += os.read(master, 8192)
        if proc.poll() is not None:
            break
    assert b"Phosh" in output, "menu did not appear on the terminal"
    os.write(master, b"\r")
    result, _ = proc.communicate(timeout=8)
    assert proc.returncode == 0 and result == b"1", (proc.returncode, result)
    print("PASS: real dialog menu, terminal display and captured selection")
finally:
    if proc.poll() is None:
        proc.kill()
        proc.wait()
    os.close(slave)
    os.close(master)
