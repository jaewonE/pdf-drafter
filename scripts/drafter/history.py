"""inplace and history: snapshots of an attempt before an in-place edit (DESIGN §5).

Snapshots live in pages/<page>/attempts/.history/<attempt>/<YYYYMMDDTHHMMSS>/ (hidden from the gallery).
"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import List

from . import state as st_mod
from .util import DrafterError, file_lock, now_iso, rel_posix, unique_stamp
from .workspace import Workspace


def history_root(ws: Workspace, page: str, attempt: str) -> Path:
    return ws.attempts_dir(page) / ".history" / attempt


def snapshot(ws: Workspace, page: str, attempt: str, reason: str) -> dict:
    src = ws.require_attempt(page, attempt)
    hroot = history_root(ws, page, attempt)
    hroot.mkdir(parents=True, exist_ok=True)
    with file_lock(hroot / ".lock"):
        ts = unique_stamp(hroot)
        dst = hroot / ts
        shutil.copytree(str(src), str(dst))
    rel = rel_posix(dst, ws.root)
    entry = {"attempt": "%s/%s" % (page, attempt), "at": now_iso(), "reason": reason, "snapshot": rel}
    with st_mod.edit(ws.root) as st:
        st["history"].append(entry)
    return {"page": page, "attempt": attempt, "snapshot": rel, "stamp": ts, "reason": reason}


def inplace(ws: Workspace, page: str, attempt: str, reason: str) -> dict:
    if not reason or not reason.strip():
        raise DrafterError("--reason is required: quote the user's instruction to edit in place")
    return snapshot(ws, page, attempt, reason.strip())


def list_history(ws: Workspace, page: str, attempt: str) -> List[dict]:
    ws.require_attempt(page, attempt)
    hroot = history_root(ws, page, attempt)
    st = st_mod.load(ws.root)
    reasons = {}
    for h in st["history"]:
        if h.get("snapshot") and h["snapshot"] not in reasons:
            reasons[h["snapshot"]] = h
    out = []
    if hroot.is_dir():
        for d in sorted(hroot.iterdir()):
            if not d.is_dir():
                continue
            rel = rel_posix(d, ws.root)
            h = reasons.get(rel, {})
            out.append({"stamp": d.name, "snapshot": rel, "at": h.get("at"), "reason": h.get("reason")})
    return out


def restore(ws: Workspace, page: str, attempt: str, ts: str) -> dict:
    cur = ws.require_attempt(page, attempt)
    src = history_root(ws, page, attempt) / ts
    if not src.is_dir() or "/" in ts or ts.startswith("."):
        raise DrafterError("no snapshot %r for %s/%s (see `history %s %s`)" % (ts, page, attempt, page, attempt))
    saved = snapshot(ws, page, attempt, "before restoring %s" % ts)
    tmp = cur.with_name("." + attempt + ".restore")
    if tmp.exists():
        shutil.rmtree(str(tmp))
    shutil.copytree(str(src), str(tmp))
    shutil.rmtree(str(cur))
    tmp.rename(cur)
    with st_mod.edit(ws.root) as st:
        st["history"].append({"attempt": "%s/%s" % (page, attempt), "at": now_iso(),
                              "reason": "restored %s" % ts, "restored_from": rel_posix(src, ws.root)})
    return {"page": page, "attempt": attempt, "restored": ts, "saved_current_as": saved["snapshot"]}
