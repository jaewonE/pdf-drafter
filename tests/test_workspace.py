"""init, page, round, prompt, select, feedback, inplace/history, status, migrate (no rendering)."""
from __future__ import annotations

import json
import subprocess
import sys
import unittest

from helpers import DRAFTER_PY, WorkspaceCase, run


class InitTest(WorkspaceCase):
    def test_layout(self) -> None:
        for rel in ("drafter.json", "state.json", "shared/styles/tokens.css", "shared/styles/base.css",
                    "rules/README.md", ".gitignore", "pages/s01/BRIEF.md", "pages/s01/refs", "pages/s01/attempts"):
            self.assertTrue((self.ws / rel).exists(), rel)
        cfg = json.loads(self.read("drafter.json"))
        self.assertEqual(cfg["format_version"], 2)
        self.assertEqual(cfg["size"], {"width": 1920, "height": 1080})
        self.assertEqual(cfg["decks"]["main"]["pages"], ["s01"])
        self.assertIn("--page-w: 1920px", self.read("shared/styles/tokens.css"))
        self.assertIn(".drafter/", self.read(".gitignore").splitlines())

    def test_written_files_are_not_private(self) -> None:
        """Atomic writes use mkstemp (0600); files must end up with normal permissions."""
        import os
        import stat
        mask = os.umask(0)
        os.umask(mask)
        for rel in ("drafter.json", "state.json", "pages/s01/BRIEF.md"):
            mode = stat.S_IMODE((self.ws / rel).stat().st_mode)
            self.assertEqual(mode, 0o666 & ~mask, rel)

    def test_init_refuses_existing(self) -> None:
        data = self.cli("init", expect=2)
        self.assertFalse(data["ok"])

    def test_sizes(self) -> None:
        for size, wh in (("a4", (794, 1123)), ("letter", (816, 1056)), ("800x600", (800, 600))):
            d = self.tmp / size.replace(":", "")
            d.mkdir()
            code, data, out = run(d, "init", "--size", size)
            self.assertEqual(code, 0, out)
            self.assertEqual((data["size"]["width"], data["size"]["height"]), wh)
        code, _, _ = run(self.tmp, "init", "--size", "huge", "--dir", str(self.tmp / "bad"))
        self.assertEqual(code, 2)

    def test_format_version_mismatch(self) -> None:
        cfg = json.loads(self.read("drafter.json"))
        cfg["format_version"] = 0
        (self.ws / "drafter.json").write_text(json.dumps(cfg))
        data = self.cli("status", expect=2)
        self.assertIn("migrate", data["error"])

    def test_migrate_noop(self) -> None:
        data = self.cli("migrate")
        self.assertFalse(data["changed"])

    def test_no_workspace(self) -> None:
        code, data, _ = run(self.tmp, "status")
        self.assertEqual(code, 2)

    def test_workspace_found_from_subfolder(self) -> None:
        code, data, out = run(self.ws / "pages" / "s01", "page", "list")
        self.assertEqual(code, 0, out)
        self.assertEqual(data["pages"][0]["page"], "s01")


class PageTest(WorkspaceCase):
    def test_add_and_list(self) -> None:
        self.cli("page", "add", "p01", "Problem")
        data = self.cli("page", "list")
        ids = [p["page"] for p in data["pages"]]
        self.assertEqual(sorted(ids), ["p01", "s01"])
        cfg = json.loads(self.read("drafter.json"))
        self.assertIn("p", cfg["groups"])
        self.assertEqual(data["pages"][[p["page"] for p in data["pages"]].index("p01")]["title"], "Problem")

    def test_bad_ids(self) -> None:
        for bad in ("S01", "s1", "s001", "1s", "s-01"):
            self.cli("page", "add", bad, "x", expect=2)
        self.cli("page", "add", "s01", "dup", expect=2)


class RoundTest(WorkspaceCase):
    def test_round_new_blank(self) -> None:
        data = self.cli("round", "new", "s01", "--slots", "3")
        self.assertEqual(data["round"], 1)
        self.assertEqual(data["attempts"], ["r01-a", "r01-b", "r01-c"])
        for a in data["attempts"]:
            d = self.attempt("s01", a)
            for f in ("index.html", "page.css", "meta.json", "PROMPT.md"):
                self.assertTrue((d / f).exists(), "%s/%s" % (a, f))
            m = self.meta("s01", a)
            self.assertEqual(m["status"], "pending")
            self.assertEqual((m["round"], m["slot"], m["variant"], m["parent"]), (1, a[-1], None, None))
        brief = self.read("pages/s01/BRIEF.md")
        self.assertEqual(brief.count("## Round 1"), 1)  # template section reused, not duplicated
        self.assertIn("| r01-c |", brief)

    def test_parent_copy_refs_and_feedback(self) -> None:
        self.cli("round", "new", "s01", "--slots", "2")
        (self.attempt("s01", "r01-a") / "index.html").write_text("<p>parent</p>")
        (self.attempt("s01", "r01-a") / "assets" / "x.txt").write_text("asset")
        self.cli("feedback", "add", "s01", "r01-a", "Move the title up\nand make it bold")
        self.cli("feedback", "add", "s01", "r01-b", "dismiss me")
        fb = self.cli("feedback", "list", "--open")["feedback"]
        self.assertEqual([f["id"] for f in fb], ["f0001", "f0002"])
        self.cli("feedback", "dismiss", "f0002")
        data = self.cli("round", "new", "s01", "--slots", "2", "--parent", "r01-a", "--ref", "r01-b")
        self.assertEqual(data["attempts"], ["r02-a", "r02-b"])
        self.assertEqual(data["feedback_applied"], ["f0001"])
        self.assertEqual((self.attempt("s01", "r02-b") / "index.html").read_text(), "<p>parent</p>")
        self.assertTrue((self.attempt("s01", "r02-b") / "assets" / "x.txt").is_file())
        m = self.meta("s01", "r02-a")
        self.assertEqual((m["parent"], m["refs"]), ("r01-a", ["r01-b"]))
        brief = self.read("pages/s01/BRIEF.md")
        self.assertIn("## Round 2", brief)
        self.assertIn("> Move the title up\n> and make it bold", brief)
        self.assertNotIn("dismiss me", brief)
        st = self.state()
        f1 = [f for f in st["feedback"] if f["id"] == "f0001"][0]
        self.assertEqual((f1["status"], f1["applied_in"]), ("applied", "r02"))
        prompt = self.cli("prompt", "s01", "r02-a")["prompt"]
        self.assertIn("Base: r01-a", prompt)
        self.assertIn(str(DRAFTER_PY), prompt)
        self.assertIn("Do not open rendered images", prompt)
        self.assertIn(str(self.attempt("s01", "r01-b")), prompt)

    def test_unknown_parent(self) -> None:
        self.cli("round", "new", "s01", "--parent", "r09-a", expect=2)
        self.cli("round", "new", "s99", expect=2)

    def test_variant(self) -> None:
        self.cli("round", "new", "s01", "--slots", "1")
        data = self.cli("round", "new", "s01", "--variant", "full", "--from", "r01-a")
        self.assertEqual(data["attempt"], "r01-a-full")
        m = self.meta("s01", "r01-a-full")
        self.assertEqual((m["variant"], m["parent"], m["slot"]), ("full", "r01-a", "a"))
        self.cli("round", "new", "s01", "--variant", "full", "--from", "r01-a", expect=2)
        self.cli("round", "new", "s01", "--variant", "Bad_Name", "--from", "r01-a", expect=2)
        # next round number ignores variants
        self.assertEqual(self.cli("round", "new", "s01", "--slots", "1")["round"], 2)

    def test_append_slots_to_round(self) -> None:
        self.cli("round", "new", "s01", "--slots", "2")
        data = self.cli("round", "new", "s01", "--slots", "2", "--round", "1")
        self.assertEqual(data["attempts"], ["r01-c", "r01-d"])
        self.assertIn("| r01-d |", self.read("pages/s01/BRIEF.md"))

    def test_concurrent_round_new(self) -> None:
        """Two processes starting a round at the same time never share a slot."""
        procs = [subprocess.Popen([sys.executable, str(DRAFTER_PY), "round", "new", "s01", "--slots", "3", "--json"],
                                  cwd=str(self.ws), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                 for _ in range(4)]
        made = []
        for p in procs:
            out, err = p.communicate(timeout=120)
            self.assertEqual(p.returncode, 0, err)
            made += json.loads(out)["attempts"]
        self.assertEqual(len(made), 12)
        self.assertEqual(len(set(made)), 12)
        # same explicit round from several processes: distinct slots
        self.cli("round", "new", "s01", "--slots", "1", "--round", "9")
        procs = [subprocess.Popen([sys.executable, str(DRAFTER_PY), "round", "new", "s01", "--slots", "2",
                                   "--round", "9", "--json"],
                                  cwd=str(self.ws), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                 for _ in range(3)]
        made = []
        for p in procs:
            out, err = p.communicate(timeout=120)
            self.assertEqual(p.returncode, 0, err)
            made += json.loads(out)["attempts"]
        self.assertEqual(sorted(made), ["r09-b", "r09-c", "r09-d", "r09-e", "r09-f", "r09-g"])


class SelectFeedbackTest(WorkspaceCase):
    def setUp(self) -> None:
        super().setUp()
        self.cli("round", "new", "s01", "--slots", "3")

    def test_select_supersede(self) -> None:
        self.cli("select", "s01", "r01-a", "--note", "first")
        data = self.cli("select", "s01", "r01-b")
        self.assertEqual(data["superseded"], "r01-a")
        st = self.state()
        self.assertEqual(st["selections"]["s01"]["attempt"], "r01-b")
        self.assertEqual(st["superseded"]["s01"], ["r01-a"])
        # re-selecting a superseded attempt removes it from superseded
        self.cli("select", "s01", "r01-a")
        st = self.state()
        self.assertEqual(st["superseded"]["s01"], ["r01-b"])
        self.cli("unselect", "s01")
        self.assertNotIn("s01", self.state()["selections"])
        self.cli("unselect", "s01", expect=2)
        self.cli("select", "s01", "r05-z", expect=2)

    def test_feedback_errors(self) -> None:
        self.cli("feedback", "add", "s01", "r01-a", "  ", expect=2)
        self.cli("feedback", "dismiss", "f9999", expect=2)
        self.cli("feedback", "add", "s01", "r01-a", "ok")
        self.cli("feedback", "dismiss", "f0001")
        self.cli("feedback", "dismiss", "f0001", expect=2)

    def test_state_concurrent_writes(self) -> None:
        procs = [subprocess.Popen([sys.executable, str(DRAFTER_PY), "feedback", "add", "s01", "r01-a", "note %d" % i],
                                  cwd=str(self.ws), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                 for i in range(8)]
        for p in procs:
            p.communicate(timeout=120)
            self.assertEqual(p.returncode, 0)
        ids = [f["id"] for f in self.state()["feedback"]]
        self.assertEqual(len(ids), 8)
        self.assertEqual(len(set(ids)), 8)

    def test_status(self) -> None:
        self.cli("select", "s01", "r01-c")
        data = self.cli("status")
        self.assertEqual(data["pages"][0]["selected"], "r01-c")
        data = self.cli("status", "s01")
        self.assertEqual([a["id"] for a in data["attempts"]], ["r01-a", "r01-b", "r01-c"])


class HistoryTest(WorkspaceCase):
    def test_inplace_and_restore(self) -> None:
        self.cli("round", "new", "s01", "--slots", "1")
        page_css = self.attempt("s01", "r01-a") / "page.css"
        page_css.write_text("/* v1 */")
        self.cli("inplace", "s01", "r01-a", expect=2)  # --reason is required
        snap = self.cli("inplace", "s01", "r01-a", "--reason", "user: edit in place")
        self.assertTrue((self.ws / snap["snapshot"] / "page.css").read_text() == "/* v1 */")
        page_css.write_text("/* v2 */")
        hist = self.cli("history", "s01", "r01-a")["history"]
        self.assertEqual(len(hist), 1)
        self.assertEqual(hist[0]["reason"], "user: edit in place")
        self.cli("history", "s01", "r01-a", "--restore", "nope", expect=2)
        r = self.cli("history", "s01", "r01-a", "--restore", hist[0]["stamp"])
        self.assertEqual(page_css.read_text(), "/* v1 */")
        self.assertEqual((self.ws / r["saved_current_as"] / "page.css").read_text(), "/* v2 */")
        hist = self.cli("history", "s01", "r01-a")["history"]
        self.assertEqual(len(hist), 2)
        self.assertEqual(hist[0]["reason"], "user: edit in place")
        # .history is never listed as an attempt
        data = self.cli("status", "s01")
        self.assertEqual([a["id"] for a in data["attempts"]], ["r01-a"])
        st = self.state()
        self.assertEqual(st["history"][0]["attempt"], "s01/r01-a")


class UsageTest(WorkspaceCase):
    def test_usage_errors_exit_2(self) -> None:
        for args in (("bogus",), ("round",), ("build",), ("build", "--all", "--selected"), ("feedback",),
                     ("export", "png", "--out", "x")):
            code, data, out = run(self.ws, *args)
            self.assertEqual(code, 2, "%s: %s" % (args, out))
            self.assertFalse(data.get("ok", True), args)

    def test_human_output(self) -> None:
        code, _, out = run(self.ws, "page", "list", as_json=False)
        self.assertEqual(code, 0)
        self.assertIn("s01", out)



class RoundDefaultsTest(WorkspaceCase):
    """DESIGN §12.6: round_defaults, `defaults`, round new without --slots, --producer."""

    def config(self) -> dict:
        return json.loads(self.read("drafter.json"))

    def test_no_defaults_needs_slots(self) -> None:
        self.assertNotIn("round_defaults", self.config())  # init does not set them
        code, data, out = run(self.ws, "round", "new", "s01")
        self.assertEqual(code, 2)
        self.assertIn("defaults --slots", data["error"])
        self.assertFalse((self.ws / "pages" / "s01" / "attempts" / "r01-a").exists())
        shown = self.cli("defaults")
        self.assertIsNone(shown["round_defaults"])
        self.assertFalse(shown["changed"])

    def test_defaults_and_overrides(self) -> None:
        d = self.cli("defaults", "--slots", "3", "--producer", "a=Claude Sonnet medium",
                     "--producer", "b=Codex sol | high", "--producer", "c=Gemini via agy")
        self.assertTrue(d["changed"])
        self.assertEqual(self.config()["round_defaults"], {
            "slots": 3, "producers": {"a": "Claude Sonnet medium", "b": "Codex sol | high", "c": "Gemini via agy"}})
        r = self.cli("round", "new", "s01", "--no-resolve")
        self.assertEqual(r["attempts"], ["r01-a", "r01-b", "r01-c"])
        self.assertTrue(r["slots_from_defaults"])
        self.assertEqual(self.meta("s01", "r01-a")["assigned_producer"], "Claude Sonnet medium")
        self.assertEqual(self.meta("s01", "r01-c")["assigned_producer"], "Gemini via agy")
        brief = self.read("pages/s01/BRIEF.md")
        self.assertIn("| r01-a | Claude Sonnet medium | |", brief)
        self.assertIn("| r01-b | Codex sol \\| high | |", brief)
        # this round only: 2 slots, slot a overridden, slot b cleared
        r = self.cli("round", "new", "s01", "--slots", "2", "--producer", "a=Opus", "--producer", "b=",
                     "--no-resolve")
        self.assertEqual(r["producers"], {"r02-a": "Opus", "r02-b": None})
        self.assertIsNone(self.meta("s01", "r02-b")["assigned_producer"])
        self.assertIn("| r02-a | Opus | |", self.read("pages/s01/BRIEF.md"))
        self.assertEqual(self.config()["round_defaults"]["producers"]["a"], "Claude Sonnet medium")
        # extra slots beyond the defaults have no producer; build-time meta validation accepts the field
        r = self.cli("round", "new", "s01", "--slots", "4", "--no-resolve")
        self.assertIsNone(self.meta("s01", "r03-d")["assigned_producer"])
        from drafter.workspace import validate_meta
        self.assertEqual(validate_meta(self.meta("s01", "r03-a"), "s01", "r03-a"), [])
        # variant: producer only when given
        v = self.cli("round", "new", "s01", "--variant", "full", "--from", "r01-a", "--producer", "a=Opus",
                     "--no-resolve")
        self.assertEqual(self.meta("s01", "r01-a-full")["assigned_producer"], "Opus")
        self.cli("round", "new", "s01", "--variant", "x", "--from", "r01-a", "--slots", "2", expect=2)
        # update and clear
        self.cli("defaults", "--producer", "b=")
        self.assertNotIn("b", self.config()["round_defaults"]["producers"])
        self.cli("defaults", "--slots", "0", expect=2)
        self.cli("defaults", "--producer", "ab=x", expect=2)
        self.cli("defaults", "--producer", "noequals", expect=2)
        self.cli("defaults", "--clear")
        self.assertNotIn("round_defaults", self.config())
        self.cli("round", "new", "s01", expect=2)

    def test_invalid_config(self) -> None:
        cfg = self.config()
        cfg["round_defaults"] = {"slots": "three"}
        (self.ws / "drafter.json").write_text(json.dumps(cfg))
        self.cli("page", "list", expect=2)


if __name__ == "__main__":
    unittest.main()
