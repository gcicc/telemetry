"""Write the page shell and its two data files.

``index.html`` is a shell — CSS and JavaScript inlined, no data — so it changes only when
the templates do. The data travels separately:

- ``live.json``    every run: quotes, scores, cards, sentiment, strip, diversifier lens.
- ``history.json`` only when a new daily bar completes: chart bars, overlays and levels.

Splitting them is what keeps a 15-minute refresh from committing ~1.5 MB of chart history
96 times a day. Every file is written only when its content changed, so an unchanged run
makes no commit at all.
"""

from __future__ import annotations

import json
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

TEMPLATES = Path(__file__).resolve().parent / "templates"
DOCS = Path(__file__).resolve().parent.parent / "docs"


def _write_if_changed(path: Path, text: str) -> bool:
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return True


def dump(data: dict) -> str:
    return json.dumps(data, separators=(",", ":"), allow_nan=False, sort_keys=True, default=str)


def write_all(live: dict, history: dict, docs: Path = DOCS) -> dict[str, bool]:
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(default=False))
    shell = env.get_template("index.html.j2").render(
        styles=(TEMPLATES / "styles.css").read_text(encoding="utf-8"),
        app=(TEMPLATES / "app.js").read_text(encoding="utf-8"),
    )
    return {
        "index.html": _write_if_changed(docs / "index.html", shell),
        "history.json": _write_if_changed(docs / "history.json", dump(history)),
        "live.json": _write_if_changed(docs / "live.json", dump(live)),
    }
