"""BRIEF.md templates, round sections and parsing (DESIGN §8.4)."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .util import ASSETS, write_text_atomic

TEMPLATE = ASSETS / "init" / "BRIEF.md"
ROUND_TEMPLATE = ASSETS / "init" / "brief-round.md"

ROUND_HEAD_RE = re.compile(r"^##\s+Round\s+(\d+)\b")


def render_template(path: Path, values: dict) -> str:
    """Fill {{key}} placeholders. Paths are written with forward slashes on every OS, and
    {{python}} is the running interpreter in double quotes (DESIGN §14.2)."""
    return render_text(path.read_text(encoding="utf-8"), values)


def render_text(text: str, values: dict) -> str:
    from .util import python_command
    values = dict(values)
    values.setdefault("python", python_command())
    for k, v in values.items():
        text = text.replace("{{" + k + "}}", v.as_posix() if isinstance(v, Path) else str(v))
    return text


def new_brief(page: str, title: str, read_files: List[str]) -> str:
    rf = ", ".join("`%s`" % f for f in read_files) if read_files else "(none yet: list files from `rules/`)"
    return render_template(TEMPLATE, {"page": page, "title": title, "read_files": rf})


def brief_title(path: Path, page: str) -> Optional[str]:
    if not path.is_file():
        return None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("# "):
            t = line[2:].strip()
            t = re.sub(r"^%s\b\s*" % re.escape(page), "", t, flags=re.I)
            t = re.sub(r"\s*[—–-]+\s*brief\s*$", "", t, flags=re.I)
            return t.strip() or None
    return None


def _section_span(lines: List[str], round_no: int) -> Optional[Tuple[int, int]]:
    start = None
    for i, line in enumerate(lines):
        m = ROUND_HEAD_RE.match(line)
        if start is None:
            if m and int(m.group(1)) == round_no:
                start = i
        elif line.startswith("## "):
            end = i
            # do not swallow the "---" separator that precedes the next section
            while end - 1 > start and lines[end - 1].strip() in ("", "---"):
                end -= 1
            return start, end
    if start is None:
        return None
    end = len(lines)
    while end - 1 > start and lines[end - 1].strip() == "":
        end -= 1
    return start, end


def _sub_span(lines: List[str], start: int, end: int, heading_prefix: str) -> Optional[Tuple[int, int]]:
    s = None
    for i in range(start + 1, end):
        if s is None:
            if lines[i].lower().startswith(heading_prefix.lower()):
                s = i
        elif lines[i].startswith("### "):
            e = i
            while e - 1 > s and lines[e - 1].strip() == "":
                e -= 1
            return s, e
    if s is None:
        return None
    e = end
    while e - 1 > s and lines[e - 1].strip() == "":
        e -= 1
    return s, e


def feedback_lines(items: List[dict]) -> List[str]:
    out: List[str] = []
    for f in items:
        for ln in str(f.get("text", "")).splitlines() or [""]:
            out.append("> " + ln if ln else ">")
        out.append("> — gallery feedback %s on %s" % (f.get("id"), f.get("attempt")))
        out.append("")
    return out


def _cell(text: Optional[str]) -> str:
    return (text or "").replace("|", "\\|").replace("\n", " ").strip()


def slot_rows(attempts: List[str], producers: Optional[Dict[str, Optional[str]]] = None) -> List[str]:
    """Table rows; producers maps attempt ID -> Producer cell text (assigned producer, DESIGN §12.6,
    followed by the resolved model, §15)."""
    producers = producers or {}
    return ["| %s | %s | |" % (a, _cell(producers.get(a))) for a in attempts]


def add_round(path: Path, round_no: int, attempts: List[str], parent: Optional[str], refs: List[str],
              feedback: List[dict], producers: Optional[Dict[str, Optional[str]]] = None,
              theme: Optional[str] = None) -> str:
    """Make sure BRIEF.md has a `## Round N` section with the slot rows and open feedback.

    - No section yet: append the round template.
    - Section already written by the orchestrator (typical for round 1): insert a `### Slots`
      table (or extend it) and append the feedback under `### User requests`.
    Returns "created" or "updated".
    """
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    lines = text.splitlines()
    span = _section_span(lines, round_no)
    fb = feedback_lines(feedback)
    if span is None:
        block = render_template(ROUND_TEMPLATE, {
            "round": round_no,
            "parent": "`%s`" % parent if parent else "none",
            "refs": ", ".join("`%s`" % r for r in refs) if refs else "none",
            "slot_rows": "\n".join(slot_rows(attempts, producers)),
            "feedback": "\n".join(fb).rstrip() if fb else "",
        })
        if theme:
            block = block.replace("## Round %d\n" % round_no, "## Round %d\n\n- Theme: `%s`\n" % (round_no, theme), 1)
        new = text.rstrip("\n") + "\n\n" + block.strip("\n") + "\n"
        write_text_atomic(path, new)
        return "created"

    start, end = span
    # 1) slots
    sub = _sub_span(lines, start, end, "### Slots")
    rows = slot_rows(attempts, producers)
    if sub is None:
        block = ["", "### Slots", "", "| Slot | Producer | Slot-specific direction |", "|---|---|---|"] + rows
        lines[end:end] = block
        end += len(block)
    else:
        s, e = sub
        existing = "\n".join(lines[s:e])
        add = [r for r, a in zip(rows, attempts) if ("| %s |" % a) not in existing]
        lines[e:e] = add
        end += len(add)
    # 2) feedback
    if fb:
        sub = _sub_span(lines, start, end, "### User requests")
        if sub is None:
            block = ["", "### User requests (verbatim)", ""] + fb
            lines[end:end] = block
        else:
            s, e = sub
            lines[e:e] = [""] + fb
    theme_line = "- Theme: `%s`" % theme
    span = _section_span(lines, round_no)
    if theme and theme_line not in lines[span[0]:span[1]]:
        lines[start + 1:start + 1] = ["", theme_line, ""]
    write_text_atomic(path, "\n".join(lines).rstrip("\n") + "\n")
    return "updated"


def round_first_request(path: Path, round_no: int) -> Optional[str]:
    """First non-empty line under `### User requests` (or `### Goal`) of `## Round N`."""
    if not path.is_file():
        return None
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    span = _section_span(lines, round_no)
    if not span:
        return None
    for heading in ("### User requests", "### Goal"):
        sub = _sub_span(lines, span[0], span[1], heading)
        if not sub:
            continue
        for ln in lines[sub[0] + 1:sub[1]]:
            t = ln.strip()
            if not t or t.startswith("<!--") or t.startswith("|---"):
                continue
            t = re.sub(r"^(>\s*)+", "", t)
            t = re.sub(r"^[-*]\s+", "", t).strip()
            if not t or t.startswith("— gallery feedback"):
                continue
            return t if len(t) <= 160 else t[:160].rstrip() + "…"
    return None
