.PHONY: help triage-platform test-public recompute figures

help: ## Show help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

triage-platform: ## Launch the three-state comparison platform
	uv run --extra ui --extra llm streamlit run apps/triage/app.py

test-public: ## Check the public table against the formal evaluation
	uv run --locked --extra dev python -m pytest tests/test_h3_heldout_r1_public_results.py

recompute: ## Recompute reported numbers (no model calls)
	uv run python scripts/analyze_escalation_discrimination.py
	uv run python scripts/benchmark_construction_audit.py
	uv run python scripts/analyze_router_stage_value.py
	uv run python scripts/evaluate_source_quantity_sensitivity.py
	uv run python scripts/targeted_human_review_sensitivity.py
	uv run python scripts/recompute_correction_studies.py --output-root $${OUT:?set OUT=<a new directory>}

figures: ## Redraw reference figures
	uv run python scripts/plot_escalation_discrimination.py
	uv run python scripts/plot_router_stage_value.py
	uv run python scripts/plot_jcim_correction_controls.py
	uv run python scripts/plot_jcim_v1_figures.py
