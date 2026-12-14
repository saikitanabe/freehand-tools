#!/usr/bin/env python3
"""End-to-end tests for the freehand-tools CLI bundle."""
from __future__ import annotations

import base64
import difflib
import fcntl
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zlib
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent
PY = sys.executable


def run(tool, *args, env=None, cwd=None, input_text=None, timeout=30):
    full_env = dict(os.environ)
    if env:
        full_env.update(env)
    return subprocess.run([PY, str(TOOLS / tool), *args], cwd=cwd, env=full_env,
                          input=input_text, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True, timeout=timeout)


def make_png(width=32, height=32, color=(255, 0, 0)):
    raw = b"".join(b"\x00" + bytes(color) * width for _ in range(height))
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw))
            + chunk(b"IEND", b""))


def make_session(home, sid, cwd, items):
    d = home / ".freehand" / "sessions" / sid
    (d / ".state").mkdir(parents=True)
    (d / "log").mkdir()
    (d / "session.json").write_text(json.dumps({"id": sid, "cwd": str(cwd), "project": str(cwd)}))
    (d / "transcript.json").write_text(json.dumps({"items": items}, ensure_ascii=False, indent=1))
    (d / ".state" / "session.lock").write_text("")
    return d


def sample_items():
    return [
        {"role": "user", "content": "do stuff"},
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "call_1", "type": "function",
             "function": {"name": "bash", "arguments": "{\"command\": \"ls\"}"}}]},
        {"role": "tool", "tool_call_id": "call_1", "content": "x" * 2000},
        {"role": "assistant", "content": "done result", "reasoning_content": "secret thoughts"},
    ]


def test_ctx_list_trim_validate_and_discovery():
    with tempfile.TemporaryDirectory() as td:
        home = Path(td) / "home"
        project = Path(td) / "proj"
        project.mkdir()
        s1 = make_session(home, "20261214-000001-old", project, sample_items())
        env = {"HOME": str(home)}
        r = run("fh-ctx", "list", env=env, cwd=project)
        assert r.returncode == 0, r.stderr
        assert "# session=20261214-000001-old items=4" in r.stdout, r.stdout
        assert "      2 tool" in r.stdout or "   2 tool" in r.stdout, r.stdout
        assert "~" in r.stdout and "done result" in r.stdout

        # discovery from a subdirectory falls back to the ancestor project session
        sub = project / "sub" / "dir"
        sub.mkdir(parents=True)
        r = run("fh-ctx", "list", env=env, cwd=sub)
        assert r.returncode == 0 and "# session=20261214-000001-old" in r.stdout, (r.stdout, r.stderr)

        r = run("fh-ctx", "validate", env=env, cwd=project)
        assert r.returncode == 0 and "pairing is consistent" in r.stdout, (r.returncode, r.stdout, r.stderr)

        # show
        r = run("fh-ctx", "show", "3", env=env, cwd=project)
        assert r.returncode == 0 and "secret thoughts" in r.stdout and "done result" in r.stdout

        # trim with head/tail
        r = run("fh-ctx", "trim", "2", "--keep-head", "10", "--keep-tail", "10", env=env, cwd=project)
        assert r.returncode == 0 and "trimmed item 2" in r.stdout, (r.stdout, r.stderr)
        data = json.loads((s1 / "transcript.json").read_text())
        content = data["items"][2]["content"]
        assert content.startswith("x" * 10) and content.endswith("x" * 10) and "fh-ctx trimmed" in content
        assert (s1 / "transcript.json.fh-ctx.bak").exists()

        # trim with summary
        r = run("fh-ctx", "trim", "2", "--summary", "short", env=env, cwd=project)
        assert r.returncode == 0, r.stderr
        data = json.loads((s1 / "transcript.json").read_text())
        assert data["items"][2]["content"] == "short"

        # clear reasoning
        r = run("fh-ctx", "clear-reasoning", env=env, cwd=project)
        assert r.returncode == 0 and "cleared reasoning_content from 1" in r.stdout, r.stdout
        data = json.loads((s1 / "transcript.json").read_text())
        assert "reasoning_content" not in data["items"][3]

        # dropping only a tool result breaks pairing -> refused; dropping call+result -> allowed
        r = run("fh-ctx", "drop", "2", env=env, cwd=project)
        assert r.returncode == 1 and "pairing" in r.stderr, (r.returncode, r.stderr)
        assert len(json.loads((s1 / "transcript.json").read_text())["items"]) == 4
        r = run("fh-ctx", "drop", "1,2", env=env, cwd=project)
        assert r.returncode == 0 and "dropped 2" in r.stdout, (r.stdout, r.stderr)
        data = json.loads((s1 / "transcript.json").read_text())
        assert len(data["items"]) == 2 and data["items"][1]["content"] == "done result"

        # invalid transcript
        bad = Path(td) / "bad.json"
        bad.write_text("{not json")
        r = run("fh-ctx", "--transcript", str(bad), "list")
        assert r.returncode != 0 and "cannot read transcript" in r.stderr

        # locked older session wins over newer unlocked session for same cwd
        s2 = make_session(home, "20261214-000002-new", project, sample_items())
        lock = open(s1 / ".state" / "session.lock", "r+")
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            r = run("fh-ctx", "list", env=env, cwd=project)
            assert r.returncode == 0 and "# session=20261214-000001-old" in r.stdout, r.stdout
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
            lock.close()
        r = run("fh-ctx", "list", env=env, cwd=project)
        assert "# session=20261214-000002-new" in r.stdout, r.stdout
        shutil.rmtree(s2)


def test_image_append_and_redaction():
    with tempfile.TemporaryDirectory() as td:
        home = Path(td) / "home"
        project = Path(td) / "proj"
        project.mkdir()
        s = make_session(home, "20261214-000001-img", project, sample_items())
        png = Path(td) / "red.png"
        png.write_bytes(make_png())
        env = {"HOME": str(home)}
        r = run("fh-image", str(png), "--text", "look at this", env=env, cwd=project)
        assert r.returncode == 0 and "appended item 4" in r.stdout, (r.stdout, r.stderr)
        data = json.loads((s / "transcript.json").read_text())
        item = data["items"][-1]
        assert item["role"] == "user" and item["content"][0] == {"type": "input_text", "text": "look at this"}
        assert item["content"][1]["type"] == "input_image"
        assert item["content"][1]["image_url"].startswith("data:image/png;base64,")
        assert (s / "transcript.json.fh-ctx.bak").exists()
        # list shows image part; show redacts data URI by default, --raw exposes it
        r = run("fh-ctx", "list", env=env, cwd=project)
        assert "list:input_text,input_image" in r.stdout and "images=1" in r.stdout, r.stdout
        r = run("fh-ctx", "show", "4", env=env, cwd=project)
        assert "data URI" in r.stdout and len(r.stdout) < 2000, len(r.stdout)
        r = run("fh-ctx", "show", "4", "--raw", env=env, cwd=project)
        assert "data:image/png;base64," in r.stdout
        # resize path works when sips exists
        if shutil.which("sips"):
            r = run("fh-image", str(png), "--text", "small", "--max-dim", "8", env=env, cwd=project)
            assert r.returncode == 0 and "8x8" in r.stdout and "downscaled" in r.stdout, (r.stdout, r.stderr)
        # invalid image rejected
        notimg = Path(td) / "no.txt"
        notimg.write_text("hello")
        r = run("fh-image", str(notimg), env=env, cwd=project)
        assert r.returncode != 0 and "not a png" in r.stderr


def test_edit_replace_and_patch():
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "code.txt"
        f.write_text("alpha\nfoo one\nbeta\nfoo two\n")
        os.chmod(f, 0o755)
        r = run("fh-edit", "replace", str(f), "--old", "foo", "--new", "bar")
        assert r.returncode == 1 and "occurs 2 times" in r.stderr
        r = run("fh-edit", "replace", str(f), "--old", "foo", "--new", "bar", "--all")
        assert r.returncode == 0 and "patched" in r.stdout and "+2 -2" in r.stdout, r.stdout
        assert f.read_text() == "alpha\nbar one\nbeta\nbar two\n"
        assert oct(f.stat().st_mode & 0o777) == oct(0o755)
        # multiple replacements + dry run
        r = run("fh-edit", "replace", str(f), "--old", "alpha", "--new", "A",
                "--old", "beta", "--new", "B", "--dry-run")
        assert r.returncode == 0 and "would patch" in r.stdout and f.read_text().startswith("alpha")
        r = run("fh-edit", "replace", str(f), "--old", "alpha", "--new", "A",
                "--old", "beta", "--new", "B")
        assert r.returncode == 0 and f.read_text().splitlines()[0] == "A"
        # old-file/new-file
        Path(td, "old.txt").write_text("B\n")
        Path(td, "new.txt").write_text("BETA\n")
        r = run("fh-edit", "replace", str(f), "--old-file", str(Path(td, "old.txt")),
                "--new-file", str(Path(td, "new.txt")))
        assert r.returncode == 0 and "BETA" in f.read_text()
        r = run("fh-edit", "replace", str(f), "--old", "missing", "--new", "x")
        assert r.returncode == 1 and "not found" in r.stderr

        # patch via stdin (outside a git repo)
        work = Path(td) / "work"
        work.mkdir()
        target = work / "p.txt"
        target.write_text("one\ntwo\nthree\n")
        diff = "".join(difflib.unified_diff(
            ["one\n", "two\n", "three\n"], ["one\n", "TWO\n", "three\n", "four\n"],
            fromfile="a/p.txt", tofile="b/p.txt"))
        r = run("fh-edit", "patch", "--dir", str(work), "--dry-run", input_text=diff)
        assert r.returncode == 0 and "would apply" in r.stdout, (r.stdout, r.stderr)
        assert target.read_text() == "one\ntwo\nthree\n"
        r = run("fh-edit", "patch", "--dir", str(work), input_text=diff)
        assert r.returncode == 0 and "applied patch" in r.stdout, (r.stdout, r.stderr)
        assert target.read_text() == "one\nTWO\nthree\nfour\n"
        r = run("fh-edit", "patch", "--dir", str(work), input_text=diff)
        assert r.returncode == 1 and "does not apply" in r.stderr


def test_read_and_grep():
    with tempfile.TemporaryDirectory() as td:
        d = Path(td)
        big = d / "big.txt"
        big.write_text("".join(f"line {i}\n" for i in range(1, 251)))
        longf = d / "long.txt"
        longf.write_text("a" * 700 + "\n")
        r = run("fh-read", str(big), "--offset", "10", "--limit", "5")
        assert r.returncode == 0 and "lines 10-14 of 250" in r.stdout and "    10\tline 10" in r.stdout
        r = run("fh-read", str(big), "--offset", "249", "--all")
        assert "250\tline 250" in r.stdout
        r = run("fh-read", str(longf), "--max-width", "20")
        assert "…[+680 chars]" in r.stdout
        binary = d / "bin.dat"
        binary.write_bytes(b"\x00\x01\x02" * 100)
        r = run("fh-read", str(binary))
        assert r.returncode == 1 and "binary" in r.stderr
        r = run("fh-read", str(d / "missing.txt"))
        assert r.returncode == 1 and "not found" in r.stderr

        (d / "a.txt").write_text("Needle here\nsecond needle line\n")
        (d / "sub").mkdir()
        (d / "sub" / "b.py").write_text("x = 'needle'\nno match\n")
        (d / "sub" / "c.txt").write_text("nothing\n")
        (d / ".hidden.txt").write_text("needle hidden\n")
        (d / "node_modules").mkdir()
        (d / "node_modules" / "skip.js").write_text("needle ignored\n")
        r = run("fh-grep", "needle", str(d), "--max-matches", "50")
        assert r.returncode == 0
        assert "a.txt" in r.stdout and "b.py" in r.stdout and "c.txt" not in r.stdout, r.stdout
        assert "hidden" not in r.stdout and "skip.js" not in r.stdout, r.stdout
        assert "# 2 match(es) in 2 file(s)" in r.stdout, r.stdout
        r = run("fh-grep", "needle", str(d), "--hidden", "--all", "--files-only")
        assert "hidden.txt" in r.stdout and "skip.js" in r.stdout and "files with matches" in r.stdout, r.stdout
        r = run("fh-grep", "NEEDLE", str(d), "-i", "--max-matches", "2")
        assert r.returncode == 0 and "capped at 2" in r.stdout, r.stdout
        (d / "literal.txt").write_text("value a.b here\nvalue axb here\n")
        r = run("fh-grep", "a.b", str(d / "literal.txt"), "-F")
        assert r.returncode == 0 and "a.b" in r.stdout and "axb" not in r.stdout
        r = run("fh-grep", "zzz-nothing", str(d))
        assert r.returncode == 1 and "# 0 match" in r.stdout, r.stdout


def test_todo():
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "todos.json"
        env = {"FH_TODO_FILE": str(f)}
        r = run("fh-todo", "add", "first", "task", env=env)
        assert r.returncode == 0 and "#1 added: first task" in r.stdout, r.stdout
        r = run("fh-todo", "add", "second", env=env)
        assert "#2 added: second" in r.stdout
        r = run("fh-todo", "list", env=env)
        assert "[ ] 1. first task" in r.stdout and "2 open, 0 done" in r.stdout, r.stdout
        r = run("fh-todo", "done", "1", env=env)
        assert "#1 done" in r.stdout
        r = run("fh-todo", "list", "--open", env=env)
        assert "first task" not in r.stdout and "second" in r.stdout
        r = run("fh-todo", "edit", "2", "changed", "text", env=env)
        assert r.returncode == 0 and "#2 updated: changed text" in r.stdout, (r.stdout, r.stderr)
        r = run("fh-todo", "open", "1", env=env)
        assert "#1 reopened" in r.stdout
        r = run("fh-todo", "list", "--json", env=env)
        payload = json.loads(r.stdout)
        assert payload["items"][0]["text"] == "first task" and not payload["items"][0]["done"]
        r = run("fh-todo", "rm", "1", env=env)
        assert "#1 removed" in r.stdout
        r = run("fh-todo", "done", "2", env=env)
        r = run("fh-todo", "clear", "--done", env=env)
        assert "cleared 1 todo" in r.stdout
        r = run("fh-todo", "done", "99", env=env)
        assert r.returncode != 0 and "no todo #99" in r.stderr
        r = run("fh-todo", "path", env=env)
        assert r.returncode == 0 and str(f) in r.stdout
        r = run("fh-todo", "clear", env=env)
        assert r.returncode == 2


def test_parallel():
    with tempfile.TemporaryDirectory() as td:
        t0 = time.time()
        r = run("fh-parallel", "sleep 0.6; echo a", "sleep 0.6; echo b")
        elapsed = time.time() - t0
        assert r.returncode == 0 and "exit=0" in r.stdout and "a" in r.stdout and "b" in r.stdout, r.stdout
        assert "2 command(s): 2 ok" in r.stdout
        assert elapsed < 1.8, f"commands ran sequentially? {elapsed:.2f}s"

        r = run("fh-parallel", "echo fine", "echo bad; exit 3")
        assert r.returncode == 1 and "exit=3" in r.stdout and "1 ok, 1 failed" in r.stdout

        big = "x" * 500
        r = run("fh-parallel", f"python3 -c \"print('{big}')\"", "--max-output", "100")
        assert r.returncode == 0 and "truncated" in r.stdout and "[full output:" in r.stdout
        path_line = [l for l in r.stdout.splitlines() if l.startswith("[full output:")]
        full = Path(path_line[0].split(":", 1)[1].strip().rstrip("]"))
        assert full.exists() and len(full.read_text().strip()) == 500

        r = run("fh-parallel", "sleep 2", "--timeout", "0.3")
        assert r.returncode == 1 and "exit=124" in r.stdout and "timed out" in r.stdout

        cmds = Path(td) / "cmds.txt"
        cmds.write_text("# comment\necho one\n\necho two\n")
        r = run("fh-parallel", "--file", str(cmds))
        assert r.returncode == 0 and "2 command(s): 2 ok" in r.stdout and "one" in r.stdout

        r = run("fh-parallel", "--quiet-empty", "true", "echo visible")
        assert "echo visible" in r.stdout and "=== [1/2]" not in r.stdout, r.stdout


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    failures = 0
    for fn in tests:
        try:
            fn()
            print(f"PASS {fn.__name__}")
        except Exception as exc:
            failures += 1
            import traceback
            print(f"FAIL {fn.__name__}: {exc}")
            traceback.print_exc()
    print(f"\n{len(tests) - failures}/{len(tests)} test groups passed")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
