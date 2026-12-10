"""`drafter agents` with fake claude/codex/agy executables on PATH (the real CLIs are never run)."""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from typing import Dict, Optional, Tuple

from helpers import DRAFTER_PY, WorkspaceCase, run

SECRET_EMAIL = "someone@example.com"
SECRET_ORG = "Secret Org Name"
SECRET_TOKEN = "sk-fake-token-123456"

CLAUDE_OK = """#!/bin/sh
case "$*" in
  "--version") echo "2.1.339 (Claude Code)";;
  "auth status --json") printf '{"loggedIn": true, "authMethod": "claude.ai", "email": "%s", "orgName": "%s"}\\n';;
  *) echo "unexpected: $*" >&2; exit 9;;
esac
""" % (SECRET_EMAIL, SECRET_ORG)

CLAUDE_LOGGED_OUT = """#!/bin/sh
case "$*" in
  "--version") echo "2.0.1 (Claude Code)";;
  "auth status --json") echo '{"loggedIn": false}'; exit 1;;
  *) exit 9;;
esac
"""

CODEX_MODELS = json.dumps({"models": [
    {"slug": "gpt-hidden", "display_name": "GPT-Hidden", "visibility": "hide", "priority": 0},
    {"slug": "gpt-5.6-luna", "display_name": "GPT-5.6-Luna", "visibility": "list", "priority": 11},
    {"slug": "gpt-6-luna", "display_name": "GPT-6-Luna", "visibility": "list", "priority": 8},
    {"slug": "gpt-6.2-sol", "display_name": "GPT-6.2-Sol", "visibility": "list", "priority": 1},
    {"slug": "gpt-6-astra", "display_name": "GPT-6-Astra", "visibility": "list", "priority": 6},
    {"slug": "gpt-6.2-astra", "display_name": "GPT-6.2-Astra", "visibility": "list", "priority": 2},
    {"slug": "gpt-6.1-terra", "display_name": "GPT-6.1 Terra", "visibility": "list", "priority": 3},
    {"slug": "gpt-6.1-sol", "display_name": "GPT-6.1-Sol", "visibility": "list", "priority": 5},
]})

CODEX_OK = """#!/bin/sh
case "$*" in
  "--version") echo "codex-cli 0.174.0";;
  "login status") echo "Logged in using ChatGPT (%s)" >&2;;
  "debug models") cat <<'EOF'
%s
EOF
;;
  *) exit 9;;
esac
""" % (SECRET_TOKEN, CODEX_MODELS)

CODEX_LOGGED_OUT = """#!/bin/sh
case "$*" in
  "--version") echo "codex-cli 0.100.0";;
  "login status") echo "Not logged in"; exit 1;;
  "debug models") echo '{"models": []}';;
  *) exit 9;;
esac
"""

AGY_OK = """#!/bin/sh
case "$*" in
  "--version") echo "1.5.26";;
  "models") echo "Fetching available models..."
    printf 'gemini-4-neon-high\\tGemini 4 Neon (High)\\n'
    printf 'gemini-4-neon-medium\\tGemini 4 Neon (Medium)\\n'
    printf 'gemini-4-carbon-medium\\tGemini 4 Carbon (Medium)\\n'
    printf 'gemini-4-hydrogen-high\\tGemini 4 Hydrogen (High)\\n'
    printf 'gemini-4-hydrogen-medium\\tGemini 4 Hydrogen (Medium)\\n'
    printf 'gemini-3.5-hydrogen-medium\\tGemini 3.5 Hydrogen (Medium)\\n'
    printf 'gemini-5-argon-high\\tGemini 5 Argon (High)\\n'
    printf 'gemini-pro-orchestrator-neon\\tOrchestrator (Neon)\\n'
    printf 'claude-opus-5-5-medium\\tClaude Opus 5.5 (Medium)\\n';;
  *) exit 9;;
esac
"""

AGY_NO_MODELS = """#!/bin/sh
case "$*" in
  "--version") echo "1.0.0";;
  "models") echo "error: could not fetch" >&2; exit 1;;
  *) exit 9;;
esac
"""

SLOW = """#!/bin/sh
sleep 5
echo "1.0.0"
"""


class AgentsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="drafter-agents-")).resolve()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        # a shell function or alias named like a CLI is not visible to a subprocess anyway;
        # PATH holds only the fake folder and the system folders (sh, sleep, cat, printf).
        self.path = os.pathsep.join([str(self.bin), "/usr/bin", "/bin"])

    def tearDown(self) -> None:
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def fake(self, name: str, script: str) -> None:
        p = self.bin / name
        p.write_text(script, encoding="utf-8")
        p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    def agents(self, *args: str, as_json: bool = True, env: Optional[Dict[str, str]] = None) -> Tuple[int, dict, str]:
        e = dict(os.environ)
        e["PATH"] = self.path
        e.update(env or {})
        cmd = [sys.executable, str(DRAFTER_PY), "agents"] + list(args) + (["--json"] if as_json else [])
        p = subprocess.run(cmd, cwd=str(self.tmp), capture_output=True, text=True, timeout=120, env=e)
        data = json.loads(p.stdout) if as_json else {}
        return p.returncode, data, p.stdout + p.stderr

    def by_cli(self, data: dict) -> Dict[str, dict]:
        return {a["cli"]: a for a in data["agents"]}

    def test_all_installed(self) -> None:
        self.fake("claude", CLAUDE_OK)
        self.fake("codex", CODEX_OK)
        self.fake("agy", AGY_OK)
        code, data, out = self.agents()
        self.assertEqual(code, 0, out)
        self.assertTrue(data["ok"])
        self.assertEqual(data["effort"], "medium")
        a = self.by_cli(data)
        self.assertEqual([x["cli"] for x in data["agents"]], ["claude", "codex", "agy"])

        c = a["claude"]
        self.assertTrue(c["installed"])
        self.assertEqual(c["provider"], "Anthropic")
        self.assertEqual(c["version"], "2.1.339")
        self.assertEqual(c["auth"], "ok")
        self.assertIsNone(c["models"])
        self.assertEqual(c["models_source"], "static aliases")
        self.assertEqual([f["family"] for f in c["families"]], ["Sonnet", "Opus", "Haiku"])
        self.assertEqual(c["families"][0]["latest_id"], "sonnet")

        x = a["codex"]
        self.assertEqual(x["version"], "0.174.0")
        self.assertEqual(x["auth"], "ok")
        self.assertEqual(x["models_source"], "codex debug models")
        self.assertEqual(x["models"][0]["id"], "gpt-6.2-sol")  # hidden dropped, by priority
        self.assertEqual([(f["family"], f["latest_version"], f["latest_id"]) for f in x["families"]], [
            ("GPT Sol", "6.2", "gpt-6.2-sol"), ("GPT Astra", "6.2", "gpt-6.2-astra"),
            ("GPT Terra", "6.1", "gpt-6.1-terra"), ("GPT Luna", "6", "gpt-6-luna")])

        g = a["agy"]
        self.assertEqual(g["version"], "1.5.26")
        self.assertEqual(g["auth"], "unknown")
        self.assertEqual(g["models_source"], "agy models")
        self.assertEqual({m["id"]: m["provider"] for m in g["models"]}["claude-opus-5-5-medium"], "Anthropic")
        fams = {f["family"]: f for f in g["families"]}
        # Claude through agy and names without a version are not agy families
        self.assertEqual(list(fams), ["Gemini Neon", "Gemini Carbon", "Gemini Hydrogen", "Gemini Argon"])
        self.assertEqual(fams["Gemini Hydrogen"]["latest_version"], "4")
        self.assertEqual(fams["Gemini Hydrogen"]["latest_id"], "gemini-4-hydrogen-medium")
        self.assertEqual(fams["Gemini Hydrogen"]["ids_by_effort"],
                         {"high": "gemini-4-hydrogen-high", "medium": "gemini-4-hydrogen-medium"})

        labels = [s["label"] for s in data["suggestion"]]
        self.assertEqual(labels, [
            "Anthropic Claude Sonnet (claude), effort medium",
            "OpenAI GPT Sol (codex), effort medium",
            "Google Gemini Neon (agy), effort medium",
        ])
        self.assertEqual([s["slot"] for s in data["suggestion"]], ["a", "b", "c"])
        self.assertEqual(data["suggestion"][2]["model_id"], "gemini-4-neon-medium")
        self.assertEqual(data["suggestion"][0]["model_id"], "sonnet")
        self.assertEqual(data["suggestion"][1]["model_id"], "gpt-6.2-sol")

        # no sensitive text from the auth commands, in JSON or text output
        code, _, text = self.agents(as_json=False)
        self.assertEqual(code, 0, text)
        for blob in (out, text):
            for secret in (SECRET_EMAIL, SECRET_ORG, SECRET_TOKEN):
                self.assertNotIn(secret, blob)
        self.assertIn("a: Anthropic Claude Sonnet (claude), effort medium", text)
        self.assertIn("families: GPT Sol, GPT Astra, GPT Terra, GPT Luna", text)
        self.assertNotIn("6.2", text.split("suggestion")[1])
        self.assertIn("[auth unknown]", text)

    def test_more_slots_rotate_models(self) -> None:
        self.fake("codex", CODEX_OK)
        self.fake("agy", AGY_OK)
        code, data, out = self.agents("--slots", "5")
        self.assertEqual(code, 0, out)
        self.assertEqual([s["label"] for s in data["suggestion"]], [
            "OpenAI GPT Sol (codex), effort medium",       # auth ok comes first
            "Google Gemini Neon (agy), effort medium",
            "OpenAI GPT Astra (codex), effort medium",
            "Google Gemini Carbon (agy), effort medium",    # one entry per family, Claude via agy skipped
            "OpenAI GPT Terra (codex), effort medium",
        ])
        self.assertFalse(self.by_cli(data)["claude"]["installed"])

    def test_logged_out_is_skipped(self) -> None:
        self.fake("claude", CLAUDE_LOGGED_OUT)
        self.fake("codex", CODEX_LOGGED_OUT)
        self.fake("agy", AGY_NO_MODELS)
        code, data, out = self.agents()
        self.assertEqual(code, 0, out)
        a = self.by_cli(data)
        self.assertEqual(a["claude"]["auth"], "missing")
        self.assertEqual(a["codex"]["auth"], "missing")
        self.assertEqual(a["codex"]["models"], None)  # empty catalog is not a model list
        self.assertIsNone(a["agy"]["models"])
        self.assertEqual(a["agy"]["models_source"], "unknown")
        self.assertEqual(data["suggestion"], [])  # agy lists no model: no "default model" option

    def test_none_installed(self) -> None:
        code, data, out = self.agents()
        self.assertEqual(code, 0, out)
        self.assertTrue(all(not a["installed"] and a["auth"] == "missing" for a in data["agents"]))
        self.assertEqual(data["suggestion"], [])
        code, _, text = self.agents(as_json=False)
        self.assertIn("no usable agent CLI found", text)

    def test_timeout_and_bad_output(self) -> None:
        self.fake("claude", SLOW)
        self.fake("codex", "#!/bin/sh\necho garbage\n")
        code, data, out = self.agents(env={"PDF_DRAFTER_AGENT_TIMEOUT": "1"})
        self.assertEqual(code, 0, out)
        a = self.by_cli(data)
        self.assertIsNone(a["claude"]["version"])
        self.assertEqual(a["claude"]["auth"], "unknown")
        self.assertTrue(any("timed out" in n for n in a["claude"]["notes"]))
        self.assertIsNone(a["codex"]["version"])
        self.assertEqual(a["codex"]["auth"], "unknown")
        self.assertIsNone(a["codex"]["models"])

    def test_not_executable_and_bad_slots(self) -> None:
        p = self.bin / "codex"
        p.write_text(CODEX_OK, encoding="utf-8")  # no x bit: shutil.which ignores it
        code, data, out = self.agents()
        self.assertFalse(self.by_cli(data)["codex"]["installed"])
        code, data, out = self.agents("--slots", "0")
        self.assertEqual(code, 2, out)
        self.assertFalse(data["ok"])

    def test_claude_suggestions(self) -> None:
        self.fake("claude", CLAUDE_OK)
        code, data, out = self.agents()
        self.assertEqual(code, 0, out)
        self.assertEqual([s["family"] for s in data["suggestion"]], ["Sonnet", "Opus", "Sonnet"])

    # ---------- agents resolve ----------

    def resolve(self, label: str, expect: int = 0) -> dict:
        code, data, out = self.agents("resolve", label)
        self.assertEqual(code, expect, "%s\n%s" % (label, out))
        for secret in (SECRET_EMAIL, SECRET_ORG, SECRET_TOKEN):
            self.assertNotIn(secret, out)
        return data

    def install_all(self) -> None:
        self.fake("claude", CLAUDE_OK)
        self.fake("codex", CODEX_OK)
        self.fake("agy", AGY_OK)

    def test_resolve_loose_input(self) -> None:
        self.install_all()
        # label -> (cli, model ID, effort, pinned)
        cases = {
            "sonnet": ("claude", "sonnet", "medium", False),
            "Claude Sonnet medium": ("claude", "sonnet", "medium", False),
            "Anthropic Claude Opus (claude), effort high": ("claude", "opus", "high", False),
            "Sonnet 5.5": ("claude", "claude-sonnet-5-5", "medium", True),
            "claude-sonnet-5-5": ("claude", "claude-sonnet-5-5", "medium", True),
            "hydrogen medium": ("agy", "gemini-4-hydrogen-medium", "medium", False),
            "Google Gemini Hydrogen (agy), effort medium": ("agy", "gemini-4-hydrogen-medium", "medium", False),
            "Gemini 4 Hydrogen": ("agy", "gemini-4-hydrogen-medium", "medium", True),
            "Gemini 3.5 Hydrogen": ("agy", "gemini-3.5-hydrogen-medium", "medium", True),
            "hydrogen high": ("agy", "gemini-4-hydrogen-high", "high", False),
            "gemini-4-hydrogen-high": ("agy", "gemini-4-hydrogen-high", "high", True),
            "Codex high": ("codex", "gpt-6.2-sol", "high", False),
            "OpenAI GPT Sol (codex), effort medium": ("codex", "gpt-6.2-sol", "medium", False),
            "GPT Terra": ("codex", "gpt-6.1-terra", "medium", False),
            "luna": ("codex", "gpt-6-luna", "medium", False),
            "GPT-6.1-Sol": ("codex", "gpt-6.1-sol", "medium", True),
        }
        for label, want in cases.items():
            r = self.resolve(label)
            self.assertEqual((r["cli"], r["model_id"], r["effort"], r["pinned"]), want, label)
            self.assertTrue(r["ok"])
            self.assertEqual(r["label"], label)
        r = self.resolve("hydrogen")
        self.assertTrue(r["effort_in_model"])
        self.assertEqual((r["family"], r["version"], r["provider"]), ("Gemini Hydrogen", "4", "Google"))
        self.assertFalse(self.resolve("GPT Sol")["effort_in_model"])
        self.assertIn("no model family named", self.resolve("Codex high")["note"])

    def test_resolve_missing_variant(self) -> None:
        self.install_all()
        r = self.resolve("argon")  # only a high variant is listed
        self.assertEqual((r["model_id"], r["effort"]), ("gemini-5-argon-high", "high"))
        self.assertIn("no medium variant", r["note"])

    def test_resolve_failures(self) -> None:
        self.fake("codex", CODEX_OK)
        self.fake("agy", AGY_OK)
        for label, reason in (
            ("sonnet", "claude is not installed"),
            ("GPT-9-Sol", "has no version 9"),
            ("GPT Nova", "no model family \"nova\""),
            ("Claude Sonnet (agy)", "no model family \"sonnet\""),
            ("GPT 6.1", "version number without a model family"),
            ("GPT Sol or Gemini Neon", "more than one CLI"),
            ("somebody", "no installed CLI offers"),
            ("high", "names no CLI"),
            ("GPT Sol low high", "more than one effort"),
        ):
            r = self.resolve(label, expect=2)
            self.assertFalse(r["ok"], label)
            self.assertIn(reason, r["error"], label)
            self.assertIsNone(r["model_id"], label)

    def test_resolve_text_output(self) -> None:
        self.install_all()
        code, _, text = self.agents("resolve", "sonnet", as_json=False)
        self.assertEqual(code, 0, text)
        self.assertEqual(text.strip(), "claude  sonnet  effort medium  (Anthropic Claude Sonnet, latest)")
        code, _, text = self.agents("resolve", "GPT-6.1-Sol", as_json=False)
        self.assertIn("(OpenAI GPT Sol 6.1, pinned)", text)
        code, _, text = self.agents("resolve", "nothing", as_json=False)
        self.assertEqual(code, 2)
        self.assertIn("cannot resolve", text)


class RoundResolveTest(WorkspaceCase):
    """`round new` records what each slot's producer label means (DESIGN §15)."""

    def setUp(self) -> None:
        super().setUp()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.calls = self.tmp / "calls"
        script = AGY_OK.replace("#!/bin/sh\n", "#!/bin/sh\necho \"$*\" >> '%s'\n" % self.calls)
        p = self.bin / "agy"
        p.write_text(script, encoding="utf-8")
        p.chmod(0o755)
        patcher = mock.patch.dict(os.environ, {"PATH": os.pathsep.join([str(self.bin), "/usr/bin", "/bin"])})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_round_new_records_resolution(self) -> None:
        r = self.cli("round", "new", "s01", "--slots", "4", "--producer", "a=Google Gemini Hydrogen (agy)",
                     "--producer", "b=neon high", "--producer", "c=Anthropic Claude Sonnet (claude)")
        a = self.meta("s01", "r01-a")["resolved_producer"]
        self.assertEqual((a["ok"], a["model_id"], a["effort"]), (True, "gemini-4-hydrogen-medium", "medium"))
        self.assertEqual(r["resolved"]["r01-b"]["model_id"], "gemini-4-neon-high")
        c = self.meta("s01", "r01-c")["resolved_producer"]  # claude is not on PATH: the round still starts
        self.assertFalse(c["ok"])
        self.assertIn("not installed", c["note"])
        self.assertIsNone(self.meta("s01", "r01-d")["resolved_producer"])
        self.assertIsNone(r["resolved"]["r01-d"])
        brief = self.read("pages/s01/BRIEF.md")
        self.assertIn("| r01-a | Google Gemini Hydrogen (agy) → gemini-4-hydrogen-medium, medium | |", brief)
        self.assertIn("| r01-c | Anthropic Claude Sonnet (claude) → not resolved | |", brief)
        self.assertIn("| r01-d |  | |", brief)
        self.assertEqual(self.calls.read_text().split(), ["models"])  # listed once for two slots

    def test_text_output_variant_and_no_resolve(self) -> None:
        code, _, text = run(self.ws, "round", "new", "s01", "--slots", "2", "--producer", "a=hydrogen",
                            "--producer", "b=sonnet", as_json=False)
        self.assertEqual(code, 0, text)
        self.assertIn("r01-a: agy  gemini-4-hydrogen-medium  effort medium  (Google Gemini Hydrogen, latest)", text)
        self.assertIn("warning: r01-b: cannot resolve \"sonnet\"", text)
        self.cli("round", "new", "s01", "--variant", "x", "--from", "r01-a", "--producer", "a=neon")
        self.assertEqual(self.meta("s01", "r01-a-x")["resolved_producer"]["model_id"], "gemini-4-neon-medium")
        self.calls.unlink()
        r = self.cli("round", "new", "s01", "--slots", "1", "--producer", "a=neon", "--no-resolve")
        self.assertIsNone(r["resolved"]["r02-a"])
        self.assertFalse(self.calls.exists())


if __name__ == "__main__":
    unittest.main()
