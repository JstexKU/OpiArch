#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
"""Current-tree CI policy and high-confidence secret indicator checks."""
import re
import subprocess
from pathlib import Path

root=Path(__file__).resolve().parents[1]
tracked=subprocess.check_output(["git","ls-files","-z"],cwd=root).decode().split("\0")
issues=[]
# Split literals so this scanner does not flag its own source.
secret=re.compile(r"-----BEGIN (?:OPENSSH |RSA |EC |DSA |PGP )?PRIVATE KEY"+"-----"
                  r"|(?:ghp_|gho_|ghu_|ghs_|ghr_)[A-Za-z0-9]{36,}"
                  r"|github_pat_" + r"[A-Za-z0-9_]{60,}")
for name in filter(None,tracked):
    p=root/name
    if not p.is_file():
        continue
    raw=p.read_bytes()
    if secret.search(raw.decode("utf-8",errors="ignore")):
        issues.append("secret indicator: "+name)
    if not name.startswith(".github/workflows/") or p.suffix not in (".yml",".yaml"):
        continue
    s=raw.decode()
    if re.search(r"(?m)^\s*(pull_request_target|workflow_run):",s):
        issues.append("privileged trigger: "+name)
    for runner in re.findall(r"(?m)^\s*runs-on:\s*([^\n]+)",s):
        if runner.strip() not in ("ubuntu-latest","ubuntu-24.04-arm"):
            issues.append("unapproved runner: "+name)
    for action in re.findall(r"(?m)^\s*(?:-\s*)?uses:\s*([^\s#]+)",s):
        local_workflow = (re.fullmatch(r"\./\.github/workflows/[A-Za-z0-9_-]+\.ya?ml", action)
                          and action[2:] in tracked)
        if not local_workflow and not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+@[0-9a-f]{40}",action):
            issues.append("unpinned action: "+name)
    if re.search(r"(?m)^\s*(?:contents|actions|packages|id-token|pull-requests|security-events):\s*write\b",s):
        issues.append("write permission: "+name)
    if re.search(r"\$\{\{\s*secrets\.",s):
        issues.append("workflow secret access: "+name)
if issues:
    raise SystemExit("\n".join(issues))
print("PASS: current tracked tree high-confidence secret indicators and hosted read-only pinned CI policy")
print("Scope limitation: not full Git history, exhaustive secret detection or dependency analysis")
