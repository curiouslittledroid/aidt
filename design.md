# AIDT design of record — moved

The design of record is now split by section under [`docs/specs/`](./docs/specs/index.md).

- **Start here:** [`docs/specs/index.md`](./docs/specs/index.md) — status, scope, the
  section-to-file map and the sibling contracts.
- **Cited by section number:** `§N` is still the stable citation form. `§8.1` lives in
  [`docs/specs/04-workflows.md`](./docs/specs/04-workflows.md); the map in `index.md` gives the
  rest.

The split is mechanical — each spec file carries one contiguous run of numbered sections, in
order, byte for byte — so a citation that named `docs/specs/04-workflows.md §8.1` now names
`docs/specs/04-workflows.md §8.1` and nothing else about it changed. The shipped contracts the
design cross-links (`chain-contract.md`, `target-repo-config.md`, `workflow-stages.md`,
`roadmap-format.md`, `merge-readiness.md`, `model-evals.md` and `aidw-config.schema.json`) moved
into `docs/specs/` with it.

This file is kept as a pointer so existing links still land somewhere useful. It carries no
design content; edit `docs/specs/` instead.
