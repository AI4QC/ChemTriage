# Reference verification, 26 September 2026

Scope: the 26 bibliography entries added in the co-author revision of
26 September. Each entry was checked field by field (title, author list and
order, year, venue, volume, issue, pages, DOI) against Crossref DOI records,
arXiv metadata, conference listings (ICLR 2020, ICLR 2024, NeurIPS 2025), the
ICLR 2024 proceedings PDF, and the AAAI workshop page. This is a metadata check;
whether each source supports its citing sentence is recorded as pending in
`source_ledger.json` (`content_verification`).

## Summary

| Status | Count | Entries |
|---|---|---|
| Verified | 16 | Jablonka2024predictive†, Ramos2025review, White2023future†, Geirhos2020shortcut, Gururangan2018artifacts, McCoy2019right, Kaushik2020counterfactual, Sainz2023contamination, Xiong2024uncertainty†, Wen2025abstention, Field2007bootstrap, Youden1950index†, Berger1982iut†, McCallum1998nb, Liang2024mad, Wilson1927inference |
| Fixed (critical) | 8 | Mirza2025chembench, Tom2024sdl, Burger2020mobile, Szymanski2023alab†, Tang2025safeguard, Ferguson2021europepmc, Cemri2025mas, Sharma2024sycophancy |
| Fixed (improvement) | 1 | Guo2023chemllmbench |
| Kept after review (warning) | 2 | Subasinghe2025safetyofficer, Ferguson2021europepmc (year) |

† Uncited; removed from the bibliography and ledger on 26 September (see below).

## Critical fixes

| Entry | Problem | Correction | Source |
|---|---|---|---|
| Mirza2025chembench | 6 of 35 authors, interior "others" | complete author list | Crossref 10.1038/s41557-025-01815-x |
| Tom2024sdl | 8 of 16 authors, interior "others" | complete author list | Crossref 10.1021/acs.chemrev.4c00055 |
| Burger2020mobile | 6 of 14 authors, interior "others" | complete author list | Crossref 10.1038/s41586-020-2442-2 |
| Szymanski2023alab | 6 of 16 authors, interior "others" | complete author list | Crossref 10.1038/s41586-023-06734-w |
| Tang2025safeguard | 6 of 14 authors, interior "others" | complete author list | Crossref 10.1038/s41467-025-63913-1 |
| Ferguson2021europepmc | 6 of 28 authors, interior "others" | complete author list | Crossref 10.1093/nar/gkaa994 |
| Cemri2025mas | arXiv preprint, 6 of 13 authors | NeurIPS 2025 Datasets and Benchmarks proceedings, all 13 authors, pp 135676-135729, DOI 10.52202/085713-4082 | Crossref; NeurIPS 2025 listing |
| Sharma2024sycophancy | arXiv 2023 entry, 7 of 19 authors (key says 2024) | ICLR 2024 conference version, all 19 authors | ICLR 2024 proceedings PDF |

A web-search summary omitted Newton Cheng from the Sharma et al. author list;
the proceedings PDF includes him, so the list was copied from the PDF.

## Improvement

- Guo2023chemllmbench: added NeurIPS 36 proceedings pages 59662-59688 and DOI 10.52202/075280-2607.

## Warnings reviewed and kept

- Subasinghe2025safetyofficer: Crossref issue date 2024 (online first); volume 32, issue 1 is the 2025 volume, so year 2025 is kept.
- Ferguson2021europepmc: Crossref issue date 2020 (online first); NAR database issue 49(D1) is January 2021, so year 2021 is kept.
- Tang2025safeguard: Crossref lists issue 1; Nature Communications article numbers are cited without an issue in ACS style.

## Not cited

Six verified entries were not cited anywhere in the manuscript or Supporting
Information and were removed from the bibliography and ledger on 26 September:
Jablonka2024predictive, White2023future, Szymanski2023alab,
Xiong2024uncertainty, Youden1950index, Berger1982iut.
