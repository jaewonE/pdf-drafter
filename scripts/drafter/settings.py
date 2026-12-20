"""Settings shared by the CLI and gallery API."""
from __future__ import annotations

import json

from .util import DrafterError, write_json_atomic
from .workspace import validate_round_defaults

CHOICES = {
    "gallery_mode": ("live", "file"),
    "visual_review": ("user", "agent"),
    "checks.library": ("warn", "off"),
    "lang": ("en", "ko"),
}
KEYS = (*CHOICES, "checks.type3_fonts", "ui_agent", "ui_visual_review", "round_defaults", "library.default_theme",
        "library.record_usage")


def _validate_key(key):
    if key not in KEYS:
        raise DrafterError("unknown setting %r; choose from %s" % (key, ", ".join(KEYS)))


def cli_value(key, raw):
    _validate_key(key)
    if key == "checks.type3_fonts":
        if raw == "true":
            return True
        if raw == "false":
            return False
        if raw == "allow-outlines":
            return "allow-outlines"
        raise DrafterError('checks.type3_fonts must be true, false or "allow-outlines"')
    if key == "library.record_usage":
        if raw not in ("true", "false"):
            raise DrafterError("library.record_usage must be true or false")
        return raw == "true"
    if key in ("ui_visual_review", "round_defaults"):
        try:
            return json.loads(raw)
        except ValueError:
            raise DrafterError("%s requires a JSON value" % key)
    return raw


def get_settings(ws, catalog=None):
    from .library import effective_default_theme, load_catalog
    if catalog is None:
        catalog = load_catalog(ws) if ws.library_enabled else {}
    return {
        "gallery_mode": ws.gallery_mode,
        "visual_review": ws.visual_review,
        "checks.library": ws.checks.get("library", "warn"),
        "checks.type3_fonts": ws.checks.get("type3_fonts", True),
        "lang": ws.lang,
        "ui_agent": ws.config.get("ui_agent", ""),
        "ui_visual_review": ws.config.get("ui_visual_review", False),
        "round_defaults": ws.round_defaults,
        "library.default_theme": effective_default_theme(ws, catalog) if catalog else None,
        "library.record_usage": ws.record_usage,
    }


def get_setting(ws, key):
    _validate_key(key)
    return get_settings(ws)[key]


def set_settings(ws, changes):
    from .library import load_catalog
    # All values are validated before either on-disk document is changed.
    with ws.edit_config():
        updated_catalog = None
        for key, value in changes.items():
            _validate_key(key)
            if key in CHOICES and value not in CHOICES[key]:
                raise DrafterError("%s must be one of: %s" % (key, ", ".join(CHOICES[key])))
            if key == "round_defaults":
                if not isinstance(value, dict) or set(value) - {"slots", "producers"}:
                    raise DrafterError("round_defaults must be an object with optional slots and producers")
                if any(value[k] is None for k in value):
                    raise DrafterError("round_defaults fields cannot be null")
                validate_round_defaults(value)
            if key == "checks.type3_fonts":
                if type(value) is not bool and value != "allow-outlines":
                    raise DrafterError('checks.type3_fonts must be true, false or "allow-outlines"')
            if key == "ui_visual_review" and type(value) is not bool:
                raise DrafterError("ui_visual_review must be true or false")
            if key == "ui_agent" and not isinstance(value, str):
                raise DrafterError("ui_agent must be a string")
            if key == "library.default_theme":
                catalog = load_catalog(ws)
                if not isinstance(value, str) or value not in catalog["themes"]:
                    raise DrafterError("unknown theme %r; choose from %s" % (value, ", ".join(catalog["themes"])))
                if ws.is_pinned:  # the copy is read-only: the project keeps its own choice
                    ws.config.setdefault("library", {})["default_theme"] = value
                else:
                    catalog["default_theme"] = value
                    updated_catalog = catalog
            elif key == "library.record_usage":
                if type(value) is not bool:
                    raise DrafterError("library.record_usage must be true or false")
                ws.config.setdefault("library", {})["record_usage"] = value
            elif key == "checks.library":
                ws.config.setdefault("checks", {})["library"] = value
            elif key == "checks.type3_fonts":
                ws.config.setdefault("checks", {})["type3_fonts"] = value
            else:
                ws.config[key] = value
        if updated_catalog is not None:
            write_json_atomic(ws.library_dir / "library.json", updated_catalog)
    return get_settings(ws)
