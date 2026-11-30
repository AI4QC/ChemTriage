# Nature Portfolio figure references for ChemTriage

These papers were selected for figure design, not as templates to copy. They cover
chemistry agents, scientific workflows, benchmark construction, and error analysis.
The local PDFs were obtained from official open-access publisher or institutional
repository links on 2026-09-11.

## Papers

| Paper | DOI | Why it is useful for the figures |
|---|---|---|
| Bran et al., *Augmenting large language models with chemistry tools* | 10.1038/s42256-024-00832-8 | Figure 1 gives one visual loop a clear centre and uses the lower half for tool families. |
| Boiko et al., *Autonomous chemical research with large language models* | 10.1038/s41586-023-06792-0 | Figure 1 connects architecture, evaluated capabilities, and a physical system on one page. |
| Panapitiya et al., *AutoLabs: cognitive multi-agent systems with self-correction for autonomous chemical experimentation* | 10.1038/s41598-026-45593-z | The architecture shows main agents first and nests self-check details in one subordinate band. |
| Rothfarb et al., *Hierarchical Multi-agent Large Language Model Reasoning for Autonomous Heterogeneous Catalyst Discovery* | 10.1038/s41524-026-02139-1 | Figure 1 combines a compact workflow schematic with the two scientific spaces it acts on. |
| Mandal et al., *Evaluating large language model agents for automation of atomic force microscopy* | 10.1038/s41467-025-64105-7 | Figure 1 separates static and dynamic routes and combines architecture, hardware, and an example trace. |
| Jablonka et al., *Leveraging large language models for predictive chemistry* | 10.1038/s42256-023-00788-1 | Figure 1 establishes task scope before performance, using chemical examples instead of implementation detail. |
| Ghareeb et al., *A multi-agent system for automating scientific discovery* | 10.1038/s41586-026-10652-y | Figure 1 begins with the scientific cycle and reveals internal agents as a second layer. |
| Swanson et al., *The Virtual Lab of AI agents designs new SARS-CoV-2 nanobodies* | 10.1038/s41586-025-09442-9 | The public figures separate team organization from the concrete design pipeline; the official PDF was not openly downloadable in this session. |

## Design rules carried into ChemTriage

1. Figure 1 should explain the scientific decision and dataset before internal software details.
2. A schematic needs a dominant reading path. Equal-sized architecture boxes read like documentation.
3. Reuse the same three decision colours throughout: approve, escalate, and reject.
4. Show one concrete requirement-to-record example so that "unresolved" is visible without reading Methods.
5. Put formal outcomes next to the architecture they test. Keep configuration details and long role lists in Supporting Information.
6. Use direct labels, restrained colour, white space, and small lowercase panel letters. Avoid decorative frames and dashboard cards.
7. Every quantitative panel states its population. Pairwise estimates and system-specific terminal metrics remain visually distinct.
8. PowerPoint versions must use native text, shapes, connectors, and charts so collaborators can edit them.

## Key pages inspected

The page numbers below refer to the locally cached PDF files rather than the
journal's printed pagination. They identify the actual figure page, not the first
page whose prose mentions the figure.

| Local PDF | Figure page inspected |
|---|---:|
| `Bran_2024_NMI_ChemCrow.pdf` | 2 |
| `Boiko_2023_Nature_Coscientist.pdf` | 2 |
| `Jablonka_2024_NMI_PredictiveChemistry.pdf` | 2 |
| `2026_Nature_MultiAgentScientificDiscovery.pdf` | 2 |
| `2025_NatCommun_AFM_Agents.pdf` | 3 |
| `Panapitiya_2026_SciRep_AutoLabs.pdf` | 3 |
| `Rothfarb_2026_npjCompMat_CatalystAgents_accepted.pdf` | 7 |

## Local organization

- `pdfs/`: downloaded article PDFs.
- `rendered/`: temporary page renders used for visual study; these are working files rather than manuscript assets.
- `manifest.tsv`: source URL and download status.
