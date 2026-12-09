"""agents: detect local agent CLIs (claude, codex, agy) and suggest slot producers (DESIGN §12.8).

Only commands that run no prompt and cost nothing are used. They were checked against the real
--help output of each CLI (claude 2.1.339, codex-cli 0.174.0, agy 1.5.26):

- claude: `claude --version`; `claude auth status --json` (field `loggedIn`). No command lists
  models, so models_source is "unknown".
- codex:  `codex --version`; `codex login status` ("Logged in ..." / "Not logged in");
  `codex debug models` (model catalog as JSON; entries with visibility "list" are kept).
- agy:    `agy --version`; `agy models` (lines "<id>\\t<display name>"). No command shows the
  login state without starting a session, so auth is "unknown".

The raw output of these commands is never printed: it can hold an e-mail address or an
organization name. Only the parsed status, version number and model ids/names are returned.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional, Tuple

DEFAULT_TIMEOUT = 15.0
EFFORT = "medium"
DEFAULT_MODEL_LABEL = "default model"

CANDIDATES = [
    {"cli": "claude", "provider": "Anthropic", "product": "Claude Code"},
    {"cli": "codex", "provider": "OpenAI", "product": "Codex"},
    {"cli": "agy", "provider": "Google", "product": "Antigravity"},
]

_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_VERSION = re.compile(r"\d+(?:\.\d+)+(?:[-+][0-9A-Za-z.]+)?")
_EFFORT_SUFFIX = re.compile(r"-(minimal|low|medium|high|xhigh|max)$")
_EFFORT_PAREN = re.compile(r"\s*\((minimal|low|medium|high|xhigh|max)\)\s*$", re.I)


def _timeout() -> float:
    try:
        return float(os.environ.get("PDF_DRAFTER_AGENT_TIMEOUT", "") or DEFAULT_TIMEOUT)
    except ValueError:
        return DEFAULT_TIMEOUT


def _run(exe: str, args: List[str]) -> Tuple[Optional[int], str, str]:
    """Run exe with args. Returns (exit code or None, stdout, error note). Never raises."""
    env = dict(os.environ)
    env.setdefault("NO_COLOR", "1")
    try:
        p = subprocess.run([exe] + args, stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=_timeout(), env=env)
    except subprocess.TimeoutExpired:
        return None, "", "timed out after %gs" % _timeout()
    except OSError as e:
        return None, "", "could not run (%s)" % e.__class__.__name__
    out = _ANSI.sub("", (p.stdout or "") + "\n" + (p.stderr or ""))
    return p.returncode, out, ""


def _version(exe: str) -> Tuple[Optional[str], str]:
    code, out, err = _run(exe, ["--version"])
    if err:
        return None, err
    m = _VERSION.search(out)
    if code != 0 or not m:
        return None, "--version gave no version"
    return m.group(0), ""


def model_provider(model_id: str) -> Optional[str]:
    mid = model_id.lower()
    if mid.startswith(("claude", "anthropic")):
        return "Anthropic"
    if mid.startswith(("gemini", "google")):
        return "Google"
    if mid.startswith(("gpt", "codex", "openai")) or re.match(r"^o\d", mid):
        return "OpenAI"
    return None


def _model(mid: str, name: str) -> dict:
    return {"id": mid, "name": name or mid, "provider": model_provider(mid)}


# ---------- per CLI probes: each returns (auth, auth_note, models|None, models_source, models_note) ----------

def _probe_claude(exe: str) -> Tuple[str, str, Optional[List[dict]], str, str]:
    code, out, err = _run(exe, ["auth", "status", "--json"])
    auth, note = "unknown", err
    if not err:
        m = re.search(r"\{.*\}", out, re.S)
        try:
            data = json.loads(m.group(0)) if m else None
        except ValueError:
            data = None
        if isinstance(data, dict) and isinstance(data.get("loggedIn"), bool):
            auth = "ok" if data["loggedIn"] else "missing"
        else:
            note = "auth status gave no loggedIn field"
    return auth, note, None, "unknown", "claude has no command that lists models"


def _probe_codex(exe: str) -> Tuple[str, str, Optional[List[dict]], str, str]:
    code, out, err = _run(exe, ["login", "status"])
    auth, note = "unknown", err
    if not err:
        low = out.lower()
        if "not logged in" in low:
            auth = "missing"
        elif code == 0 and "logged in" in low:
            auth = "ok"
        else:
            note = "login status not recognized"
    models: Optional[List[dict]] = None
    source, mnote = "unknown", ""
    code, out, err = _run(exe, ["debug", "models"])
    if err:
        mnote = err
    else:
        start = out.find("{")
        try:
            data = json.loads(out[start:out.rfind("}") + 1]) if code == 0 and start >= 0 else None
        except ValueError:
            data = None
        items = data.get("models") if isinstance(data, dict) else None
        if isinstance(items, list):
            listed = [m for m in items if isinstance(m, dict) and isinstance(m.get("slug"), str)
                      and m.get("visibility", "list") == "list"]
            listed.sort(key=lambda m: m.get("priority") if isinstance(m.get("priority"), (int, float)) else 1e9)
            models = [_model(m["slug"], str(m.get("display_name") or m["slug"])) for m in listed] or None
        if models:
            source = "codex debug models"
        else:
            mnote = "codex debug models gave no model list"
    return auth, note, models, source, mnote


def _probe_agy(exe: str) -> Tuple[str, str, Optional[List[dict]], str, str]:
    models: Optional[List[dict]] = None
    source, mnote = "unknown", ""
    code, out, err = _run(exe, ["models"])
    if err:
        mnote = err
    else:
        found = []
        for line in out.splitlines():
            if "\t" not in line:
                continue
            mid, name = line.split("\t", 1)
            mid, name = mid.strip(), name.strip()
            if mid and " " not in mid:
                found.append(_model(mid, name))
        if code == 0 and found:
            models, source = found, "agy models"
        else:
            mnote = "agy models gave no model list"
    return "unknown", "agy has no command that shows the login state", models, source, mnote


PROBES = {"claude": _probe_claude, "codex": _probe_codex, "agy": _probe_agy}


def _detect_one(cand: dict) -> dict:
    cli = cand["cli"]
    exe = shutil.which(cli)  # PATH only: shell functions and aliases are not seen
    rec = {"cli": cli, "provider": cand["provider"], "product": cand["product"], "installed": bool(exe),
           "path": _home_short(exe), "version": None, "auth": "unknown", "models": None, "models_source": "unknown",
           "notes": []}
    if not exe:
        rec["auth"] = "missing"
        return rec
    ver, vnote = _version(exe)
    rec["version"] = ver
    auth, anote, models, source, mnote = PROBES[cli](exe)
    rec.update(auth=auth, models=models, models_source=source)
    rec["notes"] = [n for n in (vnote, anote, mnote) if n]
    return rec


def _home_short(path: Optional[str]) -> Optional[str]:
    """Hide the home folder (it carries the account name)."""
    if not path:
        return path
    home = os.path.expanduser("~")
    if home and home != "/" and (path == home or path.startswith(home + os.sep)):
        return "~" + path[len(home):]
    return path


def _strip_effort(name: str) -> str:
    return _EFFORT_PAREN.sub("", name).strip() or name


def _native_models(rec: dict) -> List[dict]:
    """Models of the CLI's own provider; for ids with effort suffixes, the -medium one per family."""
    models = [m for m in (rec.get("models") or []) if m.get("provider") == rec["provider"]]
    out: List[dict] = []
    seen: Dict[str, int] = {}
    for m in models:
        mm = _EFFORT_SUFFIX.search(m["id"])
        family = m["id"][:mm.start()] if mm else m["id"]
        if family in seen:
            if mm and mm.group(1) == EFFORT:
                out[seen[family]] = m
            continue
        seen[family] = len(out)
        out.append(m)
    return out


def suggest(agents: List[dict], slots: int) -> List[dict]:
    """Round-robin over usable CLIs (auth ok first, then unknown; missing is skipped), so that
    neighbouring slots come from different providers. A CLI's second turn takes its next model."""
    usable = [a for a in agents if a["installed"] and a["auth"] == "ok"]
    usable += [a for a in agents if a["installed"] and a["auth"] == "unknown"]
    if not usable:
        return []
    out = []
    for i in range(slots):
        rec = usable[i % len(usable)]
        turn = i // len(usable)
        natives = _native_models(rec)
        if natives:
            m = natives[turn % len(natives)]
            mid, name = m["id"], _strip_effort(m["name"])
        else:
            mid, name = None, DEFAULT_MODEL_LABEL
        label = "%s %s (%s), effort %s" % (rec["provider"], name, rec["cli"], EFFORT)
        out.append({"slot": chr(ord("a") + i), "cli": rec["cli"], "provider": rec["provider"],
                    "model_id": mid, "model": name, "effort": EFFORT, "auth": rec["auth"], "label": label})
    return out


def detect_agents(slots: int = 3) -> dict:
    with ThreadPoolExecutor(max_workers=len(CANDIDATES)) as pool:
        agents = list(pool.map(_detect_one, CANDIDATES))
    sug = suggest(agents, slots)
    return {"agents": agents, "suggestion": sug, "effort": EFFORT}
