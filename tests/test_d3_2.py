"""Tests for pdf-drafter d3.2: resident UI agent, roster, queue/wait, fonts, outdated, grid crop."""
from __future__ import annotations

import json
import shutil
import threading
import time
import unittest

from helpers import REPO, WorkspaceCase, can_render, run
from drafter import build, library, ref_inputs, roster, ui_requests
from drafter.workspace import Workspace


class RosterAndPromptTests(WorkspaceCase):
    def test_roster_set_list_clear_and_contact_render(self):
        # Empty roster
        code, _, out = run(self.ws, "roster", as_json=False)
        self.assertEqual(code, 0)
        self.assertIn("roster empty", out)
        self.assertEqual(self.cli("roster")["roster"], {})

        # Invalid role / template
        self.cli("roster", "set", "producer", "t1c1", expect=2)
        self.cli("roster", "set", "ui", "t1c9", "--contact", "hc send {address}", expect=2)

        # Set ui with contact template
        self.cli("roster", "set", "ui", "t1c9", "--contact", 'hc send {address} "{message}"')
        self.cli("roster", "set", "orchestrator", "t1cf")

        ws = Workspace.load(self.ws)
        self.assertEqual(
            roster.contact_line(ws, "ui", 'UI request #7 "urgent"'),
            'hc send t1c9 "UI request #7 \\"urgent\\""',
        )
        self.assertEqual(
            roster.contact_line(ws, "orchestrator", "hello"),
            "message t1cf by your host's means",
        )

        # Clear single role, then all
        self.cli("roster", "clear", "ui")
        self.assertNotIn("ui", self.cli("roster")["roster"])
        self.assertIn("orchestrator", self.cli("roster")["roster"])
        self.cli("roster", "clear")
        self.assertEqual(self.cli("roster")["roster"], {})

    def test_producer_prompt_uses_roster_and_rerenders_without_overwriting(self):
        self.cli("roster", "set", "ui", "t1c9", "--contact", 'hc send {address} "{message}"')
        self.cli("round", "new", "s01", "--slots", "1", "--no-resolve")
        prompt_file = self.attempt("s01", "r01-a") / "PROMPT.md"
        original = prompt_file.read_text(encoding="utf-8")
        self.assertIn('Then tell the UI agent: hc send t1c9 "UI request #<n> from <your address>"', original)
        self.assertNotIn("{{", original)

        # Change roster: PROMPT.md stays untouched, `drafter prompt` re-renders with new roster
        self.cli("roster", "set", "ui", "t2c8", "--contact", 'hc send {address} "{message}"')
        self.assertEqual(prompt_file.read_text(encoding="utf-8"), original)
        fresh = self.cli("prompt", "s01", "r01-a")["prompt"]
        self.assertIn('hc send t2c8 "UI request #<n> from <your address>"', fresh)
        self.assertEqual(prompt_file.read_text(encoding="utf-8"), original)

        # Clear ui, set orchestrator: fallback line includes orchestrator contact
        self.cli("roster", "clear", "ui")
        self.cli("roster", "set", "orchestrator", "t1cf", "--contact", 'hc send {address} "{message}"')
        fallback = self.cli("prompt", "s01", "r01-a")["prompt"]
        self.assertIn('(no UI agent address is registered): hc send t1cf "UI request #<n>"', fallback)

    def test_lib_prompt_session_with_common_and_out_guard(self):
        # Without roster
        sess = self.cli("lib", "prompt", "session")["prompt"]
        self.assertIn("You are the UI agent", sess)
        self.assertIn("How you work in this session", sess)
        self.assertIn("use the reply-to address with your host's messaging", sess)
        self.assertIn("(not registered: write your reply as your final message)", sess)
        self.assertNotIn("{{", sess)

        # With roster
        self.cli("roster", "set", "ui", "t1c9", "--contact", 'hc send {address} "{message}"')
        self.cli("roster", "set", "orchestrator", "t1cf", "--contact", 'hc send {address} "{message}"')
        sess2 = self.cli("lib", "prompt", "session")["prompt"]
        self.assertIn('contact: hc send {address} "{message}"', sess2)
        self.assertIn('Orchestrator: hc send t1cf "<message>"', sess2)

        # init omits ui-common.md by default, includes with --with-common
        init_plain = self.cli("lib", "prompt", "init")["prompt"]
        self.assertNotIn("You are the UI agent", init_plain)
        self.assertIn("## Task: build the first library", init_plain)
        init_full = self.cli("lib", "prompt", "init", "--with-common")["prompt"]
        self.assertIn("You are the UI agent", init_full)
        self.assertIn("## Task: build the first library", init_full)

        # --out inside library/ is rejected (exit 2); outside library/ succeeds
        self.cli("lib", "prompt", "init", "--out", str(self.ws / "library" / "PROMPT.md"), expect=2)
        out_file = self.ws / ".drafter" / "prompts" / "init.md"
        res = self.cli("lib", "prompt", "init", "--out", str(out_file))
        self.assertEqual(res["out"], str(out_file.resolve()))
        self.assertTrue(out_file.is_file())
        self.assertIn("## Task: build the first library", out_file.read_text(encoding="utf-8"))

    def test_request_id_normalization(self):
        self.assertEqual(ui_requests.normalize_request_id("7"), "0007")
        self.assertEqual(ui_requests.normalize_request_id("0007"), "0007")
        self.assertEqual(ui_requests.normalize_request_id("12345"), "12345")
        for bad in ("0", "-1", "abc", "", "0000"):
            with self.assertRaises(ui_requests.DrafterError) as ctx:
                ui_requests.normalize_request_id(bad)
            self.assertEqual(ctx.exception.code, 2)

    def test_lib_log_independent_readers(self):
        self.cli("lib", "snapshot", "--reason", "first change")
        orch1 = self.cli("lib", "log", "--since-last")["log"]
        self.assertIn("first change", orch1)
        self.assertEqual(self.cli("lib", "log", "--since-last")["log"], "")

        # ui reader has its own cursor and still sees "first change"
        ui1 = self.cli("lib", "log", "--since-last", "--reader", "ui")["log"]
        self.assertIn("first change", ui1)
        self.assertEqual(self.cli("lib", "log", "--since-last", "--reader", "ui")["log"], "")

        # Second change seen by both independently
        self.cli("lib", "snapshot", "--reason", "second change")
        self.assertIn("second change", self.cli("lib", "log", "--since-last", "--reader", "ui")["log"])
        self.assertIn("second change", self.cli("lib", "log", "--since-last", "--reader", "orchestrator")["log"])


class FontCheckAndSettingsTests(WorkspaceCase):
    def test_type3_fonts_config_and_judge(self):
        self.assertIs(self.cli("config", "get", "checks.type3_fonts")["value"], True)
        self.cli("config", "set", "checks.type3_fonts", "allow-outlines")
        self.assertEqual(self.cli("config", "get", "checks.type3_fonts")["value"], "allow-outlines")
        self.cli("config", "set", "checks.type3_fonts", "false")
        self.assertIs(self.cli("config", "get", "checks.type3_fonts")["value"], False)
        self.cli("config", "set", "checks.type3_fonts", "true")
        self.assertIs(self.cli("config", "get", "checks.type3_fonts")["value"], True)
        self.cli("config", "set", "checks.type3_fonts", "invalid", expect=2)

        render_ok = {"ok": True, "check": {"overflow": [], "min_font": [], "blur": [],
                                           "resources": [], "page_count": 1, "text_chars": 10}}
        insp_vec = {
            "pages": 1, "size_pt": [1440, 810], "text_chars": 10,
            "fonts": [{"name": "AppleSDGothicNeo", "subtype": "Type3", "embedded": True,
                       "type3_kind": "vector", "to_unicode": True}],
        }
        insp_bmp = {
            "pages": 1, "size_pt": [1440, 810], "text_chars": 10,
            "fonts": [{"name": "AppleColorEmoji", "subtype": "Type3", "embedded": True,
                       "type3_kind": "bitmap", "to_unicode": True}],
        }
        insp_nomap = {
            "pages": 1, "size_pt": [1440, 810], "text_chars": 10,
            "fonts": [{"name": "Mystery", "subtype": "Type3", "embedded": True,
                       "type3_kind": "vector", "to_unicode": False}],
        }

        # Default (true): vector Type 3 warns
        c_warn = build.judge({"type3_fonts": True}, [], render_ok, insp_vec, [], [], (1440, 810))
        self.assertEqual(c_warn["type3_fonts"]["status"], "warn")
        self.assertIn("allow-outlines", c_warn["type3_fonts"]["message"])

        # allow-outlines: vector Type 3 passes with info
        c_pass = build.judge({"type3_fonts": "allow-outlines"}, [], render_ok, insp_vec, [], [], (1440, 810))
        self.assertEqual(c_pass["type3_fonts"]["status"], "pass")
        self.assertEqual(c_pass["type3_fonts"]["items"], [])
        self.assertEqual(len(c_pass["type3_fonts"]["info"]), 1)

        # allow-outlines: bitmap Type 3 & missing ToUnicode still fail
        c_bmp = build.judge({"type3_fonts": "allow-outlines"}, [], render_ok, insp_bmp, [], [], (1440, 810))
        self.assertEqual(c_bmp["type3_fonts"]["status"], "fail")
        c_nomap = build.judge({"type3_fonts": "allow-outlines"}, [], render_ok, insp_nomap, [], [], (1440, 810))
        self.assertEqual(c_nomap["type3_fonts"]["status"], "fail")


@unittest.skipUnless(can_render(), "requires a Chromium browser")
class ResidentUIScenarioAndFeatureTests(WorkspaceCase):
    def setUp(self):
        super().setUp()
        shutil.copytree(REPO / "examples/minimal/library", self.ws / "library", dirs_exist_ok=True)
        self.cli("lib", "sheet")

    def _make_warning_draft(self, page="s01", attempt="r01-a"):
        demo = (REPO / "examples/minimal/pages/s01/attempts/r01-a/index.html").read_text(encoding="utf-8")
        self.write_attempt(page, attempt, demo, "p { color: #123456; }\n")
        built = self.cli("build", "%s/%s" % (page, attempt))
        self.assertEqual(built["checks"]["library"]["status"], "warn")
        return built

    def test_end_to_end_resident_ui_scenario(self):
        # 1. Register roster
        self.cli("roster", "set", "ui", "t1c9", "--contact", 'hc send {address} "{message}"')
        self.cli("roster", "set", "orchestrator", "t1cf", "--contact", 'hc send {address} "{message}"')

        # 2. Fresh round-end has nothing to do
        re0 = self.cli("lib", "prompt", "round-end")
        self.assertTrue(re0["nothing_to_do"])

        # 3. round new -> PROMPT.md carries UI contact
        self.cli("round", "new", "s01", "--slots", "2", "--no-resolve")
        p_a = (self.attempt("s01", "r01-a") / "PROMPT.md").read_text(encoding="utf-8")
        self.assertIn('hc send t1c9 "UI request #<n> from <your address>"', p_a)

        # 4. Build both drafts with warnings -> lib request --reply-to
        self._make_warning_draft("s01", "r01-a")
        self._make_warning_draft("s01", "r01-b")
        r1 = self.cli("lib", "request", "s01", "r01-a", "--reason", "Need accent card", "--reply-to", "t1c4")
        r2 = self.cli("lib", "request", "s01", "r01-b", "--reason", "Need subtle border", "--reply-to", "t1c5")
        self.assertEqual(r1["request"], "0001")
        self.assertEqual(r2["request"], "0002")
        self.assertIn("- Reply-to: t1c4", (self.ws / "library/requests/0001.md").read_text(encoding="utf-8"))

        # 5. lib queue shows both in ascending order
        code, _, q_out = run(self.ws, "lib", "queue", as_json=False)
        self.assertEqual(code, 0)
        q_lines = q_out.strip().splitlines()
        self.assertEqual(len(q_lines), 2)
        self.assertIn("#0001  s01/r01-a  reply-to t1c4  Need accent card", q_lines[0])
        self.assertIn("#0002  s01/r01-b  reply-to t1c5  Need subtle border", q_lines[1])

        # 6. lib prompt answer accepts unpadded "1" and fills reply-to
        ans_prompt = self.cli("lib", "prompt", "answer", "1")["prompt"]
        self.assertIn("Reply-to: t1c4", ans_prompt)
        self.assertIn("UI request #0001", ans_prompt)

        # 7. lib wait timeout -> exit 3; nonexistent -> exit 2
        code_to, _, err_to = run(self.ws, "lib", "wait", "1", "--timeout", "0.2", "--interval", "0.05", as_json=False)
        self.assertEqual(code_to, 3)
        self.assertIn("UI request #0001 unanswered after 0.2s", err_to)
        self.cli("lib", "wait", "999", "--timeout", "0.1", expect=2)

        # 8. lib wait in a thread returns as soon as lib answer runs (with unpadded "1")
        wait_result = {}

        def waiter():
            wait_result["res"] = run(self.ws, "lib", "wait", "1", "--timeout", "5", "--interval", "0.05", as_json=False)

        t = threading.Thread(target=waiter)
        t.start()
        time.sleep(0.15)
        code_ans, _, ans_out = run(
            self.ws, "lib", "answer", "1", "--action", "exception", "--note", "Allow one-off accent", as_json=False
        )
        self.assertEqual(code_ans, 0)
        self.assertIn("reply to: t1c4", ans_out)
        self.assertIn('reply: hc send t1c4 "UI request #0001 answered: exception"', ans_out)
        t.join(timeout=5)
        self.assertFalse(t.is_alive())
        w_code, _, w_out = wait_result["res"]
        self.assertEqual(w_code, 0)
        self.assertIn("Allow one-off accent", w_out)

        # Immediate return when already answered
        w_imm = self.cli("lib", "wait", "0001", "--timeout", "1")
        self.assertEqual(w_imm["action"], "exception")

        # Answer #2 as well -> queue becomes empty
        self.cli("lib", "answer", "2", "--action", "use", "--note", "Use C02")
        code_qe, _, qe_out = run(self.ws, "lib", "queue", as_json=False)
        self.assertEqual(code_qe, 0)
        self.assertEqual(qe_out.strip(), "queue empty")

        # 9. lib prompt round-end gathers both requests & pages
        re1 = self.cli("lib", "prompt", "round-end")
        self.assertFalse(re1["nothing_to_do"])
        self.assertIn("s01", re1["prompt"])
        self.assertIn("#0001", re1["prompt"])
        self.assertIn("#0002", re1["prompt"])

        # Legacy page argument is ignored with a note
        re_legacy = self.cli("lib", "prompt", "round-end", "s01")
        self.assertIn("ignored", re_legacy.get("note", ""))

        # 10. lib round-closed -> next round-end is nothing_to_do
        self.cli("lib", "round-closed")
        re2 = self.cli("lib", "prompt", "round-end")
        self.assertTrue(re2["nothing_to_do"])
        code_ntd, _, ntd_out = run(self.ws, "lib", "prompt", "round-end", as_json=False)
        self.assertEqual(code_ntd, 0)
        self.assertIn("nothing to do", ntd_out)

        # Deferred entry in UI_LOG.md triggers round-end again
        with (self.ws / "library" / "UI_LOG.md").open("a", encoding="utf-8") as f:
            f.write("\n## 2026-12-10T12:00:00+09:00 · rev test\n- Deferred: tighten C02 padding\n")
        re3 = self.cli("lib", "prompt", "round-end")
        self.assertFalse(re3["nothing_to_do"])

    def test_lib_check_font_warning_and_allow_outlines_info(self):
        # examples/minimal uses Helvetica Neue (system font on macOS, not in library/fonts/)
        res_warn = self.cli("lib", "check")
        if res_warn["warnings"]:
            self.assertTrue(any("config set checks.type3_fonts allow-outlines" in w for w in res_warn["warnings"]))
            self.cli("config", "set", "checks.type3_fonts", "allow-outlines")
            res_info = self.cli("lib", "check")
            self.assertEqual(res_info["warnings"], [])
            self.assertTrue(any("allow-outlines" in i for i in res_info["info"]))

    def test_library_outdated_in_status_select_and_deck_build(self):
        self.cli("round", "new", "s01", "--slots", "1", "--no-resolve")
        demo = (REPO / "examples/minimal/pages/s01/attempts/r01-a/index.html").read_text(encoding="utf-8")
        self.write_attempt("s01", "r01-a", demo, "")
        self.cli("build", "s01/r01-a")
        self.cli("select", "s01", "r01-a")
        self.assertEqual(self.cli("status")["library_outdated"], [])

        # Snapshot bumps rev -> s01/r01-a is now outdated
        snap = self.cli("lib", "snapshot", "--reason", "bump rev")
        new_rev = snap["rev"]

        # status (overall)
        code, _, st_out = run(self.ws, "status", as_json=False)
        self.assertEqual(code, 0)
        self.assertIn("selected with an older library: s01 r01-a", st_out)
        self.assertEqual(self.cli("status")["library_outdated"][0]["current_rev"], new_rev)

        # status <page>
        code, _, stp_out = run(self.ws, "status", "s01", as_json=False)
        self.assertEqual(code, 0)
        self.assertIn("selected with an older library: s01 r01-a", stp_out)
        self.assertEqual(len(self.cli("status", "s01")["library_outdated"]), 1)

        # select
        code, _, sel_out = run(self.ws, "select", "s01", "r01-a", as_json=False)
        self.assertEqual(code, 0)
        self.assertIn("selected with an older library: s01 r01-a", sel_out)
        self.assertEqual(len(self.cli("select", "s01", "r01-a")["library_outdated"]), 1)

        # deck build
        code, _, deck_out = run(self.ws, "deck", "build", as_json=False)
        self.assertEqual(code, 0)
        self.assertIn("selected with an older library: s01 r01-a", deck_out)
        self.assertEqual(len(self.cli("deck", "build")["library_outdated"]), 1)

    def test_ref_crop_grid_and_inset(self):
        # Create a small 120x80 HTML reference and prep it
        src = self.tmp / "grid-ref"
        src.mkdir()
        (src / "index.html").write_text(
            '<style>body{margin:0}section{width:600px;height:400px;background:#0b5394}</style><section></section>',
            encoding="utf-8",
        )
        self.cli("ref", "add", str(src), "--name", "grid")
        self.cli("ref", "prep", "grid")
        # Mutual exclusion & validation
        self.cli("ref", "crop", "grid", "p01", "--grid", "3x2", "--rect", "0,0,10,10", expect=2)
        self.cli("ref", "crop", "grid", "p01", expect=2)
        self.cli("ref", "crop", "grid", "p01", "--grid", "3x2", "--inset", "5000", expect=2)

        # 3x2 grid with inset 10
        files = self.cli("ref", "crop", "grid", "p01", "--grid", "3x2", "--inset", "10")["files"]
        self.assertEqual(len(files), 6)
        w, h = ref_inputs.image_size(self.ws / "references/grid/pages/p01.png")
        expected_w = round(w / 3) - 20
        expected_h = round(h / 2) - 20
        for idx, path in enumerate(files, 1):
            self.assertTrue(path.endswith("p01-%d.png" % idx))
            cw, ch = ref_inputs.image_size(path)
            self.assertEqual((cw, ch), (expected_w, expected_h))


if __name__ == "__main__":
    unittest.main()
