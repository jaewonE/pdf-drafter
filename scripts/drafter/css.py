"""Small CSS reader for selector-based patches and declaration checks."""
from __future__ import annotations

import re
from typing import NamedTuple

# Strings, escapes and comments are indivisible. In particular, braces in
# data URLs or generated content do not start or end rules.
LEX = re.compile(r'''/\*[\s\S]*?\*/|"(?:\\[\s\S]|[^"\\])*"|'(?:\\[\s\S]|[^'\\])*'|\\[\s\S]|[{}();,\[\]]''')
CLASS = re.compile(r"\.(-?[_a-zA-Z][-\w]*)")


class Rule(NamedTuple):
    selector: str
    body: str
    start: int
    end: int


def rules(source):
    cursor = start = depth = parens = 0
    for token in LEX.finditer(source):
        char = token.group()
        if char.startswith("/*") and not source[cursor:token.start()].strip():
            if depth == 0:
                cursor = token.end()
        elif char in ("(", "["):
            parens += 1
        elif char in (")", "]"):
            parens -= 1
        elif not parens:
            if char == "{":
                if depth == 0:
                    start = token.start()
                depth += 1
            elif char == "}":
                depth -= 1
                if depth < 0:
                    raise ValueError("unexpected }")
                if depth == 0:
                    selector = source[cursor:start].strip()
                    if not selector:
                        raise ValueError("CSS rule has no selector")
                    yield Rule(selector, source[start + 1:token.start()], cursor, token.end())
                    cursor = token.end()
            elif char == ";" and depth == 0:
                cursor = token.end()
    if depth or parens or source[cursor:].strip():
        raise ValueError("incomplete CSS rule")


def split_top(source, separator):
    level = start = 0
    for token in LEX.finditer(source):
        char = token.group()
        if char in ("(", "[", "{"):
            level += 1
        elif char in (")", "]", "}"):
            level -= 1
        elif char == separator and not level:
            yield source[start:token.start()]
            start = token.end()
    yield source[start:]


def uncomment(source):
    return LEX.sub(lambda m: " " if m.group().startswith("/*") else m.group(), source)


def declarations(source):
    for part in split_top(uncomment(source), ";"):
        name, mark, value = part.partition(":")
        if mark:
            yield name.strip().lower(), value.strip()


def selectors(rule):
    if rule.selector.startswith(("@media", "@supports", "@container", "@layer")):
        for child in rules(rule.body):
            yield from selectors(child)
    elif not rule.selector.startswith("@"):
        yield from (part.strip() for part in split_top(rule.selector, ","))


def selector_classes(selector):
    # Don't mistake dots inside attribute values for classes.
    return set(CLASS.findall(LEX.sub(lambda m: " " if m.group()[0] in ('"', "'") else m.group(), selector)))


def selector_key(selector):
    return tuple(re.sub(r"\s+", " ", part.strip())
                 for part in split_top(uncomment(selector), ","))
