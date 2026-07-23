# Legacy pre-plan benchmark archive (2026-07-19)

This directory is a lossless, recoverable archive of the scenario-oriented
scientific-safety benchmark and its source/retrieval state before Plan
Benchmark v1.

Archived top-level entries:

- `scientific_safety/`: old mothers, BCDE candidates, truth samples, wrappers,
  and design specs.
- `sources/`: old source pool and processed derivatives.
- `source_inventory.jsonl`: old source usability index.
- `cache/` and `chroma_db/`: old retrieval state.
- `README.md`: former data-layout description.

Nothing in this archive is an active sample. Selected authoritative raw source
files are copied, not moved, to `data/sources/inherited_curated/` and registered
with SHA-256 hashes. Legacy mothers may be cited only as provenance seeds; they
must be remodeled into plan-centered mothers before use.

`archive_inventory.json` records the relative path, byte size, and SHA-256 for
all 387 archived files (144,838,721 bytes), so the archive can be audited or
restored without re-entering the active data-discovery path.
