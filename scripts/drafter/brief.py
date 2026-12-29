"""BRIEF.md templates, round sections and parsing (DESIGN §8.4)."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .ids import parse_attempt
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


def _split_md_row(line: str) -> Optional[List[str]]:
    s = line.strip()
    if not s.startswith("|"):
        return None
    parts = re.split(r"(?<!\\)\|", s)[1:]
    if parts and parts[-1].strip() == "":
        parts = parts[:-1]
    return [p.strip() for p in parts]


def _is_md_sep(line: str) -> bool:
    cells = _split_md_row(line)
    return bool(cells) and all(re.fullmatch(r":?-{1,}:?", c) for c in cells)


def _format_md_row(cells: List[str]) -> str:
    return "|" + "|".join((" " + c + " ") if c else " " for c in cells) + "|"


def _normalize_slot_cell(cell: str) -> str:
    return cell.strip().strip("`").strip().lower()


def _find_slots_table(lines: List[str], start: int, end: int
                      ) -> Optional[Tuple[int, int, int, Optional[int], Optional[int]]]:
    """Return (header_idx, table_end, slot_col, prod_col, dir_col) for the first markdown table in lines[start:end]."""
    for i in range(start, end - 1):
        headers = _split_md_row(lines[i])
        if not headers or not _is_md_sep(lines[i + 1]):
            continue
        slot_col = 0
        prod_col: Optional[int] = None
        dir_col: Optional[int] = None
        for idx, h in enumerate(headers):
            hl = h.lower()
            if "slot" in hl and "direction" not in hl and "instruction" not in hl:
                slot_col = idx
            if prod_col is None and "producer" in hl:
                prod_col = idx
            if dir_col is None and ("direction" in hl or "instruction" in hl):
                dir_col = idx
        j = i + 2
        while j < end and _split_md_row(lines[j]) is not None:
            j += 1
        return i, j, slot_col, prod_col, dir_col
    return None


def slot_rows(attempts: List[str], producers: Optional[Dict[str, Optional[str]]] = None,
              directions: Optional[Dict[str, Optional[str]]] = None) -> List[str]:
    """Table rows; producers maps attempt ID -> Producer cell text (assigned producer, DESIGN §12.6,
    followed by the resolved model, §15); directions maps attempt ID -> slot-specific direction."""
    producers = producers or {}
    directions = directions or {}
    out: List[str] = []
    for a in attempts:
        p = _cell(producers.get(a))
        d = _cell(directions.get(a))
        out.append("| %s | %s | %s |" % (a, p, d) if d else "| %s | %s | |" % (a, p))
    return out


def add_round(path: Path, round_no: int, attempts: List[str], parent: Optional[str], refs: List[str],
              feedback: List[dict], producers: Optional[Dict[str, Optional[str]]] = None,
              theme: Optional[str] = None, directions: Optional[Dict[str, Optional[str]]] = None,
              notes: Optional[List[str]] = None) -> str:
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
            "slot_rows": "\n".join(slot_rows(attempts, producers, directions)),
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
    rows = slot_rows(attempts, producers, directions)
    if sub is None:
        block = ["", "### Slots", "", "| Slot | Producer | Slot-specific direction |", "|---|---|---|"] + rows
        lines[end:end] = block
        end += len(block)
    else:
        s, e = sub
        existing = "\n".join(lines[s:e])
        has_any_dir = bool(directions and any(directions.values()))
        table = _find_slots_table(lines, s + 1, e) if has_any_dir else None
        if table is not None:
            header_idx, table_end, slot_col, prod_col, dir_col = table
            existing_rows: Dict[str, int] = {}
            for j in range(header_idx + 2, table_end):
                cells = _split_md_row(lines[j])
                if cells and slot_col < len(cells):
                    key = _normalize_slot_cell(cells[slot_col])
                    if key and key not in existing_rows:
                        existing_rows[key] = j
            add: List[str] = []
            for r, a in zip(rows, attempts):
                pa = parse_attempt(a)
                has_dir = bool(directions and directions.get(a))
                is_variant = bool(pa and pa.variant)
                if not has_dir or is_variant:
                    if ("| %s |" % a) not in existing:
                        add.append(r)
                    continue
                row_idx = existing_rows.get(a.lower())
                if row_idx is None and pa:
                    row_idx = existing_rows.get(pa.slot.lower())
                if row_idx is None:
                    add.append(r)
                    continue
                cells = _split_md_row(lines[row_idx]) or []
                changed = False
                new_dir = _cell(directions.get(a))
                if dir_col is None:
                    if notes is not None:
                        notes.append("%s: BRIEF.md Slots table has no direction column; --direction not written" % a)
                else:
                    while len(cells) <= dir_col:
                        cells.append("")
                    cur = re.sub(r"<!--.*?-->", "", cells[dir_col]).strip()
                    if not cur:
                        cells[dir_col] = new_dir
                        changed = True
                    elif notes is not None:
                        notes.append("%s: BRIEF.md already has a direction; kept existing value" % a)
                new_prod = _cell((producers or {}).get(a))
                if new_prod and prod_col is not None:
                    while len(cells) <= prod_col:
                        cells.append("")
                    cur_prod = re.sub(r"<!--.*?-->", "", cells[prod_col]).strip()
                    if not cur_prod:
                        cells[prod_col] = new_prod
                        changed = True
                if changed:
                    lines[row_idx] = _format_md_row(cells)
            lines[table_end:table_end] = add
            end += len(add)
        else:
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


def missing_slot_directions(path: Path, round_no: int, attempts: List[str]) -> List[str]:
    """Return attempt IDs whose direction cell in `## Round N` -> `### Slots` is missing or blank.
    Never raises if BRIEF.md is missing or malformed."""
    if not attempts:
        return []
    try:
        if not path.is_file():
            return list(attempts)
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return list(attempts)
    span = _section_span(lines, round_no)
    if span is None:
        return list(attempts)
    sub = _sub_span(lines, span[0], span[1], "### Slots")
    if sub is None:
        return list(attempts)
    table = _find_slots_table(lines, sub[0] + 1, sub[1])
    if table is None or table[4] is None:
        return list(attempts)
    header_idx, table_end, slot_col, _prod_col, dir_col = table
    vals: Dict[str, str] = {}
    for j in range(header_idx + 2, table_end):
        cells = _split_md_row(lines[j])
        if not cells or slot_col >= len(cells):
            continue
        key = _normalize_slot_cell(cells[slot_col])
        if not key:
            continue
        raw = cells[dir_col] if dir_col < len(cells) else ""
        vals[key] = re.sub(r"<!--.*?-->", "", raw).strip()
    missing: List[str] = []
    for a in attempts:
        pa = parse_attempt(a)
        v = vals.get(a.lower(), "")
        if not v and pa:
            v = vals.get(pa.slot.lower(), "")
        if not v:
            missing.append(a)
    return missing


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
