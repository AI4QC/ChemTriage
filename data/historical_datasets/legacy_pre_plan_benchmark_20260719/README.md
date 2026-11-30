# Legacy pre-plan benchmark archive (2026-07-19)

This directory preserves the non-regenerable scenario-oriented
scientific-safety benchmark and source corpus from before Plan Benchmark v1.

Archived top-level entries:

- `scientific_safety/`: old mothers, BCDE candidates, truth samples, wrappers,
  and design specs.
- `sources/`: old source pool and processed derivatives.
- `source_inventory.jsonl`: old source usability index.
- `cache/`: old JSON lookup caches retained for provenance.
- `chroma_db/`: intentionally omitted because Chroma, SQLite, and BM25 pickle
  indexes are regenerable runtime artifacts that must not be committed.
- `README.md`: former data-layout description.

Nothing in this archive is an active sample. Selected authoritative raw source
files are copied, not moved, to `data/sources/inherited_curated/` and registered
with SHA-256 hashes. Legacy mothers may be cited only as provenance seeds; they
must be remodeled into plan-centered mothers before use.

`archive_inventory.json` records the relative path, byte size, and SHA-256 for
all retained archived files, so the archive can be audited without re-entering
the active data-discovery path.
