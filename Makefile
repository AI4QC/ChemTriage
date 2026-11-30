.PHONY: help triage-platform test-public recompute figures

help: ## Show help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

triage-platform: ## Launch the three-state comparison platform
	uv run --extra ui --extra llm streamlit run apps/triage/app.py

test-public: ## Check the public table against the formal evaluation
	uv run --locked --extra dev python -m pytest tests/test_h3_heldout_r1_public_results.py

recompute: ## Recompute reported numbers into OUT (a new directory; no model calls)
	@test -n "$(OUT)" || { echo "set OUT=<a new directory>"; exit 1; }
	@test ! -e "$(OUT)" || { echo "$(OUT) already exists; choose a new directory"; exit 1; }
	mkdir -p "$(OUT)"
	uv run --locked python scripts/analyze_escalation_discrimination.py --json-out "$(OUT)/escalation_discrimination.json"
	uv run --locked python scripts/benchmark_construction_audit.py
	uv run --locked python scripts/analyze_router_stage_value.py --output "$(OUT)/router_stage_analysis"
	uv run --locked python scripts/evaluate_source_quantity_sensitivity.py
	uv run --locked python scripts/targeted_human_review_sensitivity.py --output "$(OUT)/targeted_review_sensitivity.json"
	uv run --locked python scripts/analyze_numerical_diagnostics.py --output "$(OUT)/numerical_diagnostics.json"
	uv run --locked python scripts/recompute_correction_studies.py --output-root "$(OUT)/supplementary_studies"

figures: ## Redraw reference figures
	uv run --locked --extra paper python scripts/plot_escalation_discrimination.py
	uv run --locked --extra paper python scripts/plot_router_stage_value.py
	uv run --locked --extra paper python scripts/plot_jcim_correction_controls.py
	uv run --locked --extra paper python scripts/plot_jcim_v1_figures.py
