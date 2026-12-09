#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Real dialog smoke for Linux VT terminfo and xterm PTY; not a framebuffer test."""
import fcntl
import importlib.util
import os
from pathlib import Path
import pty
import select
import struct
import subprocess
import termios
import time

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("setup_tui", ROOT / "desktop/setup-tui.py")
frontend = importlib.util.module_from_spec(spec)
spec.loader.exec_module(frontend)


def exercise(term, cols, rows):
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
    proc = subprocess.Popen(
        ["/usr/bin/dialog", "--stdout", "--clear", "--no-collapse", "--ascii-lines", "--no-shadow",
         "--backtitle", "OpiArch Setup", "--ok-label", "Next", "--cancel-label", "Back",
         *frontend.sized_args(["--default-item", "2", "--menu", "Выбор", "0", "0", "12",
                              "1", "CLI", "2", "Phosh"], (cols, rows))],
        stdin=slave, stderr=slave, stdout=subprocess.PIPE,
        env={**os.environ, "TERM": frontend.compatible_term(term), "LC_ALL": "C.UTF-8",
             "NCURSES_NO_UTF8_ACS": "1", "DIALOGRC": str(ROOT / "desktop/dialogrc")})
    try:
        output = b""
        deadline = time.monotonic() + 8
        while b"Phosh" not in output and time.monotonic() < deadline:
            if select.select([master], [], [], 0.2)[0]:
                output += os.read(master, 8192)
            if proc.poll() is not None:
                break
        assert b"Phosh" in output, (term, cols, rows, output[-300:])
        os.write(master, b"\r")
        result, _ = proc.communicate(timeout=8)
        assert proc.returncode == 0 and result == b"2", (term, cols, rows, proc.returncode, result)
        print(f"PASS: real dialog {term} {cols}x{rows}, selection and theme")
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        os.close(slave)
        os.close(master)


for term, cols, rows in (("linux", 40, 12), ("linux", 80, 24), ("linux", 160, 50), ("xterm", 80, 24), ("opiarch-unknown-term", 80, 24)):
    exercise(term, cols, rows)
