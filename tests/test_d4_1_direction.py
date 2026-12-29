"""Tests for d4.1 §3: round new --direction, status missing directions, LIBRARY.md Signature/Avoid."""
from __future__ import annotations

import json
import shutil
import unittest

from helpers import REPO, WorkspaceCase, run


class TestRoundDirection(WorkspaceCase):
    use_library = False

    def test_direction_writes_to_brief_and_json_and_text(self) -> None:
        code, data, out = run(
            self.ws, "round", "new", "s01", "--slots", "3",
            "--direction", "a=one hero figure | strip below",
            "--direction", "b=two columns\nsecond line",
            "--no-resolve", as_json=True,
        )
        self.assertEqual(code, 0, out)
        self.assertEqual(data["directions"], {
            "r01-a": "one hero figure | strip below",
            "r01-b": "two columns\nsecond line",
            "r01-c": None,
        })
        self.assertEqual(data["direction_notes"], [])
        brief = self.read("pages/s01/BRIEF.md")
        self.assertIn(r"| r01-a |  | one hero figure \| strip below |", brief)
        self.assertIn("| r01-b |  | two columns second line |", brief)
        self.assertIn("| r01-c |  | |", brief)

        # Text mode prints per-slot direction lines
        code2, _, text_out = run(
            self.ws, "round", "new", "s01", "--slots", "2",
            "--direction", "a=dense table", "--no-resolve", as_json=False,
        )
        self.assertEqual(code2, 0, text_out)
        self.assertIn("directions:", text_out)
        self.assertIn("r02-a: dense table", text_out)
        self.assertIn("r02-b: (none)", text_out)

    def test_without_direction_matches_v4_brief_and_text(self) -> None:
        code, _, text_out = run(self.ws, "round", "new", "s01", "--slots", "2", "--no-resolve", as_json=False)
        self.assertEqual(code, 0, text_out)
        self.assertNotIn("directions:", text_out)
        brief = self.read("pages/s01/BRIEF.md")
        self.assertIn("| r01-a |  | |", brief)
        self.assertIn("| r01-b |  | |", brief)

    def test_invalid_direction_syntax_exits_2_and_creates_nothing(self) -> None:
        brief_before = self.read("pages/s01/BRIEF.md")
        state_before = self.read("state.json")
        for bad in (
            ["--direction", "no-equals"],
            ["--direction", "ab=two letters"],
            ["--direction", "1=digit"],
            ["--direction", "a="],
            ["--direction", "a=   "],
            ["--direction", "a=first", "--direction", "a=second"],
            ["--direction", "c=not in 2 slots"],
        ):
            code, _, out = run(self.ws, "round", "new", "s01", "--slots", "2", *bad, "--no-resolve")
            self.assertEqual(code, 2, "%s -> %d\n%s" % (bad, code, out))
            self.assertEqual([p.name for p in (self.ws / "pages/s01/attempts").iterdir() if p.is_dir()], [],
                             "attempt folders created after %s" % bad)
            self.assertEqual(self.read("pages/s01/BRIEF.md"), brief_before)
            self.assertEqual(self.read("state.json"), state_before)

    def test_round_append_validates_against_newly_created_slots(self) -> None:
        self.cli("round", "new", "s01", "--slots", "2", "--no-resolve")
        brief_before = self.read("pages/s01/BRIEF.md")
        # a and b already exist; adding 2 more creates c and d, so --direction a=... must fail with exit 2
        self.cli("round", "new", "s01", "--round", "1", "--slots", "2",
                 "--direction", "a=wrong slot", "--no-resolve", expect=2)
        self.assertEqual(sorted(p.name for p in (self.ws / "pages/s01/attempts").iterdir() if p.is_dir()),
                         ["r01-a", "r01-b"])
        self.assertEqual(self.read("pages/s01/BRIEF.md"), brief_before)

        # c and d succeed
        d = self.cli("round", "new", "s01", "--round", "1", "--slots", "2",
                     "--direction", "c=timeline layout", "--direction", "d=matrix layout", "--no-resolve")
        self.assertEqual(d["attempts"], ["r01-c", "r01-d"])
        self.assertEqual(d["directions"], {"r01-c": "timeline layout", "r01-d": "matrix layout"})
        brief = self.read("pages/s01/BRIEF.md")
        self.assertIn("| r01-c |  | timeline layout |", brief)
        self.assertIn("| r01-d |  | matrix layout |", brief)

    def test_prewritten_slots_table_fills_empty_and_preserves_existing(self) -> None:
        brief_path = self.ws / "pages/s01/BRIEF.md"
        brief_path.write_text(
            "# s01 Cover — brief\n\n## Round 1\n\n### Slots\n\n"
            "| Slot | Producer | Slot-specific direction |\n"
            "|---|---|---|\n"
            "| r01-a | | keep this existing direction |\n"
            "| `b` | | |\n",
            encoding="utf-8",
        )
        code, data, out = run(
            self.ws, "round", "new", "s01", "--slots", "3",
            "--direction", "a=attempt to overwrite",
            "--direction", "b=filled empty row",
            "--direction", "c=new row direction",
            "--no-resolve",
        )
        self.assertEqual(code, 0, out)
        self.assertTrue(any("r01-a" in n for n in data["direction_notes"]), data)
        brief = self.read("pages/s01/BRIEF.md")
        self.assertIn("keep this existing direction", brief)
        self.assertNotIn("attempt to overwrite", brief)
        self.assertIn("filled empty row", brief)
        self.assertIn("new row direction", brief)

    def test_direction_cannot_combine_with_variant(self) -> None:
        self.cli("round", "new", "s01", "--slots", "1", "--no-resolve")
        self.cli("round", "new", "s01", "--variant", "alt", "--from", "r01-a",
                 "--direction", "a=nope", "--no-resolve", expect=2)

    def test_direction_not_saved_to_defaults(self) -> None:
        self.cli("round", "new", "s01", "--slots", "2", "--direction", "a=hero", "--no-resolve")
        cfg = json.loads(self.read("drafter.json"))
        self.assertNotIn("round_defaults", cfg)

    def test_letter_row_without_direction_appends_row_like_v4(self) -> None:
        brief_path = self.ws / "pages/s01/BRIEF.md"
        brief_path.write_text(
            "# s01 Cover — brief\n\n## Round 1\n\n### Slots\n\n"
            "| Slot | Producer | Slot-specific direction |\n"
            "|---|---|---|\n"
            "| a | | |\n"
            "| `r01-b` | | |\n",
            encoding="utf-8",
        )
        self.cli("round", "new", "s01", "--slots", "2",
                 "--producer", "a=SlotA Model", "--producer", "b=SlotB Model", "--no-resolve")
        brief = self.read("pages/s01/BRIEF.md")
        self.assertIn("| r01-a | SlotA Model | |", brief)
        self.assertIn("| r01-b | SlotB Model | |", brief)

    def test_letter_row_with_direction_and_producer(self) -> None:
        brief_path = self.ws / "pages/s01/BRIEF.md"
        brief_path.write_text(
            "# s01 Cover — brief\n\n## Round 1\n\n### Slots\n\n"
            "| Slot | Producer | Slot-specific direction |\n"
            "|---|---|---|\n"
            "| a | | |\n"
            "| b | Existing Agent | |\n",
            encoding="utf-8",
        )
        self.cli("round", "new", "s01", "--slots", "2",
                 "--producer", "a=SlotA Model", "--producer", "b=New Agent",
                 "--direction", "a=dir A", "--direction", "b=dir B", "--no-resolve")
        brief = self.read("pages/s01/BRIEF.md")
        self.assertIn("| a | SlotA Model | dir A |", brief)
        self.assertIn("| b | Existing Agent | dir B |", brief)
        self.assertNotIn("New Agent", brief)
        self.assertNotIn("| r01-a |", brief)
        self.assertNotIn("| r01-b |", brief)

        # Table without a Producer column still fills direction cleanly
        self.cli("page", "add", "s02", "No Producer Col")
        (self.ws / "pages/s02/BRIEF.md").write_text(
            "# s02 No Producer Col — brief\n\n## Round 1\n\n### Slots\n\n"
            "| Slot | Slot-specific direction |\n"
            "|---|---|\n"
            "| a | |\n",
            encoding="utf-8",
        )
        self.cli("round", "new", "s02", "--slots", "1",
                 "--producer", "a=SlotA Model", "--direction", "a=dir A", "--no-resolve")
        brief2 = self.read("pages/s02/BRIEF.md")
        self.assertIn("| a | dir A |", brief2)


class TestSheetRoundDirection(WorkspaceCase):
    use_library = True

    def test_sheet_round_accepts_direction_and_status_skips_sheets(self) -> None:
        # Copy minimal library with a sheet
        shutil.rmtree(self.ws / "library")
        shutil.copytree(REPO / "examples/minimal/library", self.ws / "library")
        # Create a minimal base sheet cmp01/r00-a so round new works without browser render
        sheet_dir = self.ws / "library/sheets/cmp01"
        base_dir = sheet_dir / "attempts/r00-a"
        base_dir.mkdir(parents=True)
        (sheet_dir / "BRIEF.md").write_text("# cmp01 Components — brief\n", encoding="utf-8")
        (base_dir / "index.html").write_text("<section class=\"page\"></section>\n", encoding="utf-8")
        (base_dir / "page.css").write_text("", encoding="utf-8")
        (base_dir / "meta.json").write_text(json.dumps({
            "page": "cmp01", "id": "r00-a", "round": 0, "slot": "a", "variant": None,
            "parent": None, "refs": [], "producer": {"agent": "", "model": "", "effort": ""},
            "title": "base", "summary": "", "created": "2026-12-29T00:00:00Z",
            "status": "done", "exceptions": [], "sheet_items": ["C01"],
        }), encoding="utf-8")

        d = self.cli("round", "new", "cmp01", "--target", "C01", "--slots", "2",
                     "--direction", "a=compact padding", "--no-resolve")
        self.assertEqual(d["directions"], {"r01-a": "compact padding", "r01-b": None})
        self.assertIn("| r01-a |  | compact padding |", (sheet_dir / "BRIEF.md").read_text(encoding="utf-8"))

        # status on a sheet does not report missing_directions even though r01-b is blank
        st = self.cli("status", "cmp01")
        self.assertEqual(st["missing_directions"], [])

    def test_letter_row_with_variant_appends_variant_row_in_themed_workspace(self) -> None:
        # Workspace has library enabled (themed), so round_variant calls add_round
        self.cli("round", "new", "s01", "--slots", "1", "--no-resolve")
        (self.ws / "pages/s01/BRIEF.md").write_text(
            "# s01 Cover — brief\n\n## Round 1\n\n### Slots\n\n"
            "| Slot | Producer | Slot-specific direction |\n"
            "|---|---|---|\n"
            "| a | | existing |\n",
            encoding="utf-8",
        )
        self.cli("round", "new", "s01", "--variant", "alt", "--from", "r01-a", "--no-resolve")
        brief = self.read("pages/s01/BRIEF.md")
        self.assertIn("| r01-a-alt |", brief)


class TestStatusMissingDirections(WorkspaceCase):
    use_library = False

    def test_reports_blank_slots_in_open_multi_slot_round(self) -> None:
        self.cli("round", "new", "s01", "--slots", "3",
                 "--direction", "a=hero | strip", "--no-resolve")
        code, data, _ = run(self.ws, "status", "s01", as_json=True)
        self.assertEqual(code, 0)
        self.assertEqual(data["missing_directions"], ["r01-b", "r01-c"])

        code_t, _, text = run(self.ws, "status", "s01", as_json=False)
        self.assertEqual(code_t, 0)
        self.assertIn("r01-b, r01-c", text)
        self.assertIn("BRIEF.md", text)
        self.assertIn("--direction", text)

    def test_no_notice_when_all_filled_or_single_slot_or_finished(self) -> None:
        # Single slot -> no notice even if blank
        self.cli("round", "new", "s01", "--slots", "1", "--no-resolve")
        self.assertEqual(self.cli("status", "s01")["missing_directions"], [])

        # Variant on a single slot still counts as 1 base slot -> no notice
        self.cli("round", "new", "s01", "--variant", "alt", "--from", "r01-a", "--no-resolve")
        self.assertEqual(self.cli("status", "s01")["missing_directions"], [])

        # Round 2 with 2 slots, all filled -> no notice
        self.cli("round", "new", "s01", "--slots", "2",
                 "--direction", "a=layout 1", "--direction", "b=layout 2", "--no-resolve")
        self.assertEqual(self.cli("status", "s01")["missing_directions"], [])

        # Round 3 with 2 blank slots, both done -> finished round -> no notice
        self.cli("round", "new", "s01", "--slots", "2", "--no-resolve")
        self.assertEqual(self.cli("status", "s01")["missing_directions"], ["r03-a", "r03-b"])
        self.fill_meta("s01", "r03-a", status="done")
        self.fill_meta("s01", "r03-b", status="done")
        self.assertEqual(self.cli("status", "s01")["missing_directions"], [])

        # needs-ui counts as unfinished
        self.fill_meta("s01", "r03-b", status="needs-ui")
        self.assertEqual(self.cli("status", "s01")["missing_directions"], ["r03-a", "r03-b"])

    def test_legacy_brief_format_and_escaped_pipe_and_backticks(self) -> None:
        self.cli("round", "new", "s01", "--slots", "3", "--no-resolve")
        brief = (
            "# s01 Cover — brief\n\n## Round 1\n\n### Slots\n\n"
            "| Slot | Producer | Slot-specific instruction |\n"
            "|---|---|---|\n"
            "| a | Claude \\| Sonnet | |\n"
            "| `b` | Codex | split \\| compare |\n"
            "| `r01-c` | | single hero |\n"
        )
        (self.ws / "pages/s01/BRIEF.md").write_text(brief, encoding="utf-8")
        st = self.cli("status", "s01")
        self.assertEqual(st["missing_directions"], ["r01-a"])

    def test_missing_or_malformed_brief_does_not_fail_status(self) -> None:
        self.cli("round", "new", "s01", "--slots", "2", "--no-resolve")
        (self.ws / "pages/s01/BRIEF.md").unlink()
        st = self.cli("status", "s01")
        self.assertEqual(st["missing_directions"], ["r01-a", "r01-b"])

        (self.ws / "pages/s01/BRIEF.md").write_text("## Round 1\n\n### Slots\n\nnot a table\n", encoding="utf-8")
        st2 = self.cli("status", "s01")
        self.assertEqual(st2["missing_directions"], ["r01-a", "r01-b"])


class TestLibraryMdSignatureAvoid(WorkspaceCase):
    use_library = True

    def test_scaffold_contains_signature_and_avoid_in_order(self) -> None:
        text = self.read("library/LIBRARY.md")
        pos_cat = text.index("<!-- /generated:catalog -->")
        pos_sig = text.index("## Signature")
        pos_av = text.index("## Avoid")
        pos_pr = text.index("## Principles")
        pos_pc = text.index("## Precedents")
        self.assertTrue(pos_cat < pos_sig < pos_av < pos_pr < pos_pc)

    def test_empty_catalog_emits_no_signature_avoid_warning_or_info(self) -> None:
        from drafter.library import check_library_md_sections, load_catalog
        from drafter.workspace import Workspace

        ws = Workspace.load(self.ws)
        catalog = load_catalog(ws)
        self.assertEqual(catalog["items"], [])
        warnings, info = [], []
        check_library_md_sections(ws, catalog, warnings, info)
        self.assertEqual(warnings, [])
        self.assertEqual(info, [])

    def test_signature_avoid_four_cases(self) -> None:
        from drafter.library import check_library_md_sections, load_catalog
        from drafter.workspace import Workspace

        ws = Workspace.load(self.ws)
        catalog = load_catalog(ws)
        catalog["items"] = [{"id": "E01", "kind": "element", "name": "tag"}]
        lib_md = self.ws / "library/LIBRARY.md"
        cat_block = "<!-- generated:catalog -->\n## Signature\n## Avoid\n<!-- /generated:catalog -->\n"

        # 1. Both sections filled -> no warning, no info
        lib_md.write_text(
            "# Library\n\n" + cat_block + "\n"
            "## Signature\n"
            "| Motif | Seen on | Used where / not where | Must keep |\n"
            "|---|---|---|---|\n"
            "| Oversized red figure | p01 | Cover / never tables | yes |\n\n"
            "## Avoid  \n"
            "### General\n"
            "- No rainbow charts -> use muted steps.\n",
            encoding="utf-8",
        )
        w, i = [], []
        check_library_md_sections(ws, catalog, w, i)
        self.assertEqual((w, i), ([], []))

        # 2. Headings present but empty (comments, blank, header-only table) -> warnings
        lib_md.write_text(
            "# Library\n\n" + cat_block + "\n"
            "## Signature\n"
            "<!-- placeholder -->\n"
            "| Motif | Seen on | Used where / not where | Must keep |\n"
            "|---|---|---|---|\n\n"
            "## avoid\n"
            "   \n"
            "<!-- nothing yet -->\n\n"
            "## Principles\n"
            "Keep clean.\n",
            encoding="utf-8",
        )
        w, i = [], []
        check_library_md_sections(ws, catalog, w, i)
        self.assertEqual(len(w), 2)
        self.assertTrue(any("Signature" in x for x in w))
        self.assertTrue(any("Avoid" in x for x in w))
        self.assertEqual(i, [])

        # 3. Both headings missing (headings inside generated catalog or code fence are ignored) -> 1 combined info
        lib_md.write_text(
            "# Library\n\n" + cat_block + "\n"
            "## Principles\n"
            "```markdown\n"
            "## Signature\n"
            "## Avoid\n"
            "```\n\n"
            "## Precedents\n",
            encoding="utf-8",
        )
        w, i = [], []
        check_library_md_sections(ws, catalog, w, i)
        self.assertEqual(w, [])
        self.assertEqual(len(i), 1)
        self.assertIn("Signature", i[0])
        self.assertIn("Avoid", i[0])

        # 4. Only one heading missing, the other filled -> 1 info for missing only
        lib_md.write_text(
            "# Library\n\n" + cat_block + "\n"
            "## Signature\n"
            "- Strong top rule\n\n"
            "## Principles\n",
            encoding="utf-8",
        )
        w, i = [], []
        check_library_md_sections(ws, catalog, w, i)
        self.assertEqual(w, [])
        self.assertEqual(len(i), 1)
        self.assertIn("Avoid", i[0])
        self.assertNotIn("Signature", i[0])

    def test_lib_check_cli_emits_info_and_warning_without_failing(self) -> None:
        # Fresh workspace has empty catalog -> lib check emits no Signature/Avoid warning or info
        code0, res_empty, _ = run(self.ws, "lib", "check")
        self.assertIn(code0, (0, 1))
        self.assertFalse(any("Signature" in w or "Avoid" in w for w in res_empty["warnings"]))
        self.assertFalse(any("Signature" in i or "Avoid" in i for i in res_empty["info"]))

        # Replace with minimal library (has items, no Signature/Avoid headings) -> info, not warning
        shutil.rmtree(self.ws / "library")
        shutil.copytree(REPO / "examples/minimal/library", self.ws / "library")
        # Build sheets? No, even when sheets error, lib check still reports info/warnings alongside errors
        code, res_missing, _ = run(self.ws, "lib", "check")
        self.assertIn(code, (0, 1))
        self.assertFalse(any("Signature" in w or "Avoid" in w for w in res_missing["warnings"]))
        self.assertTrue(any("Signature" in i and "Avoid" in i for i in res_missing["info"]))

        # Add empty ## Signature and ## Avoid -> warnings, no missing info
        lib_md = self.ws / "library/LIBRARY.md"
        lib_md.write_text(lib_md.read_text(encoding="utf-8") + "\n## Signature\n\n## Avoid\n", encoding="utf-8")
        code2, res_blank, _ = run(self.ws, "lib", "check")
        self.assertIn(code2, (0, 1))
        self.assertTrue(any("Signature" in w for w in res_blank["warnings"]))
        self.assertTrue(any("Avoid" in w for w in res_blank["warnings"]))
        self.assertFalse(any("Signature" in i or "Avoid" in i for i in res_blank["info"]))


if __name__ == "__main__":
    unittest.main()
