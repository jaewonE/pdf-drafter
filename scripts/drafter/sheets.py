"""Assemble library sheets and merge selected, target-scoped CSS and examples."""
from __future__ import annotations

from html import escape
from html.parser import HTMLParser
import json
import re
import tempfile
from pathlib import Path

from . import css, state
from .ids import page_group, parse_attempt
from .library import STYLE_FILES, generate, load_catalog, log_entry, scoped_path, snapshot_locked
from .library import theme_for
from .util import DrafterError, file_lock, rel_posix, write_text_atomic

SHEETS = {"tpl": ("Templates", "template"), "cmp": ("Components", "component"),
          "thm": ("Themes", "theme"), "elm": ("Elements", "element")}
BASE = "r00-a"


class FragmentFacts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.classes = set()
        self.components = set()
        self.templates = set()
        self.slots = []
        self.items = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.classes.update((a.get("class") or "").split())
        if a.get("data-component"):
            self.components.add(a["data-component"])
        if a.get("data-template"):
            self.templates.add(a["data-template"])
        if a.get("data-slot"):
            self.slots.append(a["data-slot"])
        if a.get("data-sheet-item"):
            self.items.append(a["data-sheet-item"])


def fragment_facts(text):
    parser = FragmentFacts()
    parser.feed(text)
    parser.close()
    return parser


VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class _PageTag(HTMLParser):
    """Find the start tag that serves as the page box of a template example."""

    def __init__(self, text):
        super().__init__()
        self.lines = [0]
        for line in text.split("\n"):
            self.lines.append(self.lines[-1] + len(line) + 1)
        self.stack = []
        self.page = None   # first element with class "page"
        self.roots = []    # top-level elements; None stands for top-level text
        self.feed(text)
        self.close()

    def handle_starttag(self, tag, attrs):
        line, column = self.getpos()
        start = self.lines[line - 1] + column
        found = (start, start + len(self.get_starttag_text()), tag, attrs)
        if not self.stack:
            self.roots.append(found)
        if self.page is None and "page" in (dict(attrs).get("class") or "").split():
            self.page = found
        if tag not in VOID_TAGS:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in self.stack:
            while self.stack.pop() != tag:
                pass

    def handle_data(self, data):
        if not self.stack and data.strip():
            self.roots.append(None)


def template_page(text, ident, theme):
    """The example as a full page, as a page draft would use it.

    The page box is the example's own `.page`, or its single `data-template` root, or a new
    element around anything else. It gets the draft's theme and the `data-sheet-item` mark.
    """
    marks = {"data-theme": theme, "data-sheet-item": ident}
    facts = _PageTag(text)
    box = facts.page
    if box is None and len(facts.roots) == 1 and facts.roots[0] and "data-template" in dict(facts.roots[0][3]):
        box = facts.roots[0]
    if box is None:
        return '<section class="page" data-theme="%s" data-sheet-item="%s">%s</section>' % (
            escape(theme), escape(ident), text)
    start, end, tag, attrs = box
    attrs = dict(attrs)
    classes = (attrs.get("class") or "").split()
    if "page" not in classes:
        attrs["class"] = " ".join(["page"] + classes)
    attrs.update(marks)
    opening = "<%s%s>" % (tag, "".join(
        " " + name if value is None else ' %s="%s"' % (name, escape(value)) for name, value in attrs.items()))
    return text[:start] + opening + text[end:]


def item_label(item):
    return "%s · %s" % (item["id"], item["name"])


def expected_items(catalog, prefix):
    kind = SHEETS[prefix][1]
    if kind == "theme":
        return list(catalog["themes"])
    return [item["id"] for item in catalog["items"] if item["kind"] == kind and not item.get("deprecated")]


def targets_for(ws, page, targets):
    if not ws.is_sheet(page):
        if targets:
            raise DrafterError("--target is for library sheet rounds")
        return []
    if not targets:
        raise DrafterError("sheet rounds require at least one --target ID")
    catalog = load_catalog(ws)
    allowed = set(catalog["themes"]) | {item["id"] for item in catalog["items"]}
    unknown = set(targets) - allowed
    if unknown:
        raise DrafterError("unknown library targets: %s" % ", ".join(sorted(unknown)))
    return list(dict.fromkeys(targets))


def _owners(ws, catalog):
    owners = {}
    for item in catalog["items"]:
        if item["kind"] in STYLE_FILES and item.get("class"):
            owners[item["id"]] = ("." + item["class"], ws.library_dir / STYLE_FILES[item["kind"]])
        elif item["kind"] == "template":
            # Template-specific styling belongs in layouts.css.
            owners[item["id"]] = ('[data-template="%s"]' % item["name"], ws.library_dir / "layouts.css")
    return owners


def _selector_owners(selector, owners):
    # A target must bound the subject of the rule. Owners in pseudo-class
    # arguments are ambiguous, and sibling combinators can escape an owner.
    mask = []
    depth = 0
    offset = 0
    for token in css.LEX.finditer(selector):
        char = token.group()
        start, end = token.span()
        mask.append(" " * (start - offset) if depth else selector[offset:start])
        if char == "(":
            depth += 1
        mask.append(" " * (end - start) if depth else char)
        if char == ")":
            depth -= 1
        offset = end
    mask.append(selector[offset:])
    scoped = "".join(mask)
    if re.search(r"[+~](?!=)", css.LEX.sub(lambda match: "" if match.group()[0] in ('"', "'") else match.group(), scoped)):
        return set()
    selector = scoped
    matches = []
    for ident, (anchor, _) in owners.items():
        if anchor.startswith("."):
            hit = re.search(re.escape(anchor) + r"(?![-\w])", selector)
        else:
            attr, name = anchor[1:-1].split("=")
            name = re.escape(name.strip('"'))
            hit = re.search(r"""\[\s*%s\s*=\s*(?:"%s"|'%s'|%s)\s*\]""" % (attr, name, name, name), selector)
        if hit:
            matches.append((hit.start(), ident))
    if not matches:
        return set()
    first = min(index for index, _ in matches)
    return {ident for index, ident in matches if index == first}


def patch_plan(ws, catalog, adir, targets):
    """Return destination CSS rules, example replacements and conflicts."""
    patch = adir / "lib-patch"
    owners = _owners(ws, catalog)
    replacements = {}
    fragments = {}
    skipped = []
    duplicate = set()
    path = patch / "patch.css"
    if path.is_file():
        text = path.read_text(encoding="utf-8")
        parsed = list(css.rules(text))
        # Non-block statements have no target selector (e.g. @import).
        last = 0
        for rule in parsed:
            if css.uncomment(text[last:rule.start]).strip():
                skipped.append("untargeted CSS statement before " + rule.selector)
            last = rule.end
            selectors = list(css.selectors(rule))
            ids = [_selector_owners(selector, owners) for selector in selectors]
            if not ids or any(len(found) != 1 or found - set(targets) for found in ids):
                skipped.append("selector outside targets: " + rule.selector)
                continue
            files = {owners[ident][1] for found in ids for ident in found}
            if len(files) != 1:
                skipped.append("selector spans multiple CSS files: " + rule.selector)
                continue
            file = files.pop()
            key = css.selector_key(rule.selector)
            existing = [r for r in css.rules(file.read_text(encoding="utf-8"))
                        if css.selector_key(r.selector) == key]
            if len(existing) > 1 or (existing and rule.selector.startswith("@") and
                    any(len(found) != 1 or found - set(targets)
                        for found in (_selector_owners(selector, owners) for selector in css.selectors(existing[0])))):
                skipped.append("ambiguous or shared rule: " + rule.selector)
                continue
            by_selector = replacements.setdefault(file, {})
            if key in by_selector or (file, key) in duplicate:
                if (file, key) not in duplicate:
                    skipped.append("duplicate patch selector: " + rule.selector)
                duplicate.add((file, key))
                by_selector.pop(key, None)
                continue
            by_selector[key] = text[rule.start:rule.end].strip()
        if css.uncomment(text[last:]).strip():
            skipped.append("untargeted CSS statement at end of patch")
    examples_dir = patch / "examples"
    if examples_dir.is_dir():
        by_file = {Path(item["example"]).name: item for item in catalog["items"] if item.get("example")}
        for candidate in sorted(examples_dir.iterdir()):
            item = by_file.get(candidate.name)
            if not candidate.is_file() or not item or item["id"] not in targets:
                skipped.append("example outside targets: " + candidate.name)
            else:
                fragments[scoped_path(ws.library_dir, item["example"])] = candidate
    return replacements, fragments, skipped


def _theme_example(name, tokens):
    swatches = "".join(
        '<div><div class="sheet-swatch" style="background:var(%s)"></div>%s</div>' % (t, escape(t))
        for t in tokens if t.startswith("--color-"))
    samples = "".join('<div style="font-size:var(%s)">%s · Aa 한글</div>' % (t, escape(t))
                      for t in tokens if t.startswith("--size-"))
    return ('<article class="sheet-theme" data-sheet-item="{0}" data-theme="{0}">'
            '<strong>{0}</strong><div class="sheet-swatches">{1}</div><div>{2}</div>'
            '<div class="sheet-backgrounds"><div class="bg-cover">Cover</div>'
            '<div class="bg-content">Content</div></div></article>').format(escape(name), swatches, samples)


def _example(ws, item, overrides):
    from .export import inline_html
    path = scoped_path(ws.library_dir, item.get("example"))
    source = overrides.get(path, path)
    if not source.is_file():
        raise DrafterError("missing example for %s: %s" % (item["id"], path), 1)
    # Relative assets still resolve correctly when the fragment is assembled elsewhere.
    text, _ = inline_html(source, base=path.parent)
    return text


def assemble(ws, sheet, adir, meta, catalog):
    from .export import inline_css
    prefix = page_group(sheet)
    theme = meta.get("theme") or theme_for(ws)
    base_meta = ws.read_meta(sheet, BASE)[0]
    ids = meta.get("sheet_items", base_meta.get("sheet_items", []))
    if not isinstance(ids, list):
        raise DrafterError("invalid sheet item list for %s" % sheet)
    catalog_items = {item["id"]: item for item in catalog["items"]}
    patch_css, examples, skipped = patch_plan(ws, catalog, adir, meta.get("targets", []))
    overlay = []
    for file, rules in patch_css.items():
        overlay.append(inline_css("\n".join(rules.values()), file.parent, set(), []))
    fragments = []
    for ident in ids:
        if prefix == "thm":
            if ident in catalog["themes"]:
                fragments.append(_theme_example(ident, catalog["tokens"]))
            continue
        if ident not in catalog_items:
            # A historical sheet can still be opened in its stand-alone build.
            continue
        item = catalog_items[ident]
        text = _example(ws, item, examples)
        if prefix == "tpl":
            fragments.append(template_page(text, ident, theme))
            continue
        fragments.append('<article data-sheet-item="%s"><strong class="sheet-id">%s</strong>%s</article>'
                         % (escape(ident), escape(item_label(item)), text))
    # Show all themes side by side when they fit and paginate narrow sheets.
    columns = min(len(ids), max(1, (ws.width - 64) // 330)) if prefix == "thm" else 1
    styles = """
.sheet { display: flex; flex-direction: column; gap: var(--gap); }
.sheet h1 { margin: 0; font: var(--size-h2)/1.2 var(--font-heading); }
.sheet-items { display: grid; grid-template-columns: repeat(%d, minmax(0, 1fr)); gap: var(--gap); }
.sheet-id { display: block; margin-bottom: var(--gap); color: var(--color-muted); }
.sheet-theme { background: var(--color-surface); color: var(--color-text); padding: var(--gap);
  border: var(--line-width) solid var(--color-line); display: grid; gap: var(--gap); }
.sheet-swatches, .sheet-backgrounds { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--gap); }
.sheet-swatch, .sheet-backgrounds > div { min-height: calc(2 * var(--gap)); border: var(--line-width) solid var(--color-line); }
""" % max(1, columns)
    title = SHEETS[prefix][0]
    if prefix == "tpl":
        # A template sheet is the template itself at page size. Nothing of the
        # sheet (styles, title, labels, the `sheet` class) may reach it; the
        # gallery shows the item's ID and name.
        styles = ""
        body = "\n".join(fragments) or '<section class="page" data-theme="%s"></section>' % escape(theme)
    else:
        body = ('<section class="page sheet" data-theme="%s"><h1>%s · %s</h1><div class="sheet-items">%s</div></section>'
                % (escape(theme), escape(sheet), escape(title), "\n".join(fragments)))
    head = '<link rel="stylesheet" href="%s">\n<style>%s</style>\n<style>%s</style>' % (
        escape(rel_posix(ws.library_dir / "library.css", adir)), styles, "\n".join(overlay))
    script = ""
    if prefix != "thm":
        script = """<script>
const theme = new URLSearchParams(location.search).get("theme");
if (%s.includes(theme)) {
  document.querySelectorAll(".page").forEach(page => page.dataset.theme = theme);
}
</script>""" % json.dumps(list(catalog["themes"]))
    markup = ('<!doctype html>\n<html lang="%s"><meta charset="utf-8"><title>%s %s</title>\n%s\n'
              '<body>%s%s</body></html>\n'
              % (escape(ws.lang), escape(sheet), escape(title), head, body, script))
    write_text_atomic(adir / "index.html", markup)
    return skipped


def _build_base(ws, sheet, ids, catalog):
    from .build import build_attempt
    from .rounds import _new_meta
    page = ws.page_dir(sheet)
    brief = page / "BRIEF.md"
    if not brief.exists():
        write_text_atomic(brief, "# %s %s — brief\n\n## Round 0\n\nGenerated library examples.\n"
                          % (sheet, SHEETS[page_group(sheet)][0]))
    adir = ws.attempt_dir(sheet, BASE)
    adir.mkdir(parents=True, exist_ok=True)
    meta, _ = ws.read_meta(sheet, BASE)
    if not meta:
        meta = _new_meta(sheet, BASE, None, [])
    title = SHEETS[page_group(sheet)][0]
    if page_group(sheet) == "tpl":
        title = ", ".join(item_label(item) for item in catalog["items"] if item["id"] in ids) or title
    meta.update({"title": title, "theme": theme_for(ws),
                 "sheet_items": ids, "targets": [], "ui_requests": []})
    ws.write_meta(sheet, BASE, meta)
    return build_attempt(ws, sheet, BASE, catalog=catalog)


def _sheet_number(ws, prefix, start):
    for number in range(start, 100):
        sheet = "%s%02d" % (prefix, number)
        if ws.is_sheet(sheet):
            return number, sheet
    raise DrafterError("sheet IDs are exhausted for %s" % prefix)


def build_sheets(ws, sheet=None):
    with file_lock(ws.runtime_dir / "sheets.lock", timeout=120):
        catalog = load_catalog(ws)
        generate(ws, catalog)
        return _build_sheets(ws, catalog, sheet)


def _measure_sheet(ws, sheet, ids, catalog):
    from . import render
    from .util import CHECK_JS
    # Use the real page box to determine where a sheet breaks. Stage the
    # probes away from the base drafts so selection and previews stay intact.
    ws.sheets_dir.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".measure-", dir=ws.sheets_dir) as tmp:
        adir = Path(tmp)
        assemble(ws, sheet, adir, {"theme": catalog["default_theme"], "sheet_items": ids}, catalog)
        result = render.render(adir / "index.html", adir / "check.pdf", None, ws.width, ws.height,
                               ws.root, CHECK_JS, {"width": ws.width, "height": ws.height, "library_sheet": True})
        if not result.get("ok") or result.get("check_error"):
            raise DrafterError("cannot measure sheet %s: %s" %
                               (sheet, result.get("check_error") or result.get("error")), 1)
        return bool(result["check"]["overflow"])


def _build_sheets(ws, catalog, sheet):
    from .gallery import refresh_quiet
    results = {}
    if sheet and (not parse_sheet_id(ws, sheet)):
        raise DrafterError("invalid library sheet ID %r" % sheet)
    prefixes = (page_group(sheet),) if sheet else SHEETS
    for prefix in prefixes:
        pending = expected_items(catalog, prefix)
        next_number = 1
        while pending:
            number, current = _sheet_number(ws, prefix, next_number)
            # One template fills a whole sheet; other kinds share one while they fit.
            limit = {"thm": len(pending), "tpl": 1}.get(prefix, min(12, len(pending)))
            while limit > 1 and _measure_sheet(ws, current, pending[:limit], catalog):
                limit = (limit + 1) // 2
            if not sheet or sheet == current:
                results[current] = _build_base(ws, current, pending[:limit], catalog)
                if sheet:
                    break
            pending = pending[limit:]
            next_number = number + 1
        # Retain old IDs and their feedback/history but clear auto-generated
        # pages that no longer have items. Historical attempts are untouched.
        for old in ws.sheet_ids():
            if page_group(old) == prefix and old not in results and (not sheet or sheet == old):
                results[old] = _build_base(ws, old, [], catalog)
    warnings = []
    if sheet and sheet not in results:
        raise DrafterError("sheet %s has no examples" % sheet)
    warning = refresh_quiet(ws)
    if warning:
        warnings.append(warning)
    chosen = {sheet: results[sheet]} if sheet else results
    return {"sheets": chosen, "warnings": warnings, "ok": all(r["ok"] for r in results.values())}


def parse_sheet_id(ws, sheet):
    from .ids import is_page_id
    return is_page_id(sheet) and ws.is_sheet(sheet)


def check_sheets(ws, catalog, contrast=None, warnings=None):
    from .build import read_build
    errors = []
    for prefix in SHEETS:
        seen = []
        for sheet in ws.sheet_ids():
            if page_group(sheet) != prefix:
                continue
            meta, _ = ws.read_meta(sheet, BASE)
            ids = meta.get("sheet_items", [])
            index = ws.attempt_dir(sheet, BASE) / "index.html"
            built = read_build(ws, sheet, BASE) or {}
            if warnings is not None and ws.checks.get("single_page", True):
                single = built.get("checks", {}).get("single_page", {})
                for item in single.get("items", []):
                    if isinstance(item, dict) and item.get("kind") == "page_box":
                        warnings.append("%s/%s: %s" % (sheet, BASE, item["detail"]))
            if contrast is not None and prefix != "thm":
                current = (built.get("library_rev") == catalog["rev"] and
                           meta.get("theme") == catalog["default_theme"])
                contrast[sheet] = built.get("checks", {}).get("contrast") if current else None
            if not built.get("ok") or built.get("sheet_overflow"):
                errors.append("%s/%s: sheet has no passing build" % (sheet, BASE))
            if meta.get("library_rev") != catalog["rev"]:
                errors.append("%s/%s: sheet needs regeneration for rev %s" % (sheet, BASE, catalog["rev"]))
            if not index.is_file() or fragment_facts(index.read_text(encoding="utf-8")).items != ids:
                errors.append("%s: sheet items differ from its item list" % sheet)
            seen.extend(ids)
        if sorted(seen) != sorted(expected_items(catalog, prefix)):
            errors.append("%s sheets do not match the catalog; run lib sheet" % SHEETS[prefix][0])
    return errors


def round_active(ws):
    for page in ws.page_ids():
        ids = ws.attempt_ids(page)
        for aid in ids:
            if parse_attempt(aid).round > 0 and ws.read_meta(page, aid)[0].get("status") in ("pending", "needs-ui"):
                return True
    return False


def apply_patch(ws, sheet, attempt):
    from .library import check_catalog
    adir = ws.require_attempt(sheet, attempt)
    if not ws.is_sheet(sheet) or state.selected(state.load(ws.root), sheet) != attempt:
        raise DrafterError("lib apply requires the selected draft of a library sheet")
    if round_active(ws):
        raise DrafterError("a page round is still active; apply the patch after it ends")
    meta, _ = ws.read_meta(sheet, attempt)
    with file_lock(ws.runtime_dir / "config.lock"):
        catalog = load_catalog(ws)
        try:
            replacements, examples, skipped = patch_plan(ws, catalog, adir, meta.get("targets", []))
        except ValueError as exc:
            raise DrafterError("invalid patch CSS: %s" % exc, 1)
        updates = {}
        for file, by_key in replacements.items():
            old = file.read_text(encoding="utf-8")
            remaining = dict(by_key)
            for rule in reversed(list(css.rules(old))):
                text = remaining.pop(css.selector_key(rule.selector), None)
                if text is not None:
                    lead = old[rule.start:rule.end].split(rule.selector, 1)[0]
                    old = old[:rule.start] + lead + text + old[rule.end:]
            if remaining:
                old = old.rstrip() + "\n\n" + "\n\n".join(remaining.values()) + "\n"
            if old != file.read_text(encoding="utf-8"):
                updates[file] = old
        for file, source in examples.items():
            text = source.read_text(encoding="utf-8")
            if not file.is_file() or file.read_text(encoding="utf-8") != text:
                updates[file] = text
        if updates:
            snapshot_locked(ws, catalog, "Apply %s/%s" % (sheet, attempt))
            for file, text in updates.items():
                write_text_atomic(file, text)
            st = state.load(ws.root)
            affected = [p for p in ws.page_ids() if state.selected(st, p)]
            entry = ["- action: applied %s/%s (%s)" % (sheet, attempt, ", ".join(meta.get("targets", []))),
                     "- affects: selected pages on earlier revisions: " + (", ".join(affected) or "none")]
        else:
            entry = ["- action: %s/%s has no applicable changes" % (sheet, attempt)]
        if skipped:
            entry.extend("- skipped: " + problem for problem in skipped)
        log_entry(ws, catalog, "\n".join(entry))
    if updates:
        build_sheets(ws)
    errors = check_catalog(ws, load_catalog(ws))
    return {"rev": catalog["rev"], "updated": [rel_posix(p, ws.library_dir) for p in updates],
            "skipped": skipped, "errors": errors, "ok": not errors and not skipped}
