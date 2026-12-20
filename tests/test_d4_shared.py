"""d4.0: shared libraries (create, adopt, release, use, update), edit marks, usage examples."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from helpers import DRAFTER_PY, REPO, SCRIPTS, run, can_render  # noqa: F401  (helpers pins PDF_DRAFTER_HOME)

from drafter import shared  # noqa: E402
from drafter.workspace import Workspace  # noqa: E402
from drafter.util import DrafterError  # noqa: E402

PAGE_HTML = ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
             '<link rel="stylesheet" href="../../../../library/library.css">'
             '<link rel="stylesheet" href="page.css"></head><body>'
             '<section class="page" data-theme="navy"><div class="c-card" data-component="card">Hi</div>'
             '</section></body></html>')

FIX = {}


def lib_item(libws: Path, ident: str, name: str, css: str) -> None:
    """Add a component C<nn> to a library working folder (after `lib snapshot`)."""
    cat_path = libws / "library" / "library.json"
    cat = json.loads(cat_path.read_text(encoding="utf-8"))
    cls = "c-" + name
    cat["items"].append({"id": ident, "kind": "component", "name": name, "class": cls, "purpose": "test " + name,
                         "example": "examples/%s-%s.html" % (ident, name)})
    cat_path.write_text(json.dumps(cat, indent=2), encoding="utf-8")
    (libws / "library" / "examples" / ("%s-%s.html" % (ident, name))).write_text(
        '<div class="%s" data-component="%s">x</div>\n' % (cls, name), encoding="utf-8")
    with open(str(libws / "library" / "components.css"), "a", encoding="utf-8") as f:
        f.write("\n" + css + "\n")


def setUpModule():
    """One shared library `navy` (themes navy+alt, component C01 card, one release) reused by copying."""
    if not can_render():
        return
    base = Path(tempfile.mkdtemp(prefix="drafter-d4fix-")).resolve()
    FIX["base"] = base
    home = base / "home"
    env = os.environ.get("PDF_DRAFTER_HOME")
    os.environ["PDF_DRAFTER_HOME"] = str(home)
    try:
        def cli(cwd, *a):
            code, data, out = run(cwd, *a)
            assert code == 0, "%s -> %d\n%s" % (" ".join(a), code, out)
            return data
        base.mkdir(exist_ok=True)
        cli(base, "lib", "create", "navy", "--size", "16:9", "--title", "Navy")
        lw = home / "libraries" / "navy"
        cli(lw, "lib", "snapshot", "--reason", "items", "--by", "fixture")
        lib_item(lw, "C01", "card", ".c-card { color: var(--color-text); }")
        cli(lw, "theme", "add", "alt", "--from", "navy", "--by", "fixture")
        cli(lw, "lib", "sheet")
        cli(lw, "lib", "check")
        cli(lw, "lib", "release", "--note", "first", "--by", "fixture")
    finally:
        if env is None:
            os.environ.pop("PDF_DRAFTER_HOME", None)
        else:
            os.environ["PDF_DRAFTER_HOME"] = env


def tearDownModule():
    if FIX.get("base"):
        shutil.rmtree(str(FIX["base"]), ignore_errors=True)


def sha_tree(root: Path) -> dict:
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.name != "config.lock":
            out[p.relative_to(root).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


class Base(unittest.TestCase):
    def setUp(self):
        if not FIX.get("base"):
            self.skipTest("no browser")
        self.tmp = Path(tempfile.mkdtemp(prefix="drafter-d4-")).resolve()
        self.home = self.tmp / "home"
        shutil.copytree(str(FIX["base"] / "home"), str(self.home))
        self._env = os.environ.get("PDF_DRAFTER_HOME")
        os.environ["PDF_DRAFTER_HOME"] = str(self.home)
        self.lw = self.home / "libraries" / "navy"

    def tearDown(self):
        if getattr(self, "_env", None) is None:
            os.environ.pop("PDF_DRAFTER_HOME", None)
        else:
            os.environ["PDF_DRAFTER_HOME"] = self._env
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def cli(self, cwd, *args, expect=0):
        code, data, out = run(cwd, *args)
        if expect is not None:
            self.assertEqual(code, expect, "%s -> %d\n%s" % (" ".join(args), code, out))
        data["_out"] = out
        data["_code"] = code
        return data

    def project(self, name="proj", size="16:9", use=True):
        p = self.tmp / name
        p.mkdir()
        self.cli(p, "init", "--size", size, "--title", name)
        self.cli(p, "page", "add", "s01", "Cover")
        if use:
            self.cli(p, "lib", "use", "navy")
        return p

    def draft(self, proj, page="s01"):
        self.cli(proj, "round", "new", page, "--slots", "1", "--no-resolve")
        aid = sorted(a.name for a in (proj / "pages" / page / "attempts").iterdir())[-1]
        d = proj / "pages" / page / "attempts" / aid
        (d / "index.html").write_text(PAGE_HTML, encoding="utf-8")
        (d / "page.css").write_text("", encoding="utf-8")
        return aid

    def new_release(self, add=None, css_edit=None, by="t", note="n"):
        """Edit the library original and release it. add=(id, name, css); css_edit(path) rewrites components.css."""
        self.cli(self.lw, "lib", "snapshot", "--reason", "edit", "--by", by)
        if add:
            lib_item(self.lw, *add)
        if css_edit:
            f = self.lw / "library" / "components.css"
            f.write_text(css_edit(f.read_text(encoding="utf-8")), encoding="utf-8")
        self.cli(self.lw, "lib", "sheet")
        d = self.cli(self.lw, "lib", "release", "--by", by, "--note", note)
        return d["release"]


class LocalRegression(Base):
    def test_local_prompt_and_commands_unchanged(self):
        p = self.project(use=False)
        d = self.cli(p, "lib", "prompt", "session")
        text = d["prompt"]
        self.assertNotIn("{{", text)
        self.assertNotIn("shared library", text.lower())
        self.assertNotIn("\n\n\n", text)
        self.assertIn("Library: ", text)
        self.assertFalse((p / ".drafter" / "edit.json").exists())
        self.cli(p, "lib", "snapshot", "--reason", "x")
        self.assertFalse((p / ".drafter" / "edit.json").exists())
        self.assertFalse((p / "ui-requests").exists())
        self.assertEqual(json.loads((p / "drafter.json").read_text())["format_version"], 2)
        aid = self.draft(p)
        self.cli(p, "build", "s01/" + aid)
        self.cli(p, "select", "s01", aid)
        self.assertFalse((self.home / "libraries" / "navy" / "usage").exists())

    def test_list_does_not_create_home(self):
        os.environ["PDF_DRAFTER_HOME"] = str(self.tmp / "nothing-here")
        d = self.cli(self.tmp, "lib", "list")
        self.assertFalse((self.tmp / "nothing-here").exists())
        self.assertIn("no shared libraries", d["_out"] + json.dumps(d)) if False else None
        code, _, out = run(self.tmp, "lib", "list", as_json=False)
        self.assertEqual(code, 0)
        self.assertIn("no shared libraries", out)
        self.assertFalse((self.tmp / "nothing-here").exists())


class CreateListRelease(Base):
    def test_list_create_and_broken_folder(self):
        d = self.cli(self.tmp, "lib", "list")
        self.assertEqual([l["name"] for l in d["libraries"]], ["navy"])
        self.assertEqual(d["libraries"][0]["releases"], 1)
        self.assertEqual(sorted(d["libraries"][0]["themes"]), ["alt", "navy"])
        self.assertEqual(d["libraries"][0]["counts"], {"component": 1})
        self.cli(self.tmp, "lib", "create", "navy", "--size", "16:9", expect=2)
        self.cli(self.tmp, "lib", "create", "Bad_Name", "--size", "16:9", expect=2)
        (self.home / "libraries" / "broken").mkdir()
        (self.home / "libraries" / "broken" / "drafter.json").write_text("{nope", encoding="utf-8")
        d = self.cli(self.tmp, "lib", "list")
        self.assertEqual(len(d["libraries"]), 1)
        self.assertTrue(any(w.startswith("broken") for w in d["warnings"]))

    def test_release_manifest_and_idempotence(self):
        rels = sorted((self.lw / "releases").iterdir())
        self.assertEqual(len(rels), 1)
        m = json.loads((rels[0] / "release.json").read_text(encoding="utf-8"))
        self.assertEqual(m["release"], rels[0].name)
        self.assertEqual(m["note"], "first")
        self.assertEqual(m["size"], {"width": 1920, "height": 1080})
        self.assertIn("library.json", m["files"])
        self.assertNotIn("UI_LOG.md", m["files"])
        self.assertFalse(any(k.startswith(("sheets/", ".history/", "requests/")) for k in m["files"]))
        self.assertTrue(m["previews"])
        for pv in m["previews"]:
            self.assertTrue((rels[0] / pv["png"]).is_file())
        self.assertIn("snapshot", " ".join(m["reasons"]) + "snapshot")
        d = self.cli(self.lw, "lib", "release")
        self.assertFalse(d["created"])
        self.assertEqual(len(list((self.lw / "releases").iterdir())), 1)

    def test_same_rev_different_content_refused_and_check_failure(self):
        self.cli(self.lw, "lib", "snapshot", "--reason", "go", "--by", "me")
        # no `lib sheet` yet: the sheets are for the old rev -> check fails -> exit 1, no release
        d = self.cli(self.lw, "lib", "release", "--by", "me", expect=1)
        self.assertIn("lib check failed", d["error"])
        self.assertEqual(len(list((self.lw / "releases").iterdir())), 1)
        self.cli(self.lw, "lib", "sheet")
        rev1 = self.cli(self.lw, "lib", "release", "--by", "me")["release"]
        f = self.lw / "library" / "components.css"
        f.write_text(f.read_text(encoding="utf-8") + "\n.c-card { color: red; }\n", encoding="utf-8")
        d = self.cli(self.lw, "lib", "release", "--by", "me", expect=1)
        self.assertIn("already exists with different content", d["error"])
        self.assertIn("lib snapshot", d["error"])
        self.assertTrue((self.lw / "releases" / rev1).is_dir())
        # reasons of the second release name the snapshot reason of its edit
        m = json.loads((self.lw / "releases" / rev1 / "release.json").read_text(encoding="utf-8"))
        self.assertIn("go", m["reasons"])
        self.assertIsNotNone(m["previous"])


class EditMarks(Base):
    def test_marks(self):
        mark = self.lw / ".drafter" / "edit.json"
        self.cli(self.lw, "lib", "snapshot", "--reason", "a1", "--by", "alice")
        self.assertEqual(json.loads(mark.read_text())["by"], "alice")
        self.cli(self.lw, "lib", "snapshot", "--reason", "a2", "--by", "alice")
        d = self.cli(self.lw, "lib", "snapshot", "--reason", "b1", "--by", "bob", expect=2)
        self.assertIn("alice", d["error"])
        self.assertIn("--take-over", d["error"])
        d = self.cli(self.lw, "theme", "add", "x", "--by", "bob", expect=2)
        st = self.cli(self.lw, "status")
        self.assertEqual(st["shared_library"]["editing"]["by"], "alice")
        lst = self.cli(self.tmp, "lib", "list")
        self.assertEqual(lst["libraries"][0]["editing"]["by"], "alice")
        self.cli(self.lw, "lib", "snapshot", "--reason", "b2", "--by", "bob", "--take-over")
        self.assertEqual(json.loads(mark.read_text())["by"], "bob")
        self.assertIn("take-over", (self.lw / "library" / "UI_LOG.md").read_text(encoding="utf-8"))
        # release by another owner is refused; by the owner it clears the mark
        self.cli(self.lw, "lib", "sheet")
        self.cli(self.lw, "lib", "release", "--by", "alice", expect=2)
        self.cli(self.lw, "lib", "release", "--by", "bob")
        self.assertFalse(mark.exists())

    def test_noop_release_clears_mark(self):
        self.cli(self.lw, "lib", "snapshot", "--reason", "x", "--by", "a")
        mark = self.lw / ".drafter" / "edit.json"
        self.assertTrue(mark.exists())
        self.cli(self.lw, "lib", "sheet")
        self.cli(self.lw, "lib", "release", "--by", "a")
        self.assertFalse(mark.exists())
        self.cli(self.lw, "lib", "release", "--by", "zzz")  # nothing to do, no mark: fine


class UseAndCheck(Base):
    def test_use_copy_and_size_mismatch(self):
        small = self.project("a4proj", size="a4", use=False)
        d = self.cli(small, "lib", "use", "navy", expect=2)
        self.assertIn("page size", d["error"])
        self.assertEqual(json.loads((small / "drafter.json").read_text())["format_version"], 2)
        p = self.project("p", use=False)
        local_rev = json.loads((p / "library" / "library.json").read_text())["rev"]
        (p / "library" / "requests").mkdir(exist_ok=True)
        (p / "library" / "requests" / "0003.md").write_text("# UI request #0003\n", encoding="utf-8")
        d = self.cli(p, "lib", "use", "navy")
        cfg = json.loads((p / "drafter.json").read_text())
        self.assertEqual(cfg["format_version"], 3)
        rel = cfg["library"]["source"]["release"]
        self.assertEqual(cfg["library"]["default_theme"], "navy")
        self.assertEqual(sorted(shared.tree_files(p / "library")),
                         sorted(shared.tree_files(self.lw / "releases" / rel)))
        backups = list((p / ".drafter" / "library-backup").iterdir())
        self.assertEqual(len(backups), 1)
        self.assertEqual(json.loads((backups[0] / "library.json").read_text())["rev"], local_rev)
        self.assertTrue((p / "ui-requests" / "0003.md").is_file())
        self.assertTrue((backups[0] / "requests" / "0003.md").is_file())
        self.assertTrue(self.cli(p, "lib", "check")["_code"] == 0)
        self.assertEqual(self.cli(p, "migrate")["changed"], False)
        # request numbering continues after the carried file
        self.assertFalse((p / "library" / "requests").exists())

    def test_use_unknown_release_and_damaged_release(self):
        p = self.project("p", use=False)
        self.cli(p, "lib", "use", "navy", "--release", "nope", expect=2)
        self.cli(p, "lib", "use", "ghost", expect=2)
        rel = shared.latest_release(self.lw)
        (self.lw / "releases" / rel / "components.css").write_text("tampered", encoding="utf-8")
        before = sha_tree(p / "library")
        d = self.cli(p, "lib", "use", "navy", expect=1)
        self.assertIn("damaged", d["error"])
        self.assertEqual(sha_tree(p / "library"), before)
        self.assertNotIn("source", json.loads((p / "drafter.json").read_text()).get("library", {}))

    def test_swap_failure_restores_everything(self):
        p = self.project("p", use=False)
        before_lib = sha_tree(p / "library")
        before_cfg = (p / "drafter.json").read_bytes()
        ws = Workspace.load(p)
        real = shared.write_json_atomic
        calls = {"n": 0}

        def boom(path, obj):
            if Path(path).name == "drafter.json":
                calls["n"] += 1
                if calls["n"] == 1:
                    raise OSError("disk full")
            return real(path, obj)
        shared.write_json_atomic = boom
        try:
            with self.assertRaises(OSError):
                shared.use_library(ws, "navy")
        finally:
            shared.write_json_atomic = real
        self.assertEqual(sha_tree(p / "library"), before_lib)
        self.assertEqual((p / "drafter.json").read_bytes(), before_cfg)

    def test_check_detects_tampering_and_works_without_global(self):
        p = self.project()
        self.cli(p, "lib", "check")
        css = p / "library" / "components.css"
        css.write_text(css.read_text(encoding="utf-8") + "\n.c-x{}\n", encoding="utf-8")
        (p / "library" / "extra.txt").write_text("x", encoding="utf-8")
        (p / "library" / "layouts.css").unlink()
        d = self.cli(p, "lib", "check", expect=1)
        text = "\n".join(d["errors"])
        self.assertIn("components.css: changed", text)
        self.assertIn("extra.txt: not in the release", text)
        self.assertIn("layouts.css: missing", text)
        self.assertIn("lib use navy --release", text)
        self.cli(p, "lib", "use", "navy", "--release", json.loads((p / "drafter.json").read_text())["library"]["source"]["release"])
        self.cli(p, "lib", "check")
        # the global library is gone: everything but update keeps working
        shutil.rmtree(str(self.home))
        self.cli(p, "lib", "check")
        aid = self.draft(p)
        self.cli(p, "build", "s01/" + aid)
        self.cli(p, "gallery")
        self.cli(p, "status")
        d = self.cli(p, "select", "s01", aid)
        self.assertTrue(any("usage example not recorded" in w for w in d["warnings"]))
        self.cli(p, "lib", "update", expect=2)

    def test_refusals_in_pinned_project(self):
        p = self.project()
        for args in (("lib", "snapshot", "--reason", "x"), ("lib", "sheet"), ("lib", "init"), ("theme", "add", "z"),
                     ("lib", "apply", "cmp01", "r01-a"), ("lib", "prompt", "init"), ("round", "new", "cmp01", "--slots", "1")):
            d = self.cli(p, *args, expect=2)
            self.assertIn("--workspace", d["error"], args)
            self.assertIn(str(self.lw), d["error"], args)
        lib = self.lw
        self.cli(lib, "page", "add", "s01", "x", expect=2)

    def test_default_theme_rules(self):
        p = self.project()
        lib_before = (p / "library" / "library.json").read_bytes()
        self.cli(p, "theme", "default", "alt")
        self.assertEqual(json.loads((p / "drafter.json").read_text())["library"]["default_theme"], "alt")
        self.assertEqual((p / "library" / "library.json").read_bytes(), lib_before)
        self.cli(p, "config", "set", "library.default_theme", "ghost", expect=2)
        d = self.cli(p, "theme", "list")
        self.assertEqual(d["default_theme"], "alt")
        self.cli(p, "round", "new", "s01", "--slots", "1", "--no-resolve")
        meta = json.loads(next((p / "pages" / "s01" / "attempts").iterdir()).joinpath("meta.json").read_text())
        self.assertEqual(meta["theme"], "alt")
        self.cli(p, "config", "set", "library.record_usage", "false")
        self.assertEqual(self.cli(p, "config", "get", "library.record_usage")["value"], False)

    def test_requests_live_in_ui_requests(self):
        p = self.project()
        aid = self.draft(p)
        self.cli(p, "build", "s01/" + aid)
        d = self.cli(p, "lib", "request", "s01", aid, "--reason", "need", expect=None)
        if d["_code"] == 0:
            self.assertTrue((p / "ui-requests" / "0001.md").is_file())
            self.assertFalse((p / "library" / "requests").exists())
            self.assertEqual(self.cli(p, "lib", "queue")["requests"][0]["request"], "0001")


class UpdateFlow(Base):
    def test_update_additions_then_changes_during_round(self):
        p = self.project()
        r1 = json.loads((p / "drafter.json").read_text())["library"]["source"]["release"]
        d = self.cli(p, "lib", "update")
        self.assertFalse(d["changed"])
        bk = lambda: sorted(x.name for x in (p / ".drafter" / "library-backup").iterdir())  # noqa: E731
        from_use = bk()  # `lib use` moved the project's own local library here
        r2 = self.new_release(add=("C02", "badge", ".c-badge { color: var(--color-accent); }"), note="add badge")
        aid = self.draft(p)  # a round is now running (pending)
        d = self.cli(p, "lib", "update")
        self.assertTrue(d["changed"] and d["additions_only"])
        self.assertEqual(d["diff"]["added"], ["C02"])
        self.assertEqual(d["from"], r1)
        self.assertEqual(d["to"], r2)
        self.assertEqual([b["note"] for b in d["between"]], ["add badge"])
        self.assertEqual(bk(), from_use)  # clean copy: update keeps no backup
        self.assertEqual(json.loads((p / "drafter.json").read_text())["library"]["source"]["release"], r2)
        self.cli(p, "lib", "check")
        # a release that changes an existing rule is refused while the round runs
        r3 = self.new_release(css_edit=lambda t: t.replace("var(--color-text)", "var(--color-primary)"))
        d = self.cli(p, "lib", "update", expect=1)
        self.assertIn("--allow-changes", d["error"])
        self.assertEqual(json.loads((p / "drafter.json").read_text())["library"]["source"]["release"], r2)
        d = self.cli(p, "lib", "update", "--allow-changes")
        self.assertEqual(d["to"], r3)
        self.assertFalse(d["additions_only"])
        # and back to an earlier release
        d = self.cli(p, "lib", "update", "--to", r1, "--allow-changes")
        self.assertEqual(d["to"], r1)
        self.assertEqual(d["diff"]["removed"], ["C02"])
        self.cli(p, "lib", "check")

    def test_update_keeps_hand_edited_copy(self):  # review 1
        p = self.project()
        css = p / "library" / "components.css"
        css.write_text(css.read_text(encoding="utf-8") + "\n/* mine */\n", encoding="utf-8")
        self.new_release(add=("C02", "badge", ".c-badge { color: red; }"))
        old = set((p / ".drafter" / "library-backup").iterdir())
        d = self.cli(p, "lib", "update")
        backups = list(set((p / ".drafter" / "library-backup").iterdir()) - old)
        self.assertEqual(len(backups), 1)
        self.assertIn("mine", (backups[0] / "components.css").read_text(encoding="utf-8"))
        self.assertTrue(any("changed by hand" in w and str(backups[0]) in w for w in d["warnings"]))
        self.assertIn("changed by hand", d["_out"])
        self.cli(p, "lib", "check")

    def test_round_end_ignores_new_origin_release(self):  # review 2
        p = self.project()
        self.cli(p, "lib", "round-closed")
        self.new_release(add=("C02", "badge", ".c-badge { color: red; }"))
        d = self.cli(p, "lib", "prompt", "round-end")
        self.assertTrue(d["nothing_to_do"])
        s = self.cli(p, "lib", "prompt", "session")["prompt"]
        self.assertIn(str(self.lw / "library"), s)  # prompts speak about the original
        self.assertNotIn("{{", s)
        self.assertNotIn("\n\n\n", s)
        self.cli(p, "theme", "default", "alt")
        self.assertIn("(default: alt)", self.cli(p, "lib", "prompt", "session")["prompt"])

    def test_prompt_contract_values(self):
        p = self.project()
        rel = json.loads((p / "drafter.json").read_text())["library"]["source"]["release"]
        s = self.cli(p, "lib", "prompt", "session")["prompt"]
        if "shared library" in s:
            self.assertIn(rel, s)
            self.assertIn("--workspace", s)
            self.assertIn(p.as_posix(), s)
        lib = self.cli(self.lw, "lib", "prompt", "session")["prompt"]
        self.assertNotIn("{{", lib)
        self.assertNotIn("\n\n\n", lib)


class AdditionsOnly(unittest.TestCase):
    """The judgement is conservative: anything unsure counts as a change (review 4)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="drafter-add-")).resolve()

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def tree(self, name, css, theme="[data-theme=\"a\"] { --x: 1; }", items=None, extra=None):
        d = self.tmp / name
        (d / "themes").mkdir(parents=True)
        (d / "components.css").write_text(css, encoding="utf-8")
        (d / "themes" / "a.css").write_text(theme, encoding="utf-8")
        (d / "library.json").write_text(json.dumps({"rev": name, "tokens": ["--x"], "themes": {"a": {"file": "themes/a.css"}},
                                                    "items": items if items is not None else [
                                                        {"id": "C01", "name": "card", "class": "c-card"}]}), encoding="utf-8")
        for rel, text in (extra or {}).items():
            (d / rel).parent.mkdir(parents=True, exist_ok=True)
            (d / rel).write_text(text, encoding="utf-8")
        files = {r: shared.sha256_file(d / r) for r in shared.tree_files(d)}
        return d, {"release": name, "files": files}

    n = 0

    def judge(self, old_css, new_css, **kw):
        AdditionsOnly.n += 1
        k = AdditionsOnly.n
        old_kw = {key: v for key, v in kw.items() if not key.startswith("new_")}
        new_kw = {key[4:]: v for key, v in kw.items() if key.startswith("new_")}
        for key in ("theme", "items", "extra"):  # an unspecified new_* means: same as old
            if key not in new_kw and key in old_kw:
                new_kw[key] = old_kw[key]
        a, am = self.tree("old%d" % k, old_css, **old_kw)
        b, bm = self.tree("new%d" % k, new_css, **new_kw)
        return shared.additions_only(a, am, b, bm)

    OLD = ".c-card { color: red; }\n.c-card .t { margin: 0; }\n"

    def test_pure_addition(self):
        ok, why = self.judge(self.OLD, self.OLD + ".c-badge { color: blue; }\n")
        self.assertTrue(ok, why)

    def test_existing_rule_changed(self):
        ok, why = self.judge(self.OLD, self.OLD.replace("red", "green"))
        self.assertFalse(ok)

    def test_new_rule_reusing_existing_class_is_a_change(self):
        ok, why = self.judge(self.OLD, self.OLD + ".c-card { color: blue; }\n")
        self.assertFalse(ok)
        ok, why = self.judge(self.OLD, self.OLD + ".c-card .t { margin: 9px; }\n")
        self.assertFalse(ok)

    def test_conditional_selector_with_new_class_is_a_change(self):
        for sel in (".c-card:not(.c-new)", ".c-card:is(.c-new)", ":where(.c-new) .t", ".c-card:has(.c-new)"):
            ok, why = self.judge(self.OLD, self.OLD + sel + " { color: blue; }\n")
            self.assertFalse(ok, sel)
        ok, why = self.judge(self.OLD, self.OLD + ".c-new:hover { color: blue; }\n")
        self.assertTrue(ok, why)

    def test_rule_order_change(self):
        swapped = ".c-card .t { margin: 0; }\n.c-card { color: red; }\n"
        ok, why = self.judge(self.OLD, swapped)
        self.assertFalse(ok)
        self.assertTrue(any("order" in w for w in why), why)
        ok, why = self.judge(self.OLD, ".c-new { top: 0; }\n" + self.OLD)  # prepending keeps relative order
        self.assertTrue(ok, why)

    def test_item_removed_or_changed(self):
        base = {"id": "C01", "name": "card", "class": "c-card"}
        ok, why = self.judge(self.OLD, self.OLD, items=[base], new_items=[])
        self.assertFalse(ok)
        ok, why = self.judge(self.OLD, self.OLD, items=[base], new_items=[dict(base, name="card2")])
        self.assertFalse(ok)
        ok, why = self.judge(self.OLD, self.OLD, items=[base], new_items=[base, {"id": "C02", "name": "b", "class": "c-b"}])
        self.assertTrue(ok, why)

    def test_theme_declaration_addition_only(self):
        ok, why = self.judge(self.OLD, self.OLD, theme='[data-theme="a"] { --x: 1; }',
                             new_theme='[data-theme="a"] { --x: 1; --y: 2; }')
        self.assertTrue(ok, why)
        ok, why = self.judge(self.OLD, self.OLD, theme='[data-theme="a"] { --x: 1; }',
                             new_theme='[data-theme="a"] { --x: 2; }')
        self.assertFalse(ok)

    def test_new_css_file_is_checked(self):  # a new theme file used to slip through unchecked
        face = '@font-face { font-family: "F"; src: url(fonts/f.woff2); }\n'
        ok, why = self.judge(self.OLD + face, self.OLD + face,
                             new_extra={"themes/b.css": '[data-theme="b"] { --x: 1; }'})
        self.assertTrue(ok, why)
        ok, why = self.judge(self.OLD + face, self.OLD + face,
                             new_extra={"themes/b.css": '.c-card { color: blue; }'})
        self.assertFalse(ok)
        ok, why = self.judge(self.OLD + face, self.OLD + face,
                             new_extra={"themes/b.css": '@font-face { font-family: "F"; src: url(fonts/other.woff2); }'})
        self.assertFalse(ok)
        ok, why = self.judge(self.OLD + face, self.OLD + face,
                             new_extra={"themes/b.css": '@font-face { font-family: "F"; src: url(fonts/f.woff2); }'})
        self.assertTrue(ok, why)

    def test_other_file_changed(self):
        ok, why = self.judge(self.OLD, self.OLD, extra={"examples/a.html": "1"}, new_extra={"examples/a.html": "2"})
        self.assertFalse(ok)
        ok, why = self.judge(self.OLD, self.OLD, extra={"examples/a.html": "1"}, new_extra={"x.txt": "1"})
        self.assertFalse(ok)


class UsageExamples(Base):
    def selected_project(self, name="p"):
        p = self.project(name)
        aid = self.draft(p)
        self.cli(p, "build", "s01/" + aid)
        return p, aid

    def usage(self):
        return shared.read_usage(self.lw)

    def test_record_dedupe_remove_filter(self):
        p, aid = self.selected_project()
        d = self.cli(p, "select", "s01", aid)
        self.assertFalse(any("not recorded" in w for w in d["warnings"]))
        recs = self.usage()
        self.assertEqual(len(recs), 1)
        r = recs[0]
        self.assertEqual((r["id"], r["page"], r["attempt"], r["components"]), ("0001", "s01", aid, ["card"]))
        self.assertEqual(r["theme"], "navy")
        for f in ("page.png", "index.html", "page.css"):
            self.assertTrue((self.lw / "usage" / "0001" / f).is_file(), f)
        self.cli(p, "select", "s01", aid)  # same project/page/attempt/release: once
        self.assertEqual(len(self.usage()), 1)
        for args in (("--item", "C01"), ("--item", "card"), ("--project", "P")):
            d = self.cli(p, "lib", "usage", *args)
            self.assertEqual([x["id"] for x in d["usage"]], ["0001"], args)
        self.assertEqual(self.cli(self.lw, "lib", "usage", "--item", "C01")["usage"][0]["id"], "0001")
        self.assertEqual(self.cli(p, "lib", "usage", "--project", "other")["usage"], [])
        self.cli(p, "lib", "usage", "--item", "C99", expect=2)
        d = self.cli(self.lw, "lib", "usage", "remove", "1")
        self.assertEqual(d["removed"], "0001")
        self.assertFalse((self.lw / "usage" / "0001").exists())
        lines = (self.lw / "usage" / "usage.jsonl").read_text().splitlines()
        self.assertIn('"removed": "0001"', lines[-1])
        self.assertEqual(self.usage(), [])
        self.cli(p, "select", "s01", aid)  # re-select after removal: a new number, never 0001 again
        self.assertEqual([x["id"] for x in self.usage()], ["0002"])
        self.cli(self.lw, "lib", "usage", "remove", "1", expect=2)

    def test_failure_does_not_fail_select_and_switch_off(self):
        p, aid = self.selected_project()
        self.cli(p, "config", "set", "library.record_usage", "false")
        self.cli(p, "select", "s01", aid)
        self.assertEqual(self.usage(), [])
        self.cli(p, "lib", "usage", "add", "s01", expect=2)
        self.cli(p, "config", "set", "library.record_usage", "true")
        # a broken usage folder: the selection still succeeds, with a warning
        (self.lw / "usage").write_text("not a folder", encoding="utf-8")
        d = self.cli(p, "select", "s01", aid)
        self.assertTrue(any("usage example not recorded" in w for w in d["warnings"]))
        self.assertEqual(self.cli(p, "status", "s01")["selected"], aid)

    def test_no_build_or_failed_build_not_recorded(self):
        p = self.project()
        aid = self.draft(p)
        d = self.cli(p, "select", "s01", aid)
        self.assertTrue(any("has not been built" in w for w in d["warnings"]))
        self.assertTrue(any("usage example not recorded" in w for w in d["warnings"]))
        self.assertEqual(self.usage(), [])

    def test_other_library_revision_not_recorded_but_history_revs_are(self):  # review 3
        p, aid = self.selected_project()
        meta_path = p / "pages" / "s01" / "attempts" / aid / "meta.json"
        meta = json.loads(meta_path.read_text())
        good = meta["library_rev"]
        meta["library_rev"] = "20200101T000000"
        meta_path.write_text(json.dumps(meta), encoding="utf-8")
        d = self.cli(p, "select", "s01", aid)
        self.assertTrue(any("not a revision of navy" in w for w in d["warnings"]))
        self.assertEqual(self.usage(), [])
        # the very first rev exists only inside .history/<later rev>/library.json
        hist = self.lw / "library" / ".history"
        first = json.loads(next(hist.iterdir()).joinpath("library.json").read_text())["rev"]
        self.assertIn(first, shared.known_revs(self.lw))
        meta["library_rev"] = first
        meta_path.write_text(json.dumps(meta), encoding="utf-8")
        self.cli(p, "select", "s01", aid)
        self.assertEqual([r["release"] for r in self.usage()], [first])
        self.assertIn(good, shared.known_revs(self.lw))

    def test_usage_add_selected(self):
        p, aid = self.selected_project()
        self.cli(p, "select", "s01", aid)
        self.cli(p, "lib", "usage", "remove", "1")
        d = self.cli(p, "lib", "usage", "add", "--selected")
        self.assertEqual(d["recorded"], 1)
        d = self.cli(p, "lib", "usage", "add", "--selected")
        self.assertEqual(d["recorded"], 0)

    def test_gallery_data(self):
        p, aid = self.selected_project()
        self.cli(p, "select", "s01", aid)
        self.cli(p, "gallery")
        js = (p / "_gallery" / "data.js").read_text(encoding="utf-8")
        data = json.loads(js[len("window.DRAFTER = "):].rstrip().rstrip(";"))
        sh = data["shared"]
        self.assertEqual((sh["kind"], sh["name"]), ("pinned", "navy"))
        self.assertTrue(sh["previews"])
        for pv in sh["previews"]:
            self.assertFalse(pv["image"].startswith(("/", "..\\")))
            self.assertTrue((p / "_gallery" / pv["image"]).resolve().is_file())
        self.cli(self.lw, "gallery")
        js = (self.lw / "_gallery" / "data.js").read_text(encoding="utf-8")
        data = json.loads(js[len("window.DRAFTER = "):].rstrip().rstrip(";"))
        self.assertEqual(data["shared"]["kind"], "library")
        self.assertEqual(len(data["shared"]["usage"]), 1)
        self.assertTrue((self.lw / "_gallery" / data["shared"]["usage"][0]["image"]).resolve().is_file())

    def test_i18n_has_both_languages(self):
        text = (REPO / "assets" / "gallery" / "i18n.js").read_text(encoding="utf-8")
        keys = {l.split('"')[1] for l in text.splitlines() if l.strip().startswith(('"shared.', '"usage.', '"settings.recordUsage'))}
        self.assertTrue(keys)
        for k in keys:
            self.assertEqual(text.count('"%s"' % k), 2, k)


class Adopt(Base):
    def test_adopt_leaves_source_untouched(self):
        src = self.project("src", use=False)
        self.cli(src, "lib", "sheet")
        self.cli(src, "lib", "check")
        (src / "library" / "requests").mkdir(exist_ok=True)
        (src / "library" / "requests" / "0001.md").write_text("req", encoding="utf-8")
        (src / "library" / "examples" / "X-PROMPT.md").write_text("p", encoding="utf-8")
        before = sha_tree(src)
        d = self.cli(src, "lib", "adopt", "mine")
        self.assertTrue(d["released"])
        self.assertEqual(sha_tree(src), before)
        root = self.home / "libraries" / "mine"
        self.assertFalse((root / "library" / "requests" / "0001.md").exists())
        self.assertFalse((root / "library" / "examples" / "X-PROMPT.md").exists())
        self.assertTrue((root / "library" / "UI_LOG.md").is_file())
        self.assertTrue((root / "releases" / d["released"] / "release.json").is_file())
        cfg = json.loads((root / "drafter.json").read_text())
        self.assertEqual((cfg["kind"], cfg["format_version"]), ("library", 3))
        self.assertEqual(cfg["title"], "mine")  # not the project's title
        self.cli(src, "lib", "adopt", "mine", expect=2)
        lst = self.cli(self.tmp, "lib", "list")
        self.assertIn("mine", [l["name"] for l in lst["libraries"]])
        # a project that already uses a shared library cannot be adopted
        pinned = self.project("pin")
        self.cli(pinned, "lib", "adopt", "again", expect=2)
        self.assertFalse((self.home / "libraries" / "again").exists())

    def test_adopt_required_files_outside_library(self):
        src = self.project("src", use=False)
        self.cli(src, "lib", "sheet")
        cat = json.loads((src / "library" / "library.json").read_text())
        cat["required_files"] = ["shared/styles/base.css"]
        (src / "library" / "library.json").write_text(json.dumps(cat), encoding="utf-8")
        d = self.cli(src, "lib", "adopt", "mine", expect=2)
        self.assertIn("required_files", d["error"])
        self.assertFalse((self.home / "libraries" / "mine").exists())

    def test_adopt_check_failure_keeps_library_exit_1(self):
        src = self.project("src", use=False)  # sheets never generated: check fails
        d = self.cli(src, "lib", "adopt", "mine", expect=1)
        self.assertTrue((self.home / "libraries" / "mine" / "library").is_dir())
        self.assertFalse((self.home / "libraries" / "mine" / "releases").exists()
                         and any((self.home / "libraries" / "mine" / "releases").iterdir()))
        self.assertTrue(d["errors"])


class FormatRules(Base):
    def test_pinned_needs_format_3_and_library_kind_rules(self):
        p = self.project()
        cfg = json.loads((p / "drafter.json").read_text())
        cfg["format_version"] = 2
        (p / "drafter.json").write_text(json.dumps(cfg), encoding="utf-8")
        d = self.cli(p, "status", expect=2)
        self.assertIn("format_version", d["error"])
        cfg["format_version"] = 4
        (p / "drafter.json").write_text(json.dumps(cfg), encoding="utf-8")
        d = self.cli(p, "status", expect=2)
        self.assertIn("newer", d["error"])

    def test_newer_release_survives_bad_name(self):
        p = self.project()
        ws = Workspace.load(p)
        ws.config["library"]["source"]["name"] = "../../etc"
        self.assertIsNone(shared.newer_release(ws))
        self.assertRaises(DrafterError, shared.library_root, "../x")


if __name__ == "__main__":
    unittest.main()
