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
from typing import Dict, Optional, Tuple

from helpers import DRAFTER_PY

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
    {"slug": "gpt-6-luna", "display_name": "GPT-6-Luna", "visibility": "list", "priority": 5},
    {"slug": "gpt-6.2-sol", "display_name": "GPT-6.2-Sol", "visibility": "list", "priority": 1},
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
        self.assertEqual(c["models_source"], "unknown")

        x = a["codex"]
        self.assertEqual(x["version"], "0.174.0")
        self.assertEqual(x["auth"], "ok")
        self.assertEqual(x["models_source"], "codex debug models")
        self.assertEqual([m["id"] for m in x["models"]], ["gpt-6.2-sol", "gpt-6-luna"])  # hidden dropped, by priority

        g = a["agy"]
        self.assertEqual(g["version"], "1.5.26")
        self.assertEqual(g["auth"], "unknown")
        self.assertEqual(g["models_source"], "agy models")
        self.assertEqual(len(g["models"]), 4)
        self.assertEqual(g["models"][3]["provider"], "Anthropic")

        labels = [s["label"] for s in data["suggestion"]]
        self.assertEqual(labels, [
            "Anthropic default model (claude), effort medium",
            "OpenAI GPT-6.2-Sol (codex), effort medium",
            "Google Gemini 4 Neon (agy), effort medium",
        ])
        self.assertEqual([s["slot"] for s in data["suggestion"]], ["a", "b", "c"])
        self.assertEqual(data["suggestion"][2]["model_id"], "gemini-4-neon-medium")
        self.assertIsNone(data["suggestion"][0]["model_id"])

        # no sensitive text from the auth commands, in JSON or text output
        code, _, text = self.agents(as_json=False)
        self.assertEqual(code, 0, text)
        for blob in (out, text):
            for secret in (SECRET_EMAIL, SECRET_ORG, SECRET_TOKEN):
                self.assertNotIn(secret, blob)
        self.assertIn("a: Anthropic default model (claude), effort medium", text)
        self.assertIn("[auth unknown]", text)

    def test_more_slots_rotate_models(self) -> None:
        self.fake("codex", CODEX_OK)
        self.fake("agy", AGY_OK)
        code, data, out = self.agents("--slots", "5")
        self.assertEqual(code, 0, out)
        self.assertEqual([s["label"] for s in data["suggestion"]], [
            "OpenAI GPT-6.2-Sol (codex), effort medium",       # auth ok comes first
            "Google Gemini 4 Neon (agy), effort medium",
            "OpenAI GPT-6-Luna (codex), effort medium",
            "Google Gemini 4 Carbon (agy), effort medium",      # one model per family, Claude via agy skipped
            "OpenAI GPT-6.2-Sol (codex), effort medium",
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
        self.assertEqual(sorted({s["cli"] for s in data["suggestion"]}), ["agy"])
        self.assertEqual(data["suggestion"][0]["label"], "Google default model (agy), effort medium")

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


if __name__ == "__main__":
    unittest.main()
