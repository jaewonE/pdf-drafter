"""Page and attempt ID rules (DESIGN §4.1)."""
from __future__ import annotations

import re
from typing import NamedTuple, Optional, Tuple

PAGE_RE = re.compile(r"^[a-z]+[0-9]{2}$")
ATTEMPT_RE = re.compile(r"^r(\d{2})-([a-z])(?:-([a-z0-9]+(?:-[a-z0-9]+)*))?$")
VARIANT_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
SHEET_PREFIXES = ("tpl", "cmp", "thm", "elm")
SLOTS = "abcdefghijklmnopqrstuvwxyz"


class AttemptId(NamedTuple):
    id: str
    round: int
    slot: str
    variant: Optional[str]


def is_page_id(s: str) -> bool:
    return bool(PAGE_RE.fullmatch(s or ""))


def page_group(page_id: str) -> str:
    m = re.match(r"^([a-z]+)", page_id)
    return m.group(1) if m else ""


def parse_attempt(s: str) -> Optional[AttemptId]:
    m = ATTEMPT_RE.fullmatch(s or "")
    if not m:
        return None
    return AttemptId(s, int(m.group(1)), m.group(2), m.group(3))


def make_attempt(round_no: int, slot: str, variant: Optional[str] = None) -> str:
    base = "r%02d-%s" % (round_no, slot)
    return base + ("-" + variant if variant else "")


def attempt_sort_key(a: str) -> Tuple:
    p = parse_attempt(a)
    if not p:
        return (999, "", 1, a)
    return (p.round, p.slot, 1 if p.variant else 0, p.variant or "")


def split_page_attempt(s: str) -> Optional[Tuple[str, str]]:
    """'p06/r07-a' -> ('p06', 'r07-a')."""
    parts = s.strip("/").split("/")
    if len(parts) == 2 and is_page_id(parts[0]) and parse_attempt(parts[1]):
        return parts[0], parts[1]
    return None
