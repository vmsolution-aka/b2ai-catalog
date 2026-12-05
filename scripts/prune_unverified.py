#!/usr/bin/env python3
"""Remove every connector whose probe did not confirm it (spec.verified.result != ok).

Used once, after `scripts/gen_connectors.py` and `b2ai-catalog probe . --write`: a URL nobody
could confirm is never shipped. The weekly workflow does NOT prune; it records `failing`.

    python3 scripts/prune_unverified.py [connectors-dir]
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import yaml


def main() -> int:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "connectors")
    dropped = 0
    for manifest in sorted(root.glob("*/connector.yaml")):
        spec = (yaml.safe_load(manifest.read_text(encoding="utf-8")) or {}).get("spec", {})
        if (spec.get("verified") or {}).get("result") != "ok":
            print(f"dropped {manifest.parent.name}")
            shutil.rmtree(manifest.parent)
            dropped += 1
    print(f"dropped {dropped}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
