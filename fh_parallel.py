"""fh-parallel: run independent shell commands concurrently with labelled, bounded output."""
from __future__ import annotations

import argparse
import concurrent.futures
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def run_one(idx: int, cmd: str, timeout: float, outdir: Path) -> dict:
    start = time.time()
    shell = shutil.which("bash") or shutil.which("sh") or "/bin/sh"
    try:
        proc = subprocess.run([shell, "-lc", cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=timeout if timeout and timeout > 0 else None)
        code = proc.returncode
        output = proc.stdout.decode("utf-8", errors="replace")
    except subprocess.TimeoutExpired as exc:
        code = 124
        partial = exc.stdout or b""
        if isinstance(partial, str):
            partial = partial.encode()
        output = partial.decode("utf-8", errors="replace") + f"\n…[fh-parallel: timed out after {timeout}s]…"
    except Exception as exc:
        code = 125
        output = f"fh-parallel: failed to run: {exc}"
    elapsed = time.time() - start
    full_path = outdir / f"cmd_{idx + 1}.out"
    try:
        full_path.write_text(output, encoding="utf-8")
    except OSError:
        full_path = None
    return {"idx": idx, "cmd": cmd, "code": code, "elapsed": elapsed,
            "output": output, "full_path": full_path}


def bounded(text: str, limit: int) -> str:
    if limit <= 0 or len(text) <= limit:
        return text
    head = int(limit * 0.6)
    tail = max(0, limit - head)
    omitted = len(text) - head - tail
    marker = f"\n…[fh-parallel truncated {omitted} chars]…\n"
    return text[:head] + marker + (text[-tail:] if tail else "")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="fh-parallel",
        description="Run independent shell commands concurrently (each argument is one command).",
    )
    p.add_argument("commands", nargs="*", help="command strings; each is run with bash -lc")
    p.add_argument("--file", help="read commands from a file (one per line, # comments ignored)")
    p.add_argument("--timeout", type=float, default=120.0, help="per-command timeout seconds (default 120)")
    p.add_argument("--max-output", type=int, default=12000, help="max chars printed per command")
    p.add_argument("--outdir", default=None, help="directory for full outputs (default: temp dir)")
    p.add_argument("--quiet-empty", action="store_true", help="skip commands with no output")
    args = p.parse_args(argv)
    commands = list(args.commands)
    if args.file:
        for line in Path(args.file).read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                commands.append(line)
    if not commands:
        print("fh-parallel: no commands given", file=sys.stderr)
        return 2
    outdir = Path(args.outdir) if args.outdir else Path(tempfile.mkdtemp(prefix="fh-parallel-"))
    outdir.mkdir(parents=True, exist_ok=True)

    start = time.time()
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(commands)) as pool:
        futures = [pool.submit(run_one, i, cmd, args.timeout, outdir) for i, cmd in enumerate(commands)]
        results = [f.result() for f in futures]
    total = time.time() - start

    failed = 0
    for res in results:
        if res["code"] != 0:
            failed += 1
        out = res["output"]
        if args.quiet_empty and not out.strip():
            continue
        print(f"=== [{res['idx'] + 1}/{len(commands)}] exit={res['code']} "
              f"time={res['elapsed']:.2f}s  {res['cmd']}")
        if out:
            shown = bounded(out, args.max_output)
            print(shown.rstrip("\n"))
            if len(out) > args.max_output and res["full_path"]:
                print(f"[full output: {res['full_path']}]")
        else:
            print("(no output)")
    print(f"# {len(commands)} command(s): {len(commands) - failed} ok, {failed} failed, {total:.2f}s total")
    return 0 if failed == 0 else 1
