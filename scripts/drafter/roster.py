"""Session-local agent address roster (.drafter/roster.json; DESIGN §16.1)."""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

from .util import EXIT_USAGE, DrafterError, file_lock, now_iso, read_json, write_json_atomic

ROLES = ("ui", "orchestrator")


def _path(ws) -> Path:
    return ws.runtime_dir / "roster.json"


def _lock(ws):
    return file_lock(ws.runtime_dir / "roster.lock")


def _validate_role(role: str) -> str:
    if role not in ROLES:
        raise DrafterError("unknown roster role %r; choose from %s" % (role, ", ".join(ROLES)), EXIT_USAGE)
    return role


def _escape_message(message: str) -> str:
    return str(message).replace("\r", " ").replace("\n", " ").replace('"', '\\"')


def format_contact(template: Optional[str], address: str, message: Optional[str] = None) -> str:
    """Render a contact template with {address} and {message}, or a generic fallback without a template."""
    if template:
        out = template.replace("{address}", address)
        if message is not None:
            out = out.replace("{message}", _escape_message(message))
        return out
    return "message %s by your host's means" % address


def load_roster(ws) -> Dict[str, dict]:
    data = read_json(_path(ws), default={})
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if k in ROLES and isinstance(v, dict) and v.get("address")}


def get_role(ws, role: str) -> Optional[dict]:
    _validate_role(role)
    return load_roster(ws).get(role)


def set_role(ws, role: str, address: str, contact: Optional[str] = None) -> dict:
    _validate_role(role)
    address = (address or "").strip()
    if not address:
        raise DrafterError("roster address is required", EXIT_USAGE)
    if contact is not None:
        contact = contact.strip()
        if contact:
            if "{address}" not in contact or "{message}" not in contact:
                raise DrafterError("--contact template must include {address} and {message}", EXIT_USAGE)
        else:
            contact = None
    with _lock(ws):
        data = load_roster(ws)
        entry = {"address": address, "contact": contact, "set_at": now_iso()}
        data[role] = entry
        write_json_atomic(_path(ws), data)
    return entry


def clear_roster(ws, role: Optional[str] = None) -> Dict[str, dict]:
    if role is not None:
        _validate_role(role)
    with _lock(ws):
        if role is None:
            data = {}
        else:
            data = load_roster(ws)
            data.pop(role, None)
        write_json_atomic(_path(ws), data)
    return data


def contact_template(ws) -> Optional[str]:
    """The host's messaging template from the roster (ui preferred, then orchestrator)."""
    data = load_roster(ws)
    for role in ROLES:
        entry = data.get(role)
        if entry and entry.get("contact"):
            return entry["contact"]
    return None


def contact_line(ws, role: str, message: str) -> Optional[str]:
    """One-line command to message `role`, or None if that role is not registered."""
    entry = get_role(ws, role)
    if not entry:
        return None
    return format_contact(entry.get("contact"), entry["address"], message)


def reply_line(ws, address: str, message: str) -> str:
    """One-line command to reply to an arbitrary address using the roster's contact template."""
    return format_contact(contact_template(ws), address, message)


def ui_contact_instruction(ws) -> str:
    """Line filled into library-block.md's {{ui_contact}}."""
    ui_cmd = contact_line(ws, "ui", "UI request #<n> from <your address>")
    if ui_cmd:
        return "Then tell the UI agent: %s" % ui_cmd
    line = 'Then tell the orchestrator "UI request #<n>" (no UI agent address is registered)'
    orch_cmd = contact_line(ws, "orchestrator", "UI request #<n>")
    if orch_cmd:
        line += ": %s" % orch_cmd
    return line


def contact_hint(ws) -> str:
    """Filled into ui-session.md's {{contact_hint}}."""
    tmpl = contact_template(ws)
    if tmpl:
        return "contact: %s" % tmpl
    return "use the reply-to address with your host's messaging"


def orchestrator_contact(ws) -> str:
    """Filled into ui-session.md's {{orchestrator_contact}}."""
    cmd = contact_line(ws, "orchestrator", "<message>")
    if cmd:
        return cmd
    return "(not registered: write your reply as your final message)"
