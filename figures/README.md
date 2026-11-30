# Figures

`manuscript/` contains the seven main and four supplementary figure PDFs used by
the current manuscript.

- `manuscript/main/figure_1.pdf` – `figure_7.pdf`: main Figures 1–7.
- `manuscript/supplementary/figure_s1.pdf` – `figure_s4.pdf`: Supporting
  Information Figures S1–S4, numbered to match the captions. In the manuscript
  source, S2–S4 use the files `figs3.pdf`, `figs4.pdf` and `figs5.pdf`; the
  former supplementary component figure was incorporated into main Figure 7.

These PDFs are the final artwork. The repository does not regenerate them end to
end. `make figures` redraws earlier reference panels for selected analyses under
`figures/jcim_v1/`; those renders are for checking the plotted values, not
replacements for the files here.

The numbers behind the figures come from the result tables under
[`../results/`](../results/README.md).
