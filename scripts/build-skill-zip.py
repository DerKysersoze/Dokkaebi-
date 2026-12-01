#!/usr/bin/env python3
"""Rebuild dokkaebi-skill.zip from the canonical sources (docs/skill/).

The zip is a BUILD ARTIFACT — never hand-edit it (docs/skill-serving-plan.md D2).
Canonical sources, in-repo:
    docs/skill/dokkaebi-skill.md   ->  zip: dokkaebi/SKILL.md
    docs/skill/gen_id.py           ->  zip: dokkaebi/gen_id.py

Usage:
    python scripts/build-skill-zip.py
"""
import os
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "docs", "skill")
OUT = os.path.join(ROOT, "dokkaebi-skill.zip")

FILES = [
    ("dokkaebi-skill.md", "dokkaebi/SKILL.md"),
    ("gen_id.py", "dokkaebi/gen_id.py"),
]


def main() -> None:
    for src, _arc in FILES:
        p = os.path.join(SRC, src)
        if not os.path.exists(p):
            raise SystemExit(f"missing canonical source: {p}")
    if os.path.exists(OUT):
        os.remove(OUT)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for src, arc in FILES:
            with open(os.path.join(SRC, src), "rb") as f:
                z.writestr(arc, f.read())
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
