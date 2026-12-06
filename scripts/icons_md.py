#!/usr/bin/env python3
"""Write ICONS.md: the source and licence of every connectors/<id>/icon.svg.

Reads scripts/data/icons-generated.json (written by gen_connectors.py). An icon.svg with no
entry there must be listed in scripts/data/icons-vendor.json (vendor press-kit icons, placed by
hand: {"id": ..., "source": url, "licence": text}); the script fails otherwise.

    python3 scripts/icons_md.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "scripts" / "data"


def main() -> int:
    gen = json.loads((DATA / "icons-generated.json").read_text(encoding="utf-8"))
    version = gen["simple_icons_version"]
    simple = {i["id"]: i for i in gen["icons"]}
    vendor_file = DATA / "icons-vendor.json"
    vendor = {i["id"]: i for i in json.loads(vendor_file.read_text())} if vendor_file.exists() else {}
    rows, missing = [], []
    for icon in sorted(
        [*(ROOT / "connectors").glob("*/icon.svg"), *(ROOT / "connectors").glob("*/icon.png")]
    ):
        cid = icon.parent.name
        if cid in vendor:
            v = vendor[cid]
            rows.append((cid, v.get("kind", "vendor press kit"), v["source"], v["licence"]))
        elif cid in simple:
            s = simple[cid]
            rows.append((cid, f"Simple Icons {version} (`{s['slug']}`, #{s['hex']})",
                         f"https://github.com/simple-icons/simple-icons/blob/{version}/icons/{s['slug']}.svg",
                         "CC0-1.0 (the artwork); the mark belongs to its owner"))
        else:
            missing.append(cid)
    if missing:
        print("icon file without a recorded source: " + ", ".join(missing), file=sys.stderr)
        return 1
    out = [
        "# Connector icons",
        "",
        "Every `connectors/<id>/icon.svg` or `icon.png` is the vendor's own mark, shown only to identify the",
        "vendor's integration (nominative use). It is never recoloured beyond what is stated here;",
        "a connector without an icon file is drawn as a monogram tile. Source order: the vendor's",
        "press-kit SVG, then the vendor's own site icon (SVG favicon, only when it passes the icon sanitiser), then [Simple Icons](https://simpleicons.org) (CC0 artwork, pinned npm",
        f"release `simple-icons@{version}`; the fill is the brand colour from its metadata, the paths",
        "are untouched), then, where the vendor publishes only raster icons, the vendor's own site icon as a PNG (apple-touch-icon or the largest icon the page declares, at least 96 px;",
        "normalised to a square, at most 512 px and 64 KiB, metadata dropped, pixels otherwise untouched; placed by hand and listed in `scripts/data/icons-vendor.json`), then no icon. Trademarks and logos are the property of their owners; their",
        "inclusion implies no endorsement. Regenerate with `scripts/gen_connectors.py` and",
        "`scripts/icons_md.py`.",
        "",
        "| Connector | Source | Original | Licence |",
        "|---|---|---|---|",
    ]
    out += [f"| {c} | {s} | {u} | {lic} |" for c, s, u, lic in rows]
    (ROOT / "ICONS.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"ICONS.md: {len(rows)} icons")
    return 0


if __name__ == "__main__":
    sys.exit(main())
