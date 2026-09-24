# Song--Cheng coauthored-paper corpus

This directory contains the complete set of arXiv papers jointly authored by **Zhilong Song** and **Lixue Cheng** that could be identified on 24 September 2026.

## Identity and completeness checks

- Zhilong Song was matched to the HKUST postdoctoral researcher listed by the AI4PhysSci Lab, ORCID `0000-0002-4755-7776`, and the publication list at `https://www.zlsong.com/`.
- Lixue Cheng was matched to the HKUST principal investigator listed by the same lab, ORCID `0000-0002-7329-0585`, and the publication list at `https://sherrylixuecheng.github.io/publications/`.
- The arXiv API query for the exact author pair returned three records: `2507.19307`, `2606.05050`, and `2609.01209`.
- The author lists on all three arXiv records contain both people. The similarly titled large-collaboration paper `2512.15567` begins with **Zhangde Song**, so it is outside this corpus.

The PDF files came directly from arXiv and were checked with `pdfinfo`. The extracted text files are local reading copies generated with Poppler `pdftotext -layout`. No paywall was bypassed.

`manifest.tsv` records the titles, author lists, versions, source URLs, local paths, and page counts. The section-level writing analysis derived from this corpus is in `../../implementation_notes.md`.
