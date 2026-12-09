"""Warning-only CSS checks for content drafts that use the design library."""
from __future__ import annotations

from html.parser import HTMLParser
import re

from . import css

# Ignore token references and URLs before looking for literal values.
FUNCTION = re.compile(r"\b(?:var|calc|url)\(", re.I)
COLOR = re.compile(r"(?<![\w-])#[0-9a-f]{3,8}\b|\b(?:rgba?|hsla?|hwb|lab|lch|oklab|oklch|color)\(", re.I)
WORD = re.compile(r"(?<![\w-])[-_a-zA-Z][-\w]*")
FONT_SIZE = re.compile(r"(?:\d*\.?\d+(?:%|[a-z]{2,})|\b(?:xx?-small|small|medium|large|xx?-large|smaller|larger|xxx-large)\b)", re.I)
GLOBAL = {"inherit", "initial", "revert", "revert-layer", "unset"}
# Bare color names are checked by the browser with CSS.supports(). These property
# families can take color keywords without referring to a named asset or font.
COLOR_PROPERTIES = re.compile(r"^(?:--|color$|background|border|outline|fill$|stroke$|stop-color$|flood-color$"
                              r"|lighting-color$|text-(?:shadow|decoration|emphasis)|box-shadow|caret-color$"
                              r"|column-rule|accent-color$|scrollbar-color$|filter$|-webkit-text-(?:stroke|fill))")


def _without_tokens(value):
    result = []
    pos = 0
    while True:
        hit = FUNCTION.search(value, pos)
        if not hit:
            result.append(value[pos:])
            return "".join(result)
        result.append(value[pos:hit.start()])
        depth = 1
        end = hit.end()
        for token in css.LEX.finditer(value, end):
            if token.group() == "(":
                depth += 1
            elif token.group() == ")":
                depth -= 1
            if depth == 0:
                end = token.end()
                break
        if depth:
            result.append(value[hit.start():])
            return "".join(result)
        inner = value[hit.start():end]
        if hit.group().lower() == "calc(" and not re.search(r"\bvar\(", inner, re.I):
            result.append(inner)
        else:
            result.append(" ")
        pos = end


class _Styles(HTMLParser):
    def __init__(self):
        super().__init__()
        self.blocks = []
        self.inline = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "style":
            self.current = []
        if a.get("style"):
            selector = tag
            if a.get("id"):
                selector += "#" + a["id"]
            if a.get("class"):
                selector += "." + ".".join(a["class"].split())
            self.inline.append((selector, a["style"]))

    def handle_data(self, data):
        if self.current is not None:
            self.current.append(data)

    def handle_endtag(self, tag):
        if tag == "style" and self.current is not None:
            self.blocks.append("".join(self.current))
            self.current = None


def _declaration_groups(source):
    for rule in css.rules(source):
        if rule.selector.startswith(("@media", "@supports", "@layer", "@container", "@keyframes")):
            yield from _declaration_groups(rule.body)
        else:
            yield rule.selector, rule.body


def css_candidates(adir, layout_vars):
    parsed = _Styles()
    parsed.feed((adir / "index.html").read_text(encoding="utf-8"))
    parsed.close()
    obvious, names = [], []
    blocks = list(parsed.blocks)
    if (adir / "page.css").is_file():
        blocks.append((adir / "page.css").read_text(encoding="utf-8"))

    def inspect(selector, body, inline=False):
        for name, value in css.declarations(body):
            detail = "%s: %s" % (name, value)
            plain = re.sub(r"\s*!important\s*$", "", _without_tokens(value), flags=re.I).strip()
            kind = None
            if inline and name not in layout_vars:
                obvious.append({"kind": "inline-style", "selector": selector, "detail": detail})
            if not plain or plain.lower() in GLOBAL:
                continue
            if name == "font-family":
                kind = "literal-font"
            elif name == "font" or name.startswith("--font-"):
                if name.startswith("--font-") or re.search(r"[^\W\d_]", plain) or FONT_SIZE.search(plain):
                    kind = "literal-font"
            elif name == "font-size" or name.startswith("--size-"):
                if FONT_SIZE.search(plain) or plain == "0":
                    kind = "literal-font-size"
            if kind:
                obvious.append({"kind": kind, "selector": selector, "detail": detail})
            if COLOR_PROPERTIES.match(name):
                if COLOR.search(plain):
                    obvious.append({"kind": "literal-color", "selector": selector, "detail": detail})
                else:
                    words = sorted({word.lower() for word in WORD.findall(plain)} - GLOBAL - {"currentcolor"})
                    if words:
                        names.append({"kind": "literal-color", "selector": selector, "detail": detail, "words": words})

    for selector, body in parsed.inline:
        inspect(selector, body, inline=True)
    for block in blocks:
        for match in re.finditer(r"@import\s+([^;]+)", css.uncomment(block), re.I):
            obvious.append({"kind": "stylesheet", "detail": "unapproved CSS import: " + match[1].strip()})
        try:
            for selector, body in _declaration_groups(block):
                inspect(selector, body)
        except ValueError:
            obvious.append({"kind": "invalid-css", "detail": "could not read CSS rule"})
    return obvious, names


def library_result(items, exceptions):
    accepted = []
    warnings = []
    for item in items:
        matches = any(e.get("check") == "library"
                      and all(not e.get(k) or e[k] == item.get(k) for k in ("kind", "selector", "detail"))
                      for e in exceptions)
        (accepted if matches else warnings).append(item)
    return {"status": "warn" if warnings else "info" if accepted else "pass",
            "items": warnings[:50], "info": accepted[:50]}
