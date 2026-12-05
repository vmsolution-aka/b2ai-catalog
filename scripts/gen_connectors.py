#!/usr/bin/env python3
"""Generate kind: McpConnector manifests (ADR-182) from the candidate list.

    python3 scripts/gen_connectors.py [--out connectors] [--simple-icons DIR]

Input is ``scripts/data/grok-candidates.tsv`` (the rows of the vendor-server survey with
``status=remote_ok`` and ``auth`` in ``oauth_dcr`` / ``oauth_cimd``). Every row becomes
``connectors/<id>/connector.yaml`` (plus ``icon.svg`` when an icon exists) unless it is skipped
for a stated reason (the generator prints each one). It never writes ``spec.verified``: run
``b2ai-catalog probe . --write`` afterwards and keep only what the probe confirms
(``scripts/prune_unverified.py``). Nothing here calls a vendor.

Icons (ADR-182, owner request): a vendor press-kit SVG first (placed by hand, listed in
ICONS.md), then Simple Icons (CC0, a pinned npm release; the brand colour from its metadata is
set as the fill and nothing else is changed), else no icon (the UI draws a monogram tile).
``scripts/data/icons-generated.json`` lists the Simple Icons used; ICONS.md carries the licence.

GitHub and Atlassian are hand-written (connectors/github-mcp, connectors/atlassian), not generated.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
TSV = HERE / "data" / "grok-candidates.tsv"
SIMPLE_ICONS_VERSION = "16.39.0"
SIMPLE_ICONS_TARBALL = (
    f"https://registry.npmjs.org/simple-icons/-/simple-icons-{SIMPLE_ICONS_VERSION}.tgz"
)

CATEGORY = {
    "Business Operations": "business-operations",
    "Data Analytics": "data-analytics",
    "Design": "design",
    "Developer Tools": "developer-tools",
    "Finance And Legal": "finance-legal",
    "Inbox And Collaboration": "inbox-collaboration",
    "Marketing": "marketing",
    "Productivity": "productivity",
    "Research": "research",
    "Sales": "sales",
    "Travel And Lifestyle": "travel-lifestyle",
}
# The survey's own buckets "Featured" and "MCP" are not categories: decided by name.
CATEGORY_BY_NAME = {
    "Granola": "productivity",
    "Notion": "productivity",
    "Artlist": "design",
    "Easyship": "business-operations",
    "Graphify": "data-analytics",
    "lemlist": "sales",
    "Moomoo": "finance-legal",
    "Scalable Capital": "finance-legal",
}

HANDWRITTEN = {"Atlassian", "Atlassian [connected]"}
HANDWRITTEN_ICONS = {"github-mcp": "GitHub", "atlassian": "Atlassian"}
SKIP_NAME = {
    "Kapa": "the URL is per customer (<project>.mcp.kapa.ai), not one public server",
    "Gusto": "the path is a client-specific route (/anthropic)",
    "OnePay": "the path is a client-specific route (/anthropic)",
    "Windmill HR": "the survey only assumes which product this server belongs to",
    "Salesforce (Custom)": "the endpoint belongs to an org-specific Salesforce setup",
    "Salesforce (Headless 360)": "the endpoint belongs to an org-specific Salesforce setup",
}
# One server URL, several survey rows: these rows are the ones kept (and named).
DUPLICATE_KEEP = {
    "Customer.io (2 entries)": "Customer.io",
    "PostHog": "PostHog",
    "ClickHouse": "ClickHouse",
    "Adspirer": "Adspirer",
}
NAME_OVERRIDE = {
    "Finance (Plaid)": "Plaid",
    "Algolia Productivity": "Algolia",
    "WordPress (WordPress.com)": "WordPress.com",
    "Browserstack": "BrowserStack",
    "Meta Ad Library by Ryze AI": "Meta Ad Library (Ryze AI)",
}
PUBLISHER_OVERRIDE = {
    "Meta Ad Library (Ryze AI)": "Ryze AI",
    "RingCentral Chat": "RingCentral",
    "RingCentral Phone": "RingCentral",
    "Superhuman Mail": "Superhuman",
}
# registrable domain (or host) of the server -> the vendor's site, where the guess is wrong
HOMEPAGE_OVERRIDE = {
    "netlify.app": "https://www.netlify.com",
    "pscale.dev": "https://planetscale.com",
    "orth.sh": "https://www.orthogonal.com",
    "kensho.com": "https://www.spglobal.com",
    "leadconnectorhq.com": "https://www.gohighlevel.com",
    "integrator.io": "https://www.celigo.com",
    "sonos.com": "https://www.sonos.com",
    "get-ryze.ai": "https://www.get-ryze.ai",
    "tryprofound.com": "https://www.tryprofound.com",
    "revenuecat.ai": "https://www.revenuecat.com",
    "semgrep.ai": "https://semgrep.dev",
    "todoist.net": "https://todoist.com",
}
# Notes worth showing on the tile, translated by hand (en, pl). Everything else gets none.
REQUIREMENTS = {
    "Ashby": (
        "An Ashby Org Admin must enable MCP under Opt-In Features.",
        "Administrator organizacji Ashby musi włączyć MCP w Opt-In Features.",
    ),
    "Flexport": (
        "An account admin must enable MCP in Business Profile > Integrations > MCP Connection.",
        "Administrator konta musi włączyć MCP w Business Profile > Integrations > MCP Connection.",
    ),
    "Hospitable": (
        "Only the account owner or full-admin users can connect; not every plan is eligible.",
        "Połączyć może tylko właściciel konta lub pełny administrator; nie każdy plan to obejmuje.",
    ),
    "Juicebox": ("Paid plans only.", "Tylko plany płatne."),
    "Intercom": (
        "US workspaces; EU workspaces use mcp.eu.intercom.com; Australian workspaces are not supported.",
        "Przestrzenie w USA; przestrzenie w UE używają mcp.eu.intercom.com; Australia nie jest obsługiwana.",
    ),
}
# Simple Icons slugs for names whose title differs from ours. Titles that only share a word
# with the vendor are never matched (exact normalised title match otherwise).
ICON_ALIAS = {"Monday.com": "mondaydotcom", "Cal.com": "caldotcom", "Customer.io": "customerio"}

# Simple Icons has an icon of that name, but for another company (kit.co is not Kit.com).
ICON_BLOCK = {"Kit"}

MULTI_TLD = {"co.uk", "com.au", "co.jp"}


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def registrable(host: str) -> str:
    labels = host.split(".")
    if ".".join(labels[-2:]) in MULTI_TLD:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def y(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)  # a JSON string is a valid YAML scalar


def clean_name(raw: str) -> str:
    if raw in NAME_OVERRIDE:
        return NAME_OVERRIDE[raw]
    return re.sub(r"\s*\([^)]*\)\s*$", "", raw).strip()


def homepage_and_docs(url: str, source: str) -> tuple[str, str]:
    host = urlsplit(url).hostname or ""
    domain = registrable(host)
    home = HOMEPAGE_OVERRIDE.get(domain) or HOMEPAGE_OVERRIDE.get(host) or f"https://{domain}"
    docs = home
    source = re.sub(r"\s*\(.*$", "", source.strip())
    src = urlsplit(source)
    if src.scheme == "https" and src.hostname and src.path not in ("", "/"):
        # only the vendor's own pages count as documentation; directories and blogs do not
        if registrable(src.hostname) in {domain, registrable(urlsplit(home).hostname or "")}:
            docs = source
    return home, docs


def description(name: str) -> tuple[str, str]:
    return (
        f"Official {name} MCP server: agents use your {name} account with your own permissions.",
        f"Oficjalny serwer MCP {name}: agenci korzystają z Twojego konta {name} "
        "z Twoimi uprawnieniami.",
    )


def manifest(row: dict[str, str], name: str, cid: str, category: str, icon: bool) -> str:
    url = row["server_url"].strip()
    home, docs = homepage_and_docs(url, row["source"])
    en, pl = description(name)
    client = "cimd" if row["auth"] == "oauth_cimd" else "dynamic"
    lines = [
        "apiVersion: b2ai.dev/v1",
        "kind: McpConnector",
        "metadata:",
        f"  id: {cid}",
        f"  name: {y(name)}",
        "  version: 1.0.0",
        "  description:",
        f"    en: {y(en)}",
        f"    pl: {y(pl)}",
        f"  publisher: {y(PUBLISHER_OVERRIDE.get(name, name))}",
        f"  docs_url: {y(docs)}",
        f"  homepage: {y(home)}",
        f"  category: {category}",
    ]
    if icon:
        lines.append("  icon: icon.svg")
    lines += [
        "spec:",
        "  server:",
        f"    url: {y(url)}",
        "  auth:",
        "    modes: [oauth]",
        "    oauth:",
        f"      client: {client}",
    ]
    if name in REQUIREMENTS:
        r_en, r_pl = REQUIREMENTS[name]
        lines += ["  requirements:", f"    en: {y(r_en)}", f"    pl: {y(r_pl)}"]
    return "\n".join(lines) + "\n"


# --- icons ------------------------------------------------------------------------------


def load_simple_icons(directory: Path | None) -> tuple[Path, dict[str, dict[str, str]]]:
    if directory is None:
        tmp = Path(tempfile.mkdtemp(prefix="simple-icons-"))
        with urllib.request.urlopen(SIMPLE_ICONS_TARBALL, timeout=60) as resp:  # noqa: S310
            data = resp.read()
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            tar.extractall(tmp, filter="data")
        directory = tmp / "package"
    meta_path = directory / "data" / "simple-icons.json"
    if not meta_path.exists():
        meta_path = directory / "simple-icons.json"
    by_title: dict[str, dict[str, str]] = {}
    for item in json.loads(meta_path.read_text(encoding="utf-8")):
        by_title.setdefault(re.sub(r"[^a-z0-9]", "", item["title"].lower()), item)
    return directory, by_title


def simple_icon(
    name: str, directory: Path, by_title: dict[str, dict[str, str]]
) -> tuple[str, dict[str, str]] | None:
    if name in ICON_BLOCK:
        return None
    if name in ICON_ALIAS:
        item = next((i for i in by_title.values() if i.get("slug") == ICON_ALIAS[name]), None)
    else:
        item = by_title.get(re.sub(r"[^a-z0-9]", "", name.lower()))
    if not item:
        return None
    icon_slug = item.get("slug") or re.sub(r"[^a-z0-9]", "", item["title"].lower())
    path = directory / "icons" / f"{icon_slug}.svg"
    if not path.exists():
        return None
    svg = path.read_text(encoding="utf-8").strip().replace("<svg ", f'<svg fill="#{item["hex"]}" ', 1)
    return svg + "\n", {"slug": icon_slug, "hex": item["hex"], "title": item["title"]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="connectors")
    ap.add_argument("--simple-icons", type=Path, default=None, help="extracted simple-icons package")
    args = ap.parse_args()
    out = Path(args.out)
    directory, by_title = load_simple_icons(args.simple_icons)

    with TSV.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh, delimiter="\t"))

    skipped: list[tuple[str, str]] = []
    seen_urls: dict[str, str] = {}
    ids: set[str] = set()
    icons: list[dict[str, str]] = []
    made = 0
    for row in sorted(rows, key=lambda r: 0 if r["name"] in DUPLICATE_KEEP else 1):
        raw = row["name"]
        url = row["server_url"].strip()
        if raw in HANDWRITTEN:
            skipped.append((raw, "hand-written manifest"))
            continue
        if raw in SKIP_NAME:
            skipped.append((raw, SKIP_NAME[raw]))
            continue
        if "<" in url or ">" in url:
            skipped.append((raw, "the URL has a placeholder (per region or tenant)"))
            continue
        if url in seen_urls:
            skipped.append((raw, f"duplicate of {seen_urls[url]} (same server URL)"))
            continue
        name = DUPLICATE_KEEP.get(raw) or clean_name(raw)
        category = CATEGORY.get(row["category"]) or CATEGORY_BY_NAME[name]
        cid = slug(name)[:40]
        if cid in ids:
            skipped.append((raw, f"id {cid} already taken"))
            continue
        ids.add(cid)
        seen_urls[url] = name
        found = simple_icon(name, directory, by_title)
        d = out / cid
        d.mkdir(parents=True, exist_ok=True)
        (d / "connector.yaml").write_text(
            manifest(row, name, cid, category, bool(found)), encoding="utf-8"
        )
        if found:
            (d / "icon.svg").write_text(found[0], encoding="utf-8")
            icons.append({"id": cid, "name": name, **found[1]})
        made += 1

    # the hand-written manifests get their icon the same way
    for cid, title in HANDWRITTEN_ICONS.items():
        found = simple_icon(title, directory, by_title)
        if found and (out / cid).is_dir():
            (out / cid / "icon.svg").write_text(found[0], encoding="utf-8")
            icons.append({"id": cid, "name": title, **found[1]})

    (HERE / "data" / "icons-generated.json").write_text(
        json.dumps({"simple_icons_version": SIMPLE_ICONS_VERSION, "icons": icons}, indent=1) + "\n",
        encoding="utf-8",
    )
    print(f"generated {made}, icons from Simple Icons {len(icons)}, skipped {len(skipped)}")
    for name, why in skipped:
        print(f"  skipped {name}: {why}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
