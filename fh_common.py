"""Shared helpers for the Freehand tools (transcript discovery, stats, safe writes)."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path

SESSIONS_DIR = Path.home() / ".freehand" / "sessions"


def _fcntl():
    try:
        import fcntl
        return fcntl
    except ImportError:
        return None


def session_lock_held(session_dir: Path) -> bool:
    """True when a Freehand turn holds the session lock (i.e. it is running now)."""
    fcntl = _fcntl()
    lock = Path(session_dir) / ".state" / "session.lock"
    if fcntl is None or not lock.exists():
        return False
    try:
        fd = os.open(str(lock), os.O_RDONLY)
    except OSError:
        return False
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except OSError:
            return True
        else:
            fcntl.flock(fd, fcntl.LOCK_UN)
            return False
    finally:
        os.close(fd)


def _canon(path: str) -> str:
    return os.path.realpath(os.path.abspath(path))


def sessions_for_cwd(cwd: str | None = None) -> list[Path]:
    cwd = _canon(cwd or os.getcwd())
    out = []
    if not SESSIONS_DIR.is_dir():
        return out
    for d in SESSIONS_DIR.iterdir():
        if not d.is_dir():
            continue
        try:
            sj = json.loads((d / "session.json").read_text())
        except Exception:
            continue
        scwd = sj.get("cwd") or sj.get("project")
        if scwd and _canon(scwd) == cwd:
            out.append(d)
    out.sort(key=lambda d: d.name, reverse=True)
    return out


def find_session(cwd: str | None = None) -> Path | None:
    """Pick the active session (lock held) or the newest one for cwd or an ancestor dir."""
    here = os.path.abspath(cwd or os.getcwd())
    exact = sessions_for_cwd(here)
    candidates = list(exact)
    seen = {d.name for d in candidates}
    for parent in Path(here).parents:
        for d in sessions_for_cwd(str(parent)):
            if d.name not in seen:
                candidates.append(d)
                seen.add(d.name)
    for d in candidates:
        if session_lock_held(d) and (d / "transcript.json").exists():
            return d
    for d in exact:
        if (d / "transcript.json").exists():
            return d
    for d in candidates[len(exact):]:
        if (d / "transcript.json").exists():
            return d
    return None


def resolve_transcript(spec: str | None = None, cwd: str | None = None) -> Path:
    if spec:
        p = Path(spec).expanduser()
        if p.is_dir():
            p = p / "transcript.json"
        elif not p.exists():
            cand = SESSIONS_DIR / spec / "transcript.json"
            if cand.exists():
                p = cand
        if not p.exists():
            raise SystemExit(f"fh: transcript/session not found: {spec}")
        return p.resolve()
    d = find_session(cwd)
    if d is None:
        raise SystemExit("fh: no Freehand session found for this directory; "
                         "use --session <id|dir> or --transcript <file>")
    return d / "transcript.json"


def load_transcript(path: Path) -> dict:
    try:
        data = json.loads(Path(path).read_text())
    except Exception as exc:
        raise SystemExit(f"fh: cannot read transcript {path}: {exc}")
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise SystemExit(f"fh: not a Freehand transcript (expected {{'items': [...]}}): {path}")
    return data


def backup_path(path: Path) -> Path:
    path = Path(path)
    return path.with_name(path.name + ".fh-ctx.bak")


def save_transcript(path: Path, data: dict) -> None:
    path = Path(path)
    if path.exists():
        try:
            shutil.copy2(path, backup_path(path))
        except OSError:
            pass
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


def item_stats(item: dict) -> tuple[int, int]:
    """(text chars, image count) for an item."""
    chars = 0
    images = 0
    content = item.get("content")
    if isinstance(content, str):
        chars += len(content)
    elif isinstance(content, list):
        for part in content:
            if not isinstance(part, dict):
                chars += len(str(part))
                continue
            ptype = part.get("type")
            if ptype in ("input_image", "image_url", "image", "output_image"):
                images += 1
            elif ptype in ("text", "input_text", "output_text"):
                chars += len(str(part.get("text") or ""))
            else:
                chars += len(json.dumps(part, ensure_ascii=False))
    tool_calls = item.get("tool_calls")
    if tool_calls:
        chars += len(json.dumps(tool_calls, ensure_ascii=False))
    reasoning = item.get("reasoning_content")
    if isinstance(reasoning, str):
        chars += len(reasoning)
    return chars, images


def item_tokens(item: dict) -> int:
    chars, images = item_stats(item)
    return chars // 4 + images * 1500


def item_kind(item: dict) -> str:
    role = item.get("role") or "?"
    if role == "assistant":
        calls = len(item.get("tool_calls") or [])
        has_text = bool(item.get("content"))
        kind = "assistant" if has_text else "assistant(empty)"
        if calls:
            kind += f"+{calls}call"
        if item.get("reasoning_content"):
            kind += "+r"
        return kind
    if role == "user":
        content = item.get("content")
        if isinstance(content, list):
            types = []
            for part in content:
                types.append(str(part.get("type") or "?") if isinstance(part, dict) else "str")
            return "list:" + ",".join(types)
        if isinstance(content, str):
            return "text"
        return "?"
    if role == "tool":
        return "tool"
    return str(role)


def _part_text(part) -> str:
    if isinstance(part, str):
        return part
    if isinstance(part, dict):
        if part.get("type") in ("input_image", "image_url", "image", "output_image"):
            return "[image]"
        return str(part.get("text") or "")
    return str(part)


def preview_item(item: dict, width: int = 80) -> str:
    content = item.get("content")
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        text = " ".join(_part_text(p) for p in content)
    else:
        text = ""
    if not text and item.get("tool_calls"):
        pieces = []
        for tc in item.get("tool_calls") or []:
            if not isinstance(tc, dict):
                continue
            fn = tc.get("function") if isinstance(tc.get("function"), dict) else {}
            name = fn.get("name") or tc.get("name") or "?"
            args = fn.get("arguments") or tc.get("arguments") or ""
            pieces.append(f"{name}({str(args)[:40]})")
        text = " ".join(pieces)
    if not text and item.get("reasoning_content"):
        text = "(reasoning) " + str(item.get("reasoning_content"))
    text = " ".join(str(text).split())
    if len(text) > width:
        text = text[: width - 1] + "…"
    return text


def parse_indices(specs: list[str]) -> list[int]:
    out = []
    for spec in specs:
        for piece in str(spec).split(","):
            piece = piece.strip()
            if not piece:
                continue
            if "-" in piece:
                a, b = piece.split("-", 1)
                try:
                    lo, hi = int(a), int(b)
                except ValueError:
                    raise SystemExit(f"fh: bad index/range: {piece}")
                if lo < 0 or hi < lo:
                    raise SystemExit(f"fh: bad index/range: {piece}")
                out.extend(range(lo, hi + 1))
            else:
                try:
                    n = int(piece)
                except ValueError:
                    raise SystemExit(f"fh: bad index: {piece}")
                if n < 0:
                    raise SystemExit(f"fh: bad index: {piece}")
                out.append(n)
    return out


def tool_pairing_issues(items: list[dict]) -> list[str]:
    calls = {}
    results = {}
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        if item.get("role") == "assistant":
            for tc in item.get("tool_calls") or []:
                if isinstance(tc, dict):
                    cid = tc.get("id") or tc.get("call_id")
                    if cid:
                        calls[cid] = idx
        elif item.get("role") == "tool":
            cid = item.get("tool_call_id") or item.get("call_id")
            if cid:
                results[cid] = idx
    issues = []
    for cid, idx in calls.items():
        if cid not in results:
            issues.append(f"tool call {cid} (item {idx}) has no result")
    for cid, idx in results.items():
        if cid not in calls:
            issues.append(f"tool result {cid} (item {idx}) has no matching call")
    return issues
