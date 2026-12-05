# b2ai catalog

The public catalog of agents for the [b2ai](https://github.com/vmsolution-aka) platform
(ADR-154). Each agent is a reviewed manifest plus its instructions; bundles group agents
into teams with reporting lines.

```
agents/<id>/agent.yaml    kind: Agent — tools, extensions, capabilities (with risk), model
agents/<id>/prompt.md     the agent's instructions
extensions/<id>/extension.yaml  kind: AgentPlugin — an external API + settings + MCP tools (ADR-165)
connectors/<id>/connector.yaml  kind: McpConnector — one vendor's official remote MCP server: URL, auth, how to name an account (ADR-182); optional icon.svg (sources and licences in ICONS.md)
bundles/<id>/bundle.yaml  kind: Bundle — agents pinned to exact versions + relations
tags.yaml                 tag vocabulary (a tag outside it is flagged for review)
```

## How a change gets in

1. **Pull request.** Every change, from anyone, is a PR against `main`.
2. **Verifier (required check).** CI runs the platform's own validator — the
   `b2ai-catalog-verifier` image built from the platform, pinned by digest — on the PR:
   schema, tools only from the platform's tools catalog, an extension's MCP server and tools only from
   the platform's own (the image carries the platform's lists, so CI passes none), required extensions exist,
   bundle references resolve without cycles, a version bump for every changed agent or
   bundle, no binaries, no credentials, prompt present and within the size cap, tag
   format and count (a new tag is a warning for the reviewer).
3. **Owner review (required).** CODEOWNERS: nothing merges without the owner's approval.
4. **Release.** Installations read **releases**, never `main`. A `vX.Y.Z` tag publishes
   `catalog.json` (every agent and bundle with its version and content hash) on the
   GitHub release. A merge reaches nobody until a release is cut, and an installed agent
   is a pinned snapshot.

## Official and Community

Both are reviewed. **Official** = written by the catalog owner's team; **Community** =
submitted by anyone else. Each installation decides the badge from its own configuration
(this catalog as a trusted source **and** the owner's team as an author), never from the
manifest alone, so a fork that names the owner's team stays Community.

## Connectors

`connectors/` is generated and checked by tooling: `scripts/gen_connectors.py` writes manifests from
`scripts/data/grok-candidates.tsv`, `b2ai-catalog probe . --write` records `spec.verified` (only
unauthenticated requests to the vendor's own server), and `scripts/prune_unverified.py` drops what
the probe did not confirm. The weekly `connector-probe` workflow repeats the probe and opens a pull
request with the new `verified` fields. A connector's icon is the vendor's own mark, recorded in
[ICONS.md](ICONS.md).

## Contributing

Build the agent in b2ai and export it (agent → **Catalog** tab → **Download**), or write
it by hand; check it locally with `scripts/verify.sh` (the same verifier image CI runs);
open a pull request. What gets refused, how review works and how versions are bumped:
[CONTRIBUTING.md](CONTRIBUTING.md).

## License

[Apache-2.0](LICENSE).
