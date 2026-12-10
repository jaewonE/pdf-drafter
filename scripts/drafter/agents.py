"""agents: detect local agent CLIs (claude, codex, agy), suggest slot producers and resolve a
producer label to the model to launch (DESIGN §12.8, §15).

Producers are named by model family without a version ("Anthropic Claude Sonnet (claude)"): a
family means its latest version at run time, effort medium. `resolve_label` turns such a label
(or a looser phrase) into a CLI, a model ID and an effort.

Only commands that run no prompt and cost nothing are used. They were checked against the real
--help output of each CLI (claude 2.1.339, codex-cli 0.174.0, agy 1.5.26):

- claude: `claude --version`; `claude auth status --json` (field `loggedIn`). No command lists
  models, so the families are static and their IDs are the CLI aliases (sonnet, opus, haiku),
  which Claude Code resolves to the latest version.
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
EFFORTS = ("minimal", "low", "medium", "high", "xhigh", "max")
CLAUDE_FAMILIES = ("Sonnet", "Opus", "Haiku")  # first is the default
CLAUDE_SUGGESTED = ("Sonnet", "Opus")
CLAUDE_SOURCE = "static aliases"

CANDIDATES = [
    {"cli": "claude", "provider": "Anthropic", "product": "Claude Code"},
    {"cli": "codex", "provider": "OpenAI", "product": "Codex"},
    {"cli": "agy", "provider": "Google", "product": "Antigravity"},
]

_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_VERSION = re.compile(r"\d+(?:\.\d+)+(?:[-+][0-9A-Za-z.]+)?")
_EFFORT_SUFFIX = re.compile(r"-(minimal|low|medium|high|xhigh|max)$")
_EFFORT_PAREN = re.compile(r"\s*\((minimal|low|medium|high|xhigh|max)\)\s*$", re.I)
_MODEL_VERSION = re.compile(r"(?<![A-Za-z0-9.])\d+(?:\.\d+)*(?![A-Za-z0-9])")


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
    return auth, note, None, CLAUDE_SOURCE, ""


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
    models, source, mnote = _codex_models(exe)
    return auth, note, models, source, mnote


def _codex_models(exe: str) -> Tuple[Optional[List[dict]], str, str]:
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
    return models, source, mnote


def _probe_agy(exe: str) -> Tuple[str, str, Optional[List[dict]], str, str]:
    models, source, mnote = _agy_models(exe)
    return "unknown", "agy has no command that shows the login state", models, source, mnote


def _agy_models(exe: str) -> Tuple[Optional[List[dict]], str, str]:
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
    return models, source, mnote


PROBES = {"claude": _probe_claude, "codex": _probe_codex, "agy": _probe_agy}
LISTERS = {"codex": _codex_models, "agy": _agy_models}
PROVIDERS = {c["cli"]: c["provider"] for c in CANDIDATES}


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


# ---------- model families ----------

def parse_model(cli: str, mid: str, name: str) -> Optional[dict]:
    """A listed model as {family, id, version, effort}, or None when its name has no version
    number (aliases such as "Orchestrator (Neon)" are not a model family).

    "GPT-6.1 Terra" -> GPT Terra 6.1; "Gemini 4 Neon (Medium)" -> Gemini Neon 4, medium."""
    effort = None
    m = _EFFORT_PAREN.search(name)
    if m:
        effort, name = m.group(1).lower(), name[:m.start()]
    elif cli == "agy":
        m = _EFFORT_SUFFIX.search(mid)
        effort = m.group(1) if m else None
    v = _MODEL_VERSION.search(name)
    if not v:
        return None
    family = " ".join(x for x in re.split(r"[-_\s]+", name[:v.start()] + " " + name[v.end():]) if x)
    if not family:
        return None
    return {"family": family, "id": mid, "version": _version_key(v.group(0)), "effort": effort}


def _version_key(text: str) -> Tuple[int, ...]:
    parts = [int(x) for x in text.split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def _version_text(key: Tuple[int, ...]) -> str:
    return ".".join(str(x) for x in key)


def model_families(cli: str, models: Optional[List[dict]]) -> Dict[str, List[dict]]:
    """Family name -> its parsed models, for the CLI's own provider, in the order the CLI lists
    them (codex: by priority)."""
    out: Dict[str, List[dict]] = {}
    for m in models or []:
        if m.get("provider") != PROVIDERS[cli]:
            continue
        p = parse_model(cli, m["id"], m["name"])
        if p:
            p["name"] = m["name"]
            out.setdefault(p["family"], []).append(p)
    return out


def _latest(entries: List[dict]) -> List[dict]:
    top = max(e["version"] for e in entries)
    return [e for e in entries if e["version"] == top]


def _pick_variant(entries: List[dict], effort: str) -> Tuple[dict, str]:
    """agy: the ID that carries the requested effort, else the ID without a level, else the first
    one (with a note). `entries` all have the same version."""
    for want in (effort, None):
        for e in entries:
            if e["effort"] == want:
                return e, ""
    e = entries[0]
    return e, "no %s variant is listed; using %s" % (effort, e["id"])


def display_name(cli: str, family: str) -> str:
    """The family as it appears in a label: "Claude Sonnet", "GPT Sol", "Gemini Neon"."""
    return "Claude " + family if cli == "claude" else family


def family_label(cli: str, family: str, effort: str = EFFORT) -> str:
    return "%s %s (%s), effort %s" % (PROVIDERS[cli], display_name(cli, family), cli, effort)


def family_records(cli: str, models: Optional[List[dict]]) -> List[dict]:
    if cli == "claude":
        return [{"family": f, "label": family_label(cli, f), "latest_version": None,
                 "latest_id": f.lower(), "ids_by_effort": {}} for f in CLAUDE_FAMILIES]
    out = []
    for family, entries in model_families(cli, models).items():
        latest = _latest(entries)
        if cli == "agy":
            top = _pick_variant(latest, EFFORT)[0]
            by_effort = {e["effort"]: e["id"] for e in latest if e["effort"]}
        else:
            top, by_effort = latest[0], {}
        out.append({"family": family, "label": family_label(cli, family),
                    "latest_version": _version_text(top["version"]), "latest_id": top["id"],
                    "ids_by_effort": by_effort})
    return out


def suggest(agents: List[dict], slots: int) -> List[dict]:
    """Round-robin over usable CLIs (auth ok first, then unknown; missing is skipped), so that
    neighbouring slots come from different providers. A CLI's second turn takes its next family.
    A CLI that lists no family is never suggested."""
    usable = [a for a in agents if a["installed"] and a["auth"] == "ok"]
    usable += [a for a in agents if a["installed"] and a["auth"] == "unknown"]
    pool = []
    for a in usable:
        fams = a.get("families") or []
        if a["cli"] == "claude":
            fams = [f for f in fams if f["family"] in CLAUDE_SUGGESTED]
        if fams:
            pool.append((a, fams))
    if not pool:
        return []
    out = []
    for i in range(slots):
        rec, fams = pool[i % len(pool)]
        f = fams[(i // len(pool)) % len(fams)]
        out.append({"slot": chr(ord("a") + i), "cli": rec["cli"], "provider": rec["provider"],
                    "family": f["family"], "model_id": f["latest_id"],
                    "model": display_name(rec["cli"], f["family"]), "effort": EFFORT, "auth": rec["auth"],
                    "label": f["label"]})
    return out


def detect_agents(slots: int = 3) -> dict:
    with ThreadPoolExecutor(max_workers=len(CANDIDATES)) as pool:
        agents = list(pool.map(_detect_one, CANDIDATES))
    for a in agents:
        a["families"] = family_records(a["cli"], a["models"]) if a["installed"] else []
    sug = suggest(agents, slots)
    return {"agents": agents, "suggestion": sug, "effort": EFFORT}


# ---------- resolve a label ----------

_CLI_WORDS = {"claude": "claude", "anthropic": "claude", "codex": "codex", "openai": "codex", "gpt": "codex",
              "agy": "agy", "antigravity": "agy", "gemini": "agy", "google": "agy"}
_FILLER = {"effort", "reasoning", "model", "default", "latest", "version", "v", "via", "cli", "code", "with", "the"}
_BRAND_WORDS = {"claude", "gpt", "gemini"}


class Resolver:
    """Looks each CLI up at most once, so one command that resolves many labels (round new)
    runs each model list once."""

    def __init__(self) -> None:
        self._seen: Dict[str, Tuple[Optional[str], Optional[List[dict]], str]] = {}

    def lookup(self, cli: str) -> Tuple[Optional[str], Optional[List[dict]], str]:
        """(executable or None, listed models or None, note)."""
        if cli not in self._seen:
            exe = shutil.which(cli)
            models, note = None, ""
            if exe and cli in LISTERS:
                models, _, note = LISTERS[cli](exe)
            self._seen[cli] = (exe, models, note)
        return self._seen[cli]

    def families(self, cli: str) -> List[str]:
        exe, models, _ = self.lookup(cli)
        if cli == "claude":
            return list(CLAUDE_FAMILIES)
        return list(model_families(cli, models)) if exe else []


def _family_key(family: str) -> str:
    return " ".join(w for w in family.lower().split() if w not in _BRAND_WORDS)


def resolve_label(label: str, resolver: Optional[Resolver] = None) -> dict:
    """"Anthropic Claude Sonnet (claude), effort medium", "hydrogen", "GPT-6.1-Sol", "Codex high" ->
    which CLI, model ID and effort to launch. Never substitutes another model: on any doubt
    the result has ok=False and the reason in `note`."""
    resolver = resolver or Resolver()
    r = {"label": label, "ok": False, "cli": None, "provider": None, "family": None, "version": None,
         "model_id": None, "model_name": None, "effort": EFFORT, "effort_in_model": False, "pinned": False,
         "note": ""}

    def fail(reason: str) -> dict:
        r["note"] = reason
        return r

    text = (label or "").lower()
    explicit = set()
    for pattern in (r"\(\s*(claude|codex|agy)\s*\)", r"\bvia\s+(claude|codex|agy)\b"):
        explicit.update(re.findall(pattern, text))
        text = re.sub(pattern, " ", text)
    # full Claude IDs write the version with a hyphen: claude-sonnet-5-5
    text = re.sub(r"\bclaude-(%s)-(\d{1,2})(?:-(\d{1,2}))?(?![\d])" % "|".join(f.lower() for f in CLAUDE_FAMILIES),
                  lambda m: "claude %s %s" % (m.group(1), ".".join(x for x in m.groups()[1:] if x)), text)
    tokens = re.findall(r"\d+(?:\.\d+)*|[a-z]+|[^\x00-\x7f]+", text)
    versions = {_version_key(t) for t in tokens if t[0] in "0123456789"}
    efforts = {t for t in tokens if t in EFFORTS}
    named = {_CLI_WORDS[t] for t in tokens if t in _CLI_WORDS}
    rest = [t for t in tokens if t[0] not in "0123456789" and t not in EFFORTS and t not in _CLI_WORDS
            and t not in _FILLER]
    if len(efforts) > 1:
        return fail("more than one effort named: %s" % ", ".join(sorted(efforts)))
    if efforts:
        r["effort"] = efforts.pop()
    if len(versions) > 1:
        return fail("more than one version number named")
    version = versions.pop() if versions else None
    r["pinned"] = version is not None
    wanted = " ".join(rest)

    chosen = explicit or named
    if len(chosen) > 1:
        return fail("ambiguous: names more than one CLI (%s)" % ", ".join(sorted(chosen)))
    if chosen:
        cli = chosen.pop()
    else:
        if not wanted:
            return fail("names no CLI, provider or model family")
        hits = [c["cli"] for c in CANDIDATES if wanted in [_family_key(f) for f in resolver.families(c["cli"])]]
        if not hits:
            return fail("no installed CLI offers a model family named \"%s\"" % wanted)
        if len(hits) > 1:
            return fail("ambiguous: \"%s\" is offered by %s" % (wanted, ", ".join(hits)))
        cli = hits[0]
    r.update(cli=cli, provider=PROVIDERS[cli])

    exe, models, lnote = resolver.lookup(cli)
    if not exe:
        return fail("%s is not installed (not on PATH)" % cli)
    families = resolver.families(cli)
    if not families:
        return fail("%s gave no model list%s" % (cli, (": " + lnote) if lnote else ""))
    notes = []
    if wanted:
        family = next((f for f in families if _family_key(f) == wanted), None)
        if not family:
            return fail("%s has no model family \"%s\" (it has: %s)" % (cli, wanted, ", ".join(families)))
    elif version is not None:
        return fail("a version number without a model family (%s has: %s)" % (cli, ", ".join(families)))
    else:
        family = families[0]
        notes.append("no model family named; using %s" % display_name(cli, family))
    r["family"] = family

    if cli == "claude":
        if version is None:
            r.update(model_id=family.lower(), model_name=display_name(cli, family))
        else:
            v = _version_text(version)
            r.update(version=v, model_id="claude-%s-%s" % (family.lower(), v.replace(".", "-")),
                     model_name="%s %s" % (display_name(cli, family), v))
            notes.append("claude lists no models, so this ID is not verified")
    else:
        entries = model_families(cli, models)[family]
        if version is None:
            same = _latest(entries)
        else:
            same = [e for e in entries if e["version"] == version]
            if not same:
                listed = sorted({e["version"] for e in entries}, reverse=True)
                return fail("%s has no version %s (listed: %s)" % (
                    family, _version_text(version), ", ".join(_version_text(v) for v in listed)))
        if cli == "agy":
            entry, vnote = _pick_variant(same, r["effort"])
            if vnote:
                notes.append(vnote)
            if entry["effort"]:
                r.update(effort=entry["effort"], effort_in_model=True)
        else:
            entry = same[0]
        r.update(version=_version_text(entry["version"]), model_id=entry["id"], model_name=entry["name"])
    r.update(ok=True, note="; ".join(notes))
    return r


def resolve_line(r: dict) -> str:
    """One line for a successful resolution: `claude  sonnet  effort medium  (Anthropic Claude Sonnet, latest)`."""
    name = display_name(r["cli"], r["family"])
    if r["pinned"]:
        name += " " + r["version"]
    return "%s  %s  effort %s  (%s %s, %s)" % (
        r["cli"], r["model_id"], r["effort"], r["provider"], name, "pinned" if r["pinned"] else "latest")
