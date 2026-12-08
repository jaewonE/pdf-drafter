"""init, page add/list, round new (slots and variants), prompt (DESIGN §4, §5, §8.5)."""
from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Dict, List, Optional

from . import state as st_mod
from .brief import add_round, new_brief, render_template
from .ids import SLOTS, VARIANT_RE, is_page_id, make_attempt, page_group, parse_attempt
from .util import (ASSETS, DRAFTER_PY, SKILL_ROOT, DrafterError, copy_attempt_sources, file_lock, now_iso,
                   read_json, write_json_atomic, write_text_atomic)
from .workspace import CONFIG, Workspace, parse_size

INIT = ASSETS / "init"
PAGE_TEMPLATE = INIT / "page"
PROMPT_TEMPLATE = ASSETS / "prompt-template.md"


# ---------- init ----------

def init_workspace(target: Path, size: str, title: Optional[str], lang: str) -> dict:
    target = target.resolve()
    if (target / CONFIG).exists():
        raise DrafterError("%s already exists; refusing to overwrite" % (target / CONFIG))
    if lang not in ("en", "ko"):
        raise DrafterError("--lang must be en or ko")
    w, h = parse_size(size)
    target.mkdir(parents=True, exist_ok=True)
    cfg = read_json(INIT / "drafter.json")
    cfg["title"] = title or target.name
    cfg["size"] = {"width": w, "height": h}
    cfg["lang"] = lang
    cfg["decks"]["main"]["title"] = cfg["title"]
    created: List[str] = []

    def put(rel: str, text: str) -> None:
        p = target / rel
        if p.exists():
            return
        write_text_atomic(p, text)
        created.append(rel)

    values = {"width": w, "height": h}
    for rel in ("shared/styles/tokens.css", "shared/styles/base.css"):
        put(rel, render_template(INIT / rel, values))
    put("rules/README.md", (INIT / "rules" / "README.md").read_text(encoding="utf-8"))
    put(".gitignore", (INIT / "gitignore.txt").read_text(encoding="utf-8"))
    for d in ("shared/fonts", "pages", "decks"):
        (target / d).mkdir(parents=True, exist_ok=True)
        created.append(d + "/")
    write_json_atomic(target / "state.json", st_mod.empty_state())
    created.append("state.json")
    write_json_atomic(target / CONFIG, cfg)  # last: its presence marks a complete workspace
    created.append(CONFIG)
    return {"root": str(target), "size": cfg["size"], "title": cfg["title"], "lang": lang, "created": created}


# ---------- pages ----------

def page_add(ws: Workspace, page: str, title: str) -> dict:
    if not is_page_id(page):
        raise DrafterError("invalid page ID %r: lowercase letters + two digits, e.g. s01 or p09" % page)
    d = ws.page_dir(page)
    if d.exists():
        raise DrafterError("page %s already exists" % page)
    notes = []
    g = page_group(page)
    if g not in ws.groups:
        ws.config.setdefault("groups", {})[g] = g.upper()
        notes.append("added group %r to drafter.json (rename its label there)" % g)
    decks = ws.config.get("decks") or {}
    if "main" in decks and page not in ws.exclude:
        pages = decks["main"].setdefault("pages", [])
        if page not in pages:
            pages.append(page)
            notes.append("appended %s to deck \"main\"" % page)
    (d / "refs").mkdir(parents=True)
    (d / "attempts").mkdir()
    write_text_atomic(d / "BRIEF.md", new_brief(page, title, ws.read_files))
    if notes:
        ws.save_config()
    return {"page": page, "title": title, "dir": str(d), "brief": str(d / "BRIEF.md"), "notes": notes}


def page_summary(ws: Workspace, st: dict, page: str) -> dict:
    attempts = ws.attempt_ids(page)
    rounds = sorted({parse_attempt(a).round for a in attempts})
    return {
        "page": page,
        "title": ws.page_title(page),
        "group": page_group(page),
        "attempts": len(attempts),
        "last_round": rounds[-1] if rounds else None,
        "selected": st_mod.selected(st, page),
        "open_feedback": len(st_mod.open_feedback(st, page)),
        "excluded": page in ws.exclude,
    }


def page_list(ws: Workspace) -> List[dict]:
    st = st_mod.load(ws.root)
    return [page_summary(ws, st, p) for p in ws.page_ids()]


# ---------- rounds ----------

def _new_meta(page: str, attempt: str, parent: Optional[str], refs: List[str],
              assigned_producer: Optional[str] = None) -> dict:
    pa = parse_attempt(attempt)
    return {
        "page": page, "id": attempt, "round": pa.round, "slot": pa.slot, "variant": pa.variant,
        "parent": parent, "refs": list(refs),
        "assigned_producer": assigned_producer or None,
        "producer": {"agent": "", "model": "", "effort": ""},
        "title": "", "summary": "",
        "created": now_iso(), "status": "pending",
        "exceptions": [],
    }


def _seed_files(ws: Workspace, page: str, attempt: str, dst: Path, source: Optional[Path]) -> List[str]:
    if source is not None:
        return copy_attempt_sources(source, dst)
    values = {"lang": ws.lang, "page": page, "attempt": attempt}
    write_text_atomic(dst / "index.html", render_template(PAGE_TEMPLATE / "index.html", values))
    write_text_atomic(dst / "page.css", (PAGE_TEMPLATE / "page.css").read_text(encoding="utf-8"))
    (dst / "assets").mkdir(exist_ok=True)
    return ["index.html (skeleton)", "page.css (skeleton)", "assets/"]


def _check_refs(ws: Workspace, page: str, ids: List[str], what: str) -> None:
    for a in ids:
        if not parse_attempt(a):
            raise DrafterError("%s %r is not an attempt ID" % (what, a))
        if not ws.attempt_dir(page, a).is_dir():
            raise DrafterError("%s %s/%s does not exist" % (what, page, a))


NO_DEFAULTS_MSG = (
    "no slot count: pass --slots N, or set round defaults first. Ask the user how many drafts each round "
    "should have and which agent/model produces each slot (say that this setup applies to every later round "
    "unless they ask otherwise), then save the answer with: drafter.py defaults --slots N "
    "--producer a=\"…\" --producer b=\"…\"")


def parse_producers(items: Optional[List[str]]) -> Dict[str, str]:
    """["a=Claude Sonnet medium", ...] -> {"a": "Claude Sonnet medium"}. An empty value means "none"."""
    out: Dict[str, str] = {}
    for it in items or []:
        if "=" not in it:
            raise DrafterError("--producer must look like a=\"agent/model\" (got %r)" % it)
        k, v = it.split("=", 1)
        k = k.strip()
        if not (len(k) == 1 and k in SLOTS):
            raise DrafterError("--producer slot must be one letter a-z (got %r)" % k)
        out[k] = v.strip()
    return out


def set_defaults(ws: Workspace, slots: Optional[int], producers: Dict[str, str], clear: bool) -> dict:
    """`defaults`: update drafter.json round_defaults (DESIGN §12.6). Returns the new value."""
    from .workspace import validate_round_defaults
    rd = {} if clear else dict(ws.round_defaults)
    if slots is not None:
        if slots < 1 or slots > len(SLOTS):
            raise DrafterError("--slots must be between 1 and %d" % len(SLOTS))
        rd["slots"] = slots
    if producers:
        prods = dict(rd.get("producers") or {})
        for k, v in producers.items():
            if v:
                prods[k] = v
            else:
                prods.pop(k, None)
        rd["producers"] = dict(sorted(prods.items()))
        if not rd["producers"]:
            del rd["producers"]
    validate_round_defaults(rd)
    if rd:
        ws.config["round_defaults"] = rd
    else:
        ws.config.pop("round_defaults", None)
    ws.save_config()
    return rd


def round_new(ws: Workspace, page: str, slots: Optional[int], parent: Optional[str], refs: List[str],
              round_no: Optional[int] = None, producers: Optional[Dict[str, str]] = None) -> dict:
    ws.require_page(page)
    rd = ws.round_defaults
    slots_default = slots is None
    if slots is None:
        slots = rd.get("slots")
        if slots is None:
            raise DrafterError(NO_DEFAULTS_MSG)
    if slots < 1 or slots > len(SLOTS):
        raise DrafterError("--slots must be between 1 and %d" % len(SLOTS))
    if parent:
        _check_refs(ws, page, [parent], "--parent")
    _check_refs(ws, page, refs, "--ref")
    adir = ws.attempts_dir(page)
    adir.mkdir(parents=True, exist_ok=True)
    with file_lock(adir / ".round.lock"):
        existing = ws.attempt_ids(page)
        used_rounds = {parse_attempt(a).round for a in existing}
        if round_no is None:
            round_no = max([r for r in used_rounds if r > 0] + [0]) + 1
            appending = False
        else:
            if round_no < 0 or round_no > 99:
                raise DrafterError("--round must be 0..99")
            appending = round_no in used_rounds
        if round_no > 99:
            raise DrafterError("round numbers are exhausted (max 99)")
        used_slots = {parse_attempt(a).slot for a in existing if parse_attempt(a).round == round_no}
        free = [s for s in SLOTS if s not in used_slots]
        if len(free) < slots:
            raise DrafterError("round %d has only %d free slots" % (round_no, len(free)))
        made: List[str] = []
        for s in free[:slots]:
            aid = make_attempt(round_no, s)
            d = adir / aid
            os.mkdir(str(d))  # atomic: fails if another process got here first
            made.append(aid)
    # outside the round lock: fill the folders we own
    src = ws.attempt_dir(page, parent) if parent else None
    copied: List[str] = []
    by_slot = dict(rd.get("producers") or {})
    by_slot.update(producers or {})  # this round only; an empty value clears the default
    assigned = {aid: (by_slot.get(parse_attempt(aid).slot) or None) for aid in made}
    for aid in made:
        d = adir / aid
        copied = _seed_files(ws, page, aid, d, src)
        write_json_atomic(d / "meta.json", _new_meta(page, aid, parent, refs, assigned[aid]))
    with st_mod.edit(ws.root) as st:
        fb = [] if appending else st_mod.open_feedback(st, page)
        brief_action = add_round(ws.page_dir(page) / "BRIEF.md", round_no, made, parent, refs, fb, assigned)
        for f in fb:
            f["status"] = "applied"
            f["applied_in"] = "r%02d" % round_no
    for aid in made:
        write_text_atomic(adir / aid / "PROMPT.md", build_prompt(ws, page, aid))
    return {"page": page, "round": round_no, "attempts": made, "parent": parent, "refs": refs,
            "seeded": copied, "brief": brief_action, "producers": assigned, "slots_from_defaults": slots_default, "feedback_applied": [f["id"] for f in fb],
            "dirs": [str(adir / a) for a in made]}


def round_variant(ws: Workspace, page: str, variant: str, source: str,
                  producers: Optional[Dict[str, str]] = None) -> dict:
    ws.require_page(page)
    if not VARIANT_RE.match(variant or ""):
        raise DrafterError("variant name must be lowercase letters/digits, e.g. full")
    _check_refs(ws, page, [source], "--from")
    sp = parse_attempt(source)
    aid = make_attempt(sp.round, sp.slot, variant)
    d = ws.attempt_dir(page, aid)
    with file_lock(ws.attempts_dir(page) / ".round.lock"):
        if d.exists():
            raise DrafterError("attempt %s/%s already exists" % (page, aid))
        os.mkdir(str(d))
    copied = copy_attempt_sources(ws.attempt_dir(page, source), d)
    assigned = (producers or {}).get(sp.slot) or None  # variants get a producer only when given
    write_json_atomic(d / "meta.json", _new_meta(page, aid, source, [], assigned))
    write_text_atomic(d / "PROMPT.md", build_prompt(ws, page, aid))
    return {"page": page, "attempt": aid, "from": source, "seeded": copied, "dir": str(d),
            "assigned_producer": assigned}


# ---------- prompt ----------

def build_prompt(ws: Workspace, page: str, attempt: str) -> str:
    meta, _ = ws.read_meta(page, attempt)
    pa = parse_attempt(attempt)
    adir = ws.attempt_dir(page, attempt)
    read_first = [str(ws.root / f) for f in ws.read_files]
    refs = meta.get("refs") or []
    parent = meta.get("parent")
    refs_line = ""
    if refs:
        refs_line = "- Reference attempts to borrow from (read only): " + ", ".join(
            str(ws.attempt_dir(page, r)) for r in refs) + "\n"
    page_refs = ws.page_dir(page) / "refs"
    if page_refs.is_dir() and any(page_refs.iterdir()):
        refs_line += "- User-provided originals (read only): %s/\n" % page_refs
    contents = []
    for name in ("index.html", "page.css", "assets/"):
        if (adir / name.rstrip("/")).exists():
            contents.append(name)
    source = "copied from %s" % parent if parent else "a blank skeleton"
    if ws.visual_review == "agent":
        vr = "You may open out/page.png to check your work visually."
    else:
        vr = "Do not open rendered images (out/page.png, out/page.pdf): visual review is done by the user."
    values = {
        "workspace": str(ws.root),
        "page": page,
        "page_title": ws.page_title(page) or "untitled",
        "attempt": attempt,
        "base": parent or "none",
        "width": ws.width,
        "height": ws.height,
        "read_first": "\n".join("- " + f for f in read_first) if read_first else "- (no workspace rule files)",
        "brief": str(ws.page_dir(page) / "BRIEF.md"),
        "round": pa.round,
        "refs_line": refs_line,
        "attempt_dir": str(adir),
        "page_rules": str(SKILL_ROOT / "references" / "page-rules.md"),
        "contents": "%s (%s)" % (", ".join(contents) or "nothing", source),
        "drafter_py": str(DRAFTER_PY),
        "visual_review": vr,
    }
    text = render_template(PROMPT_TEMPLATE, values)
    while "\n\n\n" in text:
        text = text.replace("\n\n\n", "\n\n")
    return text


def prompt_text(ws: Workspace, page: str, attempt: str) -> str:
    d = ws.require_attempt(page, attempt)
    p = d / "PROMPT.md"
    if p.is_file():
        return p.read_text(encoding="utf-8")
    text = build_prompt(ws, page, attempt)
    write_text_atomic(p, text)
    return text


def remove_tree(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(str(path))
