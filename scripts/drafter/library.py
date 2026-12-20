"""The design catalog, revisions, themes, and structural validation."""
from __future__ import annotations

import re
import shutil
from . import css, render
from .brief import render_template
from .util import ASSETS, DrafterError, file_lock, now_iso, read_json, rel_posix, unique_stamp
from .util import write_json_atomic, write_text_atomic

NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
KINDS = {"element": "E", "component": "C", "layout": "L", "template": "T"}
STYLE_FILES = {"element": "elements.css", "component": "components.css", "layout": "layouts.css"}
PREFIX_CLASSES = {"element": "el-", "component": "c-", "layout": "layout-"}
LAYOUT_VARS = ["--cols", "--rows", "--span"]
TOKENS = {
    "--color-primary": "#0b5394",
    "--color-primary-dark": "#0b3158",
    "--color-accent": "#2176ae",
    "--color-text": "#18252f",
    "--color-muted": "#4b5b6a",
    "--color-surface": "#ffffff",
    "--color-line": "#c9d4df",
    "--font-heading": "Helvetica Neue, sans-serif",
    "--font-body": "Helvetica Neue, sans-serif",
    "--size-title": "44px",
    "--size-h2": "28px",
    "--size-body": "20px",
    "--size-caption": "16px",
    "--gap": "16px",
    "--page-pad": "32px",
    "--radius-card": "12px",
    "--line-width": "2px",
}
START = "<!-- generated:catalog"
END = "<!-- /generated:catalog -->"
GENERIC_FONTS = {"serif", "sans-serif", "monospace", "cursive", "fantasy", "system-ui", "ui-serif",
                 "ui-sans-serif", "ui-monospace", "ui-rounded", "emoji", "math", "fangsong", "-apple-system",
                 "blinkmacsystemfont"}


def scoped_path(parent, relative):
    if not isinstance(relative, str) or not relative:
        raise DrafterError("expected a path relative to %s" % parent)
    path = (parent / relative).resolve()
    if path == parent.resolve() or not path.is_relative_to(parent.resolve()):
        raise DrafterError("%r must be inside %s" % (relative, parent))
    return path


def load_catalog(ws):
    path = ws.library_dir / "library.json"
    if not ws.library_enabled or not path.is_file():
        raise DrafterError("no design library; run lib init")
    catalog = read_json(path)
    if (not isinstance(catalog, dict) or catalog.get("format_version") != 1
            or not isinstance(catalog.get("rev"), str) or not isinstance(catalog.get("items"), list)
            or not isinstance(catalog.get("themes"), dict) or not isinstance(catalog.get("tokens"), list)
            or not isinstance(catalog.get("layout_vars"), list)):
        raise DrafterError("invalid library/library.json catalog")
    return catalog


def theme_for(ws, name=None):
    if not ws.library_enabled:
        if name is not None:
            raise DrafterError("--theme requires a design library (run lib init)")
        return None
    catalog = load_catalog(ws)
    if name is None:
        name = effective_default_theme(ws, catalog)
    if not isinstance(name, str) or not NAME.fullmatch(name) or name not in catalog["themes"]:
        raise DrafterError("unknown theme %r; choose from %s" % (name, ", ".join(catalog["themes"])))
    return name


def effective_default_theme(ws, catalog):
    """Pinned projects keep their default theme in drafter.json (d4.0); others in library.json."""
    return ws.library_default_theme or catalog.get("default_theme")


def theme_path(ws, catalog, name):
    entry = catalog["themes"].get(name)
    if not NAME.fullmatch(name) or not isinstance(entry, dict):
        raise DrafterError("invalid theme %r" % name)
    path = scoped_path(ws.library_dir, entry.get("file"))
    if not path.is_relative_to(ws.library_dir / "themes"):
        raise DrafterError("theme %s must point to a file inside library/themes" % name)
    return path


def _theme_css(name, tokens):
    values = "\n".join("  %s: %s;" % (key, TOKENS.get(key, "initial")) for key in tokens)
    return '[data-theme="%s"] {\n%s\n}\n' % (name, values)


def scaffold(ws, theme="blue"):
    if not NAME.fullmatch(theme):
        raise DrafterError("theme name must be kebab-case")
    path = ws.library_dir
    path.mkdir(exist_ok=True)
    if (path / "library.json").is_file():
        raise DrafterError("library already exists; refusing to overwrite")
    for folder in ("themes", "fonts", "examples", "requests", "sheets"):
        (path / folder).mkdir(exist_ok=True)
    file = "themes/%s.css" % theme
    catalog = {"format_version": 1, "rev": unique_stamp(path / ".history"), "tokens": list(TOKENS),
               "layout_vars": LAYOUT_VARS, "themes": {theme: {"file": file}},
               "default_theme": theme, "items": []}
    files = {"elements.css": "/* Library element rules */\n",
             "components.css": "/* Library component rules */\n",
             "layouts.css": render_template(ASSETS / "init/library/layouts.css",
                                            {"width": ws.width, "height": ws.height}),
             file: _theme_css(theme, catalog["tokens"]),
             "LIBRARY.md": "# Library\n\n" + START + " -->\n" + END + "\n\n## Principles\n\n## Precedents\n",
             "UI_LOG.md": "# UI log\n"}
    for name, content in files.items():
        if not (path / name).exists():
            write_text_atomic(path / name, content)
    generate(ws, catalog)
    write_json_atomic(path / "library.json", catalog)
    return catalog


def init_library(ws, theme=None):
    with ws.edit_config():
        if (ws.library_dir / "library.json").is_file():
            if theme:
                raise DrafterError("library already exists; use theme add to add a theme")
            ws.config.setdefault("library", {})["enabled"] = True
            return load_catalog(ws)
        catalog = scaffold(ws, theme or "blue")
        ws.config.setdefault("library", {})["enabled"] = True
        return catalog


def generate(ws, catalog):
    root = ws.library_dir
    theme_files = [rel_posix(theme_path(ws, catalog, t), root) for t in catalog["themes"]]
    imports = theme_files + list(STYLE_FILES.values())
    write_text_atomic(root / "library.css", "".join('@import "%s";\n' % f for f in imports))
    file = root / "LIBRARY.md"
    original = file.read_text(encoding="utf-8")
    start = original.find(START)
    start = original.find("-->", start) + 3 if start >= 0 else 0
    end = original.find(END)
    if not start or end < start:
        raise DrafterError("LIBRARY.md is missing its generated catalog markers")
    rows = ["| ID | Kind | Name | Purpose | Slots / fits | Example |", "|---|---|---|---|---|---|"]
    for item in catalog["items"]:
        info = ", ".join(item.get("slots") or item.get("areas") or []) or item.get("fits", "")
        parts = [item.get(k, "") for k in ("id", "kind", "name", "purpose")] + [info, item.get("example", "")]
        rows.append("| " + " | ".join(str(v).replace("|", r"\|").replace("\n", " ") for v in parts) + " |")
    rows.extend(["", "Layout variables: " + ", ".join("\x60%s\x60" % v for v in catalog["layout_vars"]), ""])
    write_text_atomic(file, original[:start] + "\n" + "\n".join(rows) + "\n" + original[end:])


def log_entry(ws, catalog, text):
    path = ws.ui_log_path
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        write_text_atomic(path, "# UI log\n")
    with path.open("a", encoding="utf-8") as f:
        f.write("\n## %s · rev %s\n%s\n" % (now_iso(), catalog["rev"], text.strip()))


def snapshot_locked(ws, catalog, reason):
    if not reason.strip():
        raise DrafterError("snapshot reason is required")
    root = ws.library_dir
    history = root / ".history"
    rev = unique_stamp(history)
    history.mkdir(exist_ok=True)
    if rev == catalog["rev"]:
        base = rev
        n = 2
        while (history / ("%s-%d" % (base, n))).exists():
            n += 1
        rev = "%s-%d" % (base, n)
    saved = history / rev
    shutil.copytree(root, saved, ignore=lambda directory, names:
                    {name for name in (".history", "sheets") if directory == str(root) and name in names})
    catalog["rev"] = rev
    write_json_atomic(root / "library.json", catalog)
    log_entry(ws, catalog, "- snapshot: %s" % reason)
    return {"rev": rev, "snapshot": str(saved)}


def snapshot(ws, reason):
    with file_lock(ws.runtime_dir / "config.lock"):
        return snapshot_locked(ws, load_catalog(ws), reason)


def add_theme(ws, name, source=None):
    if not NAME.fullmatch(name):
        raise DrafterError("theme name must be kebab-case")
    with file_lock(ws.runtime_dir / "config.lock"):
        catalog = load_catalog(ws)
        path = ws.library_dir / "themes" / (name + ".css")
        if name in catalog["themes"] or path.exists():
            raise DrafterError("theme %r already exists; refusing to overwrite" % name)
        if source:
            theme_for(ws, source)
            text = theme_path(ws, catalog, source).read_text(encoding="utf-8")
            text = re.sub(r"""(\[\s*data-theme\s*=\s*)(?:"{0}"|'{0}'|{0})(?=\s*\])""".format(re.escape(source)),
                          lambda m: m[1] + '"' + name + '"', text)
        else:
            text = _theme_css(name, catalog["tokens"])
        snapshot_locked(ws, catalog, "Add theme %s" % name)
        write_text_atomic(path, text)
        catalog["themes"][name] = {"file": rel_posix(path, ws.library_dir)}
        if source:
            catalog["themes"][name]["source"] = source
        write_json_atomic(ws.library_dir / "library.json", catalog)
        generate(ws, catalog)
        log_entry(ws, catalog, "- action: added theme %s" % name)
        return catalog


def _font_names(value):
    return [v.strip().strip("'\"") for v in css.split_top(value, ",") if v.strip()]


def check_theme_files(ws, catalog, errors, warnings=None, info=None):
    """Theme tokens and fonts. Shared by `lib check` in every kind of folder."""
    root = ws.library_dir
    fonts = set()
    for name in catalog["themes"]:
        try:
            path = theme_path(ws, catalog, name)
            theme_rules = list(css.rules(path.read_text(encoding="utf-8")))
            own = re.compile(r"""\[data-theme\s*=\s*(?:"{0}"|'{0}'|{0})\s*\]$""".format(re.escape(name)))
            values = {key: value for rule in theme_rules if own.fullmatch(rule.selector.strip())
                      for key, value in css.declarations(rule.body)}
            missing = sorted(set(catalog["tokens"]) - {k for k, v in values.items() if v and v != "initial"})
            if missing:
                errors.append("theme %s: missing tokens %s" % (name, ", ".join(missing)))
            local = set()
            for rule in theme_rules:
                if rule.selector != "@font-face":
                    continue
                props = dict(css.declarations(rule.body))
                for url in re.findall(r"""url\(\s*['"]?([^)'"]+)""", props.get("src", "")):
                    if re.match(r"(?i)^(https?:|//|data:)", url):
                        continue
                    font = (path.parent / url.strip()).resolve()
                    if font.is_relative_to(root / "fonts") and font.is_file():
                        local.update(f.lower() for f in _font_names(props.get("font-family", "")))
                    else:
                        errors.append("theme %s: missing library font file %s" % (name, url))
            for key, value in values.items():
                if key.startswith("--font-") and not value.startswith("var("):
                    fonts.update(f for f in _font_names(value)
                                 if f.lower() not in local | GENERIC_FONTS and f != "initial")
        except (DrafterError, KeyError, OSError, ValueError) as exc:
            errors.append("theme %s: %s" % (name, exc))
    if fonts:
        found = render.installed_fonts(sorted(fonts))
        errors.extend("font is neither installed nor in library/fonts: %s" % f for f in sorted(fonts - set(found)))
        allow_outlines = ws.checks.get("type3_fonts", True) == "allow-outlines"
        for f in sorted(fonts & set(found)):
            if allow_outlines:
                if info is not None:
                    info.append("font %s is not a local file in library/fonts (allowed by checks.type3_fonts = allow-outlines)" % f)
            elif warnings is not None:
                # Installed fonts differ between computers and OSes (DESIGN §14.3).
                warnings.append("font %s is not a local file in library/fonts: it may look different on another OS; "
                                "provide a font file in library/fonts/, or accept system fonts: "
                                "config set checks.type3_fonts allow-outlines" % f)


def check_catalog(ws, catalog, warnings=None, info=None):
    from .sheets import fragment_facts, check_sheets
    root = ws.library_dir
    errors = []
    items = {}
    names = set()
    styles = {}
    for kind, filepath in STYLE_FILES.items():
        try:
            parsed = list(css.rules((root / filepath).read_text(encoding="utf-8")))
            styles[kind] = set().union(*(css.selector_classes(s) for rule in parsed for s in css.selectors(rule)))
        except (OSError, ValueError) as exc:
            errors.append("%s: %s" % (filepath, exc))
            styles[kind] = set()
    declared = {kind: set() for kind in STYLE_FILES}
    valid_items = []
    for item in catalog["items"]:
        if not isinstance(item, dict):
            errors.append("catalog items must be objects")
            continue
        kind, ident, name = (item.get(key) for key in ("kind", "id", "name"))
        if (not isinstance(kind, str) or kind not in KINDS
                or not isinstance(ident, str) or not re.fullmatch(KINDS[kind] + r"\d{2}", ident)
                or not isinstance(name, str) or not NAME.fullmatch(name) or ident in items or (kind, name) in names):
            errors.append("invalid or duplicate catalog item: %r" % ident)
            continue
        items[ident] = item
        names.add((kind, name))
        valid_items.append(item)
        if kind in styles:
            classname = item.get("class")
            if not isinstance(classname, str) or classname not in styles[kind]:
                errors.append("%s: missing CSS class %r in %s" % (ident, classname, STYLE_FILES[kind]))
            if isinstance(classname, str):
                declared[kind].add(classname)
    for kind, classes in styles.items():
        for name in sorted(classes - declared[kind]):
            if name.startswith(PREFIX_CLASSES[kind]):
                errors.append("%s: unregistered CSS class .%s" % (STYLE_FILES[kind], name))
    for item in valid_items:
        ident, kind = item["id"], item["kind"]
        example = item.get("example")
        if kind == "layout" and not example:
            continue
        try:
            path = scoped_path(root, example)
            if (not path.is_relative_to(root / "examples") or path.name != "%s-%s.html" % (ident, item["name"])
                    or not path.is_file()):
                raise DrafterError("missing or invalid example: %s" % example)
            facts = fragment_facts(path.read_text(encoding="utf-8"))
            if kind in ("element", "component", "layout") and item.get("class") not in facts.classes:
                errors.append("%s: example does not use its class" % ident)
            if kind == "component" and item["name"] not in facts.components:
                errors.append("%s: example is missing data-component=%s" % (ident, item["name"]))
            if kind == "template":
                layout = items.get(item.get("layout"), {})
                slots = item.get("slots") or []
                if (layout.get("kind") != "layout" or layout.get("class") not in facts.classes
                        or not slots or sorted(slots) != sorted(facts.slots)
                        or (layout.get("areas") and set(slots) != set(layout["areas"]))
                        or item["name"] not in facts.templates):
                    errors.append("%s: template example, layout or slots do not match the catalog" % ident)
        except (DrafterError, OSError) as exc:
            errors.append("%s: %s" % (ident, exc))
    check_theme_files(ws, catalog, errors, warnings, info)
    if catalog.get("default_theme") not in catalog["themes"]:
        errors.append("default theme is not registered")
    for rel in catalog.get("required_files", []):
        try:
            if not scoped_path(ws.root, rel).is_file():
                errors.append("missing required file: %s" % rel)
        except DrafterError as exc:
            errors.append(str(exc))
    errors.extend(check_sheets(ws, catalog))
    return errors


def library_outdated(ws, st=None, pages=None):
    """Selected pages whose recorded library_rev differs from the current library rev."""
    if not ws.library_enabled:
        return []
    from . import state as st_mod
    catalog = load_catalog(ws)
    cur = catalog["rev"]
    if st is None:
        st = st_mod.load(ws.root)
    if pages is None:
        pages = ws.page_ids()
    out = []
    for p in pages:
        aid = st_mod.selected(st, p)
        if not aid or not ws.attempt_dir(p, aid).is_dir():
            continue
        meta, err = ws.read_meta(p, aid)
        if err:
            continue
        built_rev = meta.get("library_rev")
        if built_rev != cur:
            out.append({"page": p, "attempt": aid, "library_rev": built_rev, "current_rev": cur})
    return out


def outdated_lines(items):
    return [
        "selected with an older library: %s %s (rev %s, now %s)"
        % (it["page"], it["attempt"], it.get("library_rev") or "none", it["current_rev"])
        for it in items
    ]
