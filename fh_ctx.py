"""fh-ctx: inspect, validate and safely edit a Freehand session transcript."""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

import fh_common as C


def _session_header(path: Path) -> str:
    sid = path.parent.name if path.name == "transcript.json" else str(path)
    return sid


def cmd_list(data: dict, path: Path, args) -> int:
    items = data.get("items") or []
    total_chars = sum(C.item_stats(it)[0] for it in items if isinstance(it, dict))
    total_images = sum(C.item_stats(it)[1] for it in items if isinstance(it, dict))
    total_tokens = sum(C.item_tokens(it) for it in items if isinstance(it, dict))
    start = args.start if args.start is not None else 0
    end = args.end if args.end is not None else len(items) - 1
    print(f"# session={_session_header(path)} items={len(items)} "
          f"est_tokens≈{total_tokens} chars={total_chars} images={total_images}")
    if not items:
        return 0
    for idx in range(max(0, start), min(len(items) - 1, end) + 1):
        it = items[idx] if isinstance(items[idx], dict) else {}
        chars, _imgs = C.item_stats(it)
        tok = C.item_tokens(it)
        print(f"{idx:>4} {str(it.get('role', '?')):<9} {C.item_kind(it):<24} "
              f"{chars:>8}c ~{tok:>6}t  {C.preview_item(it, args.preview)}")
    return 0


def _redact(obj):
    if isinstance(obj, dict):
        if obj.get("type") in ("input_image", "image_url", "image"):
            out = dict(obj)
            for key in ("image_url", "url"):
                val = out.get(key)
                if isinstance(val, str):
                    out[key] = f"<data URI {len(val)} chars>"
                elif isinstance(val, dict) and isinstance(val.get("url"), str):
                    out[key] = {**val, "url": f"<data URI {len(val['url'])} chars>"}
            return out
        return {k: _redact(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_redact(v) for v in obj]
    return obj


def cmd_show(data: dict, args) -> int:
    items = data.get("items") or []
    if args.index < 0 or args.index >= len(items):
        raise SystemExit(f"fh-ctx: index {args.index} out of range (0..{len(items) - 1})")
    item = items[args.index]
    if not args.raw:
        item = _redact(copy.deepcopy(item))
    print(json.dumps(item, ensure_ascii=False, indent=2))
    return 0


def cmd_trim(data: dict, path: Path, args) -> int:
    items = data.get("items") or []
    idx = args.index
    if idx < 0 or idx >= len(items):
        raise SystemExit(f"fh-ctx: index {idx} out of range (0..{len(items) - 1})")
    item = items[idx]
    content = item.get("content")
    if not isinstance(content, str):
        raise SystemExit(f"fh-ctx: item {idx} content is not a string; trim supports tool/text items with string content")
    old_tokens = C.item_tokens(item)
    if args.summary is not None:
        new = args.summary
    else:
        head = args.keep_head if args.keep_head is not None else 300
        tail = args.keep_tail if args.keep_tail is not None else 300
        if head < 0 or tail < 0:
            raise SystemExit("fh-ctx: --keep-head/--keep-tail must be >= 0")
        if head + tail >= len(content):
            print(f"item {idx} is only {len(content)} chars; nothing trimmed")
            return 0
        removed = len(content) - head - tail
        new = content[:head] + f"\n…[fh-ctx trimmed {removed} chars from item {idx}]…\n" + (content[-tail:] if tail else "")
    if new == content:
        print(f"item {idx} unchanged")
        return 0
    item["content"] = new
    C.save_transcript(path, data)
    print(f"trimmed item {idx}: {len(content)} -> {len(new)} chars; "
          f"~{old_tokens} -> ~{C.item_tokens(item)} tokens; backup={C.backup_path(path)}")
    return 0


def cmd_clear_reasoning(data: dict, path: Path, args) -> int:
    items = data.get("items") or []
    targets = C.parse_indices(args.indices) if args.indices else list(range(len(items)))
    removed = 0
    before = sum(C.item_tokens(it) for it in items if isinstance(it, dict))
    for idx in targets:
        if idx < 0 or idx >= len(items):
            raise SystemExit(f"fh-ctx: index {idx} out of range (0..{len(items) - 1})")
        item = items[idx]
        if isinstance(item, dict) and "reasoning_content" in item:
            item.pop("reasoning_content", None)
            removed += 1
    if not removed:
        print("no reasoning_content found")
        return 0
    C.save_transcript(path, data)
    after = sum(C.item_tokens(it) for it in items if isinstance(it, dict))
    print(f"cleared reasoning_content from {removed} item(s); ~{before} -> ~{after} tokens; "
          f"backup={C.backup_path(path)}")
    return 0


def cmd_drop(data: dict, path: Path, args) -> int:
    items = data.get("items") or []
    indices = sorted(set(C.parse_indices(args.indices)))
    for idx in indices:
        if idx < 0 or idx >= len(items):
            raise SystemExit(f"fh-ctx: index {idx} out of range (0..{len(items) - 1})")
    before_tokens = sum(C.item_tokens(it) for it in items if isinstance(it, dict))
    new_items = [it for i, it in enumerate(items) if i not in set(indices)]
    issues = C.tool_pairing_issues(new_items)
    if issues and not args.force:
        print("fh-ctx: dropping these items would break tool call/result pairing:", file=sys.stderr)
        for issue in issues:
            print("  - " + issue, file=sys.stderr)
        print("re-run with --force if you really want that", file=sys.stderr)
        return 1
    data["items"] = new_items
    C.save_transcript(path, data)
    after_tokens = sum(C.item_tokens(it) for it in new_items if isinstance(it, dict))
    warnings = "" if not issues else f" ({len(issues)} pairing warning(s))"
    print(f"dropped {len(indices)} item(s) {indices}; items {len(items)} -> {len(new_items)}; "
          f"~{before_tokens} -> ~{after_tokens} tokens{warnings}; backup={C.backup_path(path)}")
    return 0


def cmd_validate(data: dict, path: Path, args) -> int:
    items = data.get("items") or []
    total_tokens = sum(C.item_tokens(it) for it in items if isinstance(it, dict))
    issues = C.tool_pairing_issues(items)
    print(f"# session={_session_header(path)} items={len(items)} est_tokens≈{total_tokens}")
    if not items:
        print("transcript has no items")
        return 0
    if issues:
        for issue in issues:
            print("warning: " + issue, file=sys.stderr)
        if args.strict:
            return 1
        print(f"ok with {len(issues)} pairing warning(s)")
    else:
        print("ok: tool call/result pairing is consistent")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="fh-ctx",
        description="Inspect and safely edit the current Freehand transcript.",
    )
    parser.add_argument("--session", help="session id or directory (default: current session for cwd)")
    parser.add_argument("--transcript", help="path to transcript.json (overrides --session)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("list", help="list transcript items with sizes and token estimates")
    p.add_argument("--start", type=int, default=None)
    p.add_argument("--end", type=int, default=None)
    p.add_argument("--preview", type=int, default=80)

    p = sub.add_parser("show", help="show one item as JSON")
    p.add_argument("index", type=int)
    p.add_argument("--raw", action="store_true", help="do not redact image data URIs")

    p = sub.add_parser("trim", help="replace an item's content with a head/tail summary")
    p.add_argument("index", type=int)
    p.add_argument("--keep-head", type=int, default=None)
    p.add_argument("--keep-tail", type=int, default=None)
    p.add_argument("--summary", default=None, help="replace the whole content with this text")

    p = sub.add_parser("clear-reasoning", help="remove reasoning_content fields")
    p.add_argument("indices", nargs="*")

    p = sub.add_parser("drop", help="delete item(s) from the transcript")
    p.add_argument("indices", nargs="+")
    p.add_argument("--force", action="store_true")

    p = sub.add_parser("validate", help="check transcript structure and tool pairing")
    p.add_argument("--strict", action="store_true")

    args = parser.parse_args(argv)
    path = C.resolve_transcript(args.transcript or args.session)
    data = C.load_transcript(path)
    if args.command == "list":
        return cmd_list(data, path, args)
    if args.command == "show":
        return cmd_show(data, args)
    if args.command == "trim":
        return cmd_trim(data, path, args)
    if args.command == "clear-reasoning":
        return cmd_clear_reasoning(data, path, args)
    if args.command == "drop":
        return cmd_drop(data, path, args)
    if args.command == "validate":
        return cmd_validate(data, path, args)
    return 2
