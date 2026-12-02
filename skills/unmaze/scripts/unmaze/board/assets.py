"""Read the board template and its bundled styles and scripts."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from string import Template


ASSET_DIR = Path(__file__).resolve().parent


@lru_cache(maxsize=None)
def read_asset(name: str) -> str:
    return (ASSET_DIR / name).read_text(encoding="utf-8")


def asset_bundle(*names: str) -> str:
    return "".join(read_asset(name) for name in names)


@lru_cache(maxsize=None)
def _template(name: str) -> Template:
    return Template(read_asset(name))


def render_template(name: str, **fields: object) -> str:
    """Substitute escaped values and trusted HTML fragments into a board template."""
    return _template(name).substitute(fields)
