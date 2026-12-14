"""fh-todo: durable per-project todo list stored outside the transcript."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path


def todo_path() -> Path:
    env = os.environ.get("FH_TODO_FILE")
    if env:
        return Path(env).expanduser()
    cwd = os.getcwd()
    slug = re.sub(r"[^A-Za-z0-9]+", "-", Path(cwd).name).strip("-")[:40] or "project"
    digest = hashlib.sha1(cwd.encode("utf-8")).hexdigest()[:10]
    base = Path.home() / ".local" / "share" / "freehand-tools" / "todos"
    base.mkdir(parents=True, exist_ok=True)
    return base / f"{slug}-{digest}.json"


def load(path: Path) -> dict:
    if path.exists():
        try:
            data = json.loads(path.read_text())
            if isinstance(data, dict) and isinstance(data.get("items"), list):
                data.setdefault("next_id", 1 + max([i.get("id", 0) for i in data["items"]] or [0]))
                return data
        except Exception:
            pass
    return {"cwd": os.getcwd(), "next_id": 1, "items": []}


def save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data["cwd"] = os.getcwd()
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def parse_ids(data: dict, ids: list[str]) -> list[int]:
    out = []
    known = {it["id"] for it in data["items"]}
    for raw in ids:
        try:
            n = int(raw)
        except ValueError:
            raise SystemExit(f"fh-todo: bad id: {raw}")
        if n not in known:
            raise SystemExit(f"fh-todo: no todo #{n}")
        out.append(n)
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="fh-todo", description="Durable per-project todos for Freehand sessions.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("add", help="add a todo")
    p.add_argument("text", nargs="+")
    p = sub.add_parser("list", help="list todos")
    p.add_argument("--open", action="store_true", help="only open todos")
    p.add_argument("--json", action="store_true")
    for name in ("done", "open", "rm"):
        p = sub.add_parser(name)
        p.add_argument("ids", nargs="+")
    p = sub.add_parser("edit")
    p.add_argument("id")
    p.add_argument("text", nargs="+")
    p = sub.add_parser("clear")
    p.add_argument("--done", action="store_true")
    p.add_argument("--all", action="store_true")
    sub.add_parser("path")

    args = parser.parse_args(argv)
    path = todo_path()
    data = load(path)

    if args.command == "path":
        print(path)
        return 0
    if args.command == "add":
        text = " ".join(args.text).strip()
        nid = data.get("next_id", 1)
        data["items"].append({"id": nid, "text": text, "done": False,
                              "created": time.strftime("%Y-%m-%dT%H:%M:%S")})
        data["next_id"] = nid + 1
        save(path, data)
        print(f"#{nid} added: {text}")
        return 0
    if args.command == "list":
        items = [it for it in data["items"] if not args.open or not it.get("done")]
        if args.json:
            print(json.dumps({"path": str(path), "items": items}, ensure_ascii=False, indent=2))
            return 0
        if not items:
            print("(no todos)")
            return 0
        for it in items:
            mark = "x" if it.get("done") else " "
            print(f"[{mark}] {it['id']}. {it['text']}")
        n_open = sum(1 for it in data["items"] if not it.get("done"))
        n_done = len(data["items"]) - n_open
        print(f"# {n_open} open, {n_done} done")
        return 0
    if args.command == "edit":
        nid = parse_ids(data, [args.id])[0]
        text = " ".join(args.text).strip()
        for it in data["items"]:
            if it["id"] == nid:
                it["text"] = text
        save(path, data)
        print(f"#{nid} updated: {text}")
        return 0
    if args.command == "clear":
        if not (args.done or args.all):
            print("fh-todo: clear needs --done or --all", file=sys.stderr)
            return 2
        before = len(data["items"])
        if args.all:
            data["items"] = []
        else:
            data["items"] = [it for it in data["items"] if not it.get("done")]
        save(path, data)
        print(f"cleared {before - len(data['items'])} todo(s)")
        return 0
    ids = parse_ids(data, args.ids)
    if args.command in ("done", "open"):
        flag = args.command == "done"
        for it in data["items"]:
            if it["id"] in ids:
                it["done"] = flag
        save(path, data)
        word = "done" if flag else "reopened"
        print(" ".join(f"#{i} {word}" for i in ids))
        return 0
    if args.command == "rm":
        data["items"] = [it for it in data["items"] if it["id"] not in ids]
        save(path, data)
        print(" ".join(f"#{i} removed" for i in ids))
        return 0
    return 2
