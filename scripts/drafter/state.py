"""state.json: selections, superseded, feedback, in-place history (DESIGN §4.3).

All writes go through `edit()`: state.lock (flock) + temp file + os.replace, so the CLI and
`serve` can write at the same time without corrupting the file.
"""
from __future__ import annotations

import contextlib
import json
from pathlib import Path
from typing import Iterator, List, Optional

from . import FORMAT_VERSION
from .util import DrafterError, file_lock, now_iso, read_json, write_json_atomic


def empty_state() -> dict:
    return {"format_version": FORMAT_VERSION, "selections": {}, "superseded": {}, "feedback": [], "history": []}


def _normalize(data: dict) -> dict:
    base = empty_state()
    if isinstance(data, dict):
        base.update(data)
    for k, t in (("selections", dict), ("superseded", dict), ("feedback", list), ("history", list)):
        if not isinstance(base.get(k), t):
            base[k] = t()
    return base


def load(root: Path) -> dict:
    path = root / "state.json"
    if not path.is_file():
        return empty_state()
    try:
        return _normalize(read_json(path))
    except json.JSONDecodeError as e:
        raise DrafterError("state.json is not valid JSON: %s" % e)


@contextlib.contextmanager
def edit(root: Path) -> Iterator[dict]:
    """Lock, load, yield the state for mutation, then write it atomically."""
    with file_lock(root / "state.lock"):
        st = load(root)
        yield st
        write_json_atomic(root / "state.json", st)


# ---------- operations (call inside edit()) ----------

def select(st: dict, page: str, attempt: str, note: Optional[str]) -> Optional[str]:
    """Record a selection; the page's previous selection (if different) becomes superseded."""
    prev = (st["selections"].get(page) or {}).get("attempt")
    sup: List[str] = st["superseded"].setdefault(page, [])
    if prev and prev != attempt and prev not in sup:
        sup.append(prev)
    if attempt in sup:
        sup.remove(attempt)
    if not sup:
        st["superseded"].pop(page, None)
    st["selections"][page] = {"attempt": attempt, "at": now_iso(), "note": note or ""}
    return prev if prev != attempt else None


def unselect(st: dict, page: str) -> Optional[str]:
    prev = st["selections"].pop(page, None)
    return prev.get("attempt") if prev else None


def next_feedback_id(st: dict) -> str:
    n = 0
    for f in st["feedback"]:
        fid = str(f.get("id", ""))
        if fid.startswith("f") and fid[1:].isdigit():
            n = max(n, int(fid[1:]))
    return "f%04d" % (n + 1)


def add_feedback(st: dict, page: str, attempt: str, text: str) -> dict:
    item = {"id": next_feedback_id(st), "page": page, "attempt": attempt, "text": text,
            "at": now_iso(), "status": "open", "applied_in": None}
    st["feedback"].append(item)
    return item


def find_feedback(st: dict, fid: str) -> dict:
    for f in st["feedback"]:
        if f.get("id") == fid:
            return f
    raise DrafterError("feedback %s not found" % fid)


def open_feedback(st: dict, page: Optional[str] = None) -> List[dict]:
    return [f for f in st["feedback"] if f.get("status") == "open" and (page is None or f.get("page") == page)]


def selected(st: dict, page: str) -> Optional[str]:
    return (st["selections"].get(page) or {}).get("attempt")
