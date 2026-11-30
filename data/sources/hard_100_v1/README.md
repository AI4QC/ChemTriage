# hard_100_v1 source policy

This directory is the canonical source index for the 100-record hard benchmark.
It intentionally does not duplicate raw PDFs, HTML files, or extracted text.

`source_catalog.json` resolves every `source_id` to its verified canonical file,
processed text, URL, parent batch, and SHA-256 hashes. The catalog is rebuilt by:

```powershell
python scripts\organize_plan_benchmark_hard_100_v1.py
```

Keeping one canonical copy prevents duplicate material, stale copies, broken
locators, and disagreement between old experiment batches and the unified view.

