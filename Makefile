.PHONY: paper paper-jcim-v1 check-refs check-numbers help setup pull-models start stop logs test clean triage-platform supplier-health supplier-name-hints supplier-tool-example supplier-refresh-stale supplier-refresh-dry-run

# ─── ChemTriage 高校实验室部署 Makefile ─────────────────────

# The project venv, so `make paper` does not depend on which python is
# first on PATH.
PY ?= .venv/bin/python

help: ## 显示帮助信息
	@echo ""
	@echo "  ChemTriage 实验室部署命令"
	@echo "  =========================="
	@echo ""
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}'
	@echo ""

# ─── 初始化 ──────────────────────────────────────────────────

setup: ## 首次部署: 构建镜像 + 拉取模型
	cd deployment && docker compose build
	cd deployment && docker compose up -d ollama
	@echo "⏳ 等待 Ollama 启动..."
	@sleep 5
	$(MAKE) pull-models
	@echo "✅ 部署准备完成。运行 'make start' 启动系统。"

pull-models: ## 拉取 Ollama 离线模型 (Qwen2.5)
	@echo "📦 拉取 Qwen2.5:14b (规划/仲裁)..."
	docker exec chemtriage-ollama ollama pull qwen2.5:14b
	@echo "📦 拉取 Qwen2.5:7b (评审)..."
	docker exec chemtriage-ollama ollama pull qwen2.5:7b
	@echo "✅ 模型拉取完成"

# ─── 运行 ──────────────────────────────────────────────────

start: ## 启动完整系统 (Ollama + ChemTriage)
	cd deployment && docker compose up -d
	@echo "✅ 系统已启动"
	@echo "   📊 Dashboard: http://localhost:8501"
	@echo "   🤖 Ollama:    http://localhost:11434"

stop: ## 停止所有服务
	cd deployment && docker compose down
	@echo "✅ 已停止"

restart: ## 重启所有服务
	$(MAKE) stop
	$(MAKE) start

triage-platform: ## 启动三态单模型/委员会/H3 对比平台
	uv run --extra ui --extra llm streamlit run apps/triage/app.py

# ─── 运维 ──────────────────────────────────────────────────

logs: ## 查看实时日志
	cd deployment && docker compose logs -f --tail=100

logs-app: ## 仅查看应用日志
	cd deployment && docker compose logs -f --tail=100 chemtriage

status: ## 查看服务状态
	cd deployment && docker compose ps

# ─── 开发 ──────────────────────────────────────────────────

test: ## 运行测试套件
	uv run pytest tests/ -v --tb=short

test-golden: ## 仅运行确定性黄金测试 (无需 LLM)
	uv run pytest tests/deterministic/ -v --tb=short

test-fast: ## 快速冒烟测试
	uv run pytest tests/deterministic/ tests/test_stoichiometry.py tests/test_reaction.py -v --tb=short

supplier-health: ## 生成供应商爬虫健康报告到 docs/ 和 results/
	PYTHONPATH=src python3 scripts/audit_supplier_health_report.py --publish

supplier-name-hints: ## 生成 PubChem/name-hint 覆盖报告到 docs/ 和 results/
	PYTHONPATH=src python3 scripts/audit_supplier_name_hint_coverage.py --publish

supplier-tool-example: ## 生成统一供应商工具契约示例 JSON
	PYTHONPATH=src python3 scripts/run_supplier_pipeline.py ethanol --format tool --output-json results/supplier_pipeline_tool_example_ethanol.json

supplier-refresh-stale: ## 增量刷新过期/稀疏的注册表条目 (不重爬全量)
	PYTHONPATH=src python3 -c "from chemtriage.tools.supplier_pipeline import run_incremental_refresh; import json; r = run_incremental_refresh(); print(json.dumps(r, indent=2, ensure_ascii=False))"

supplier-refresh-dry-run: ## 预览哪些条目需要刷新 (不实际爬取)
	PYTHONPATH=src python3 -c "from chemtriage.tools.supplier_pipeline import run_incremental_refresh; import json; r = run_incremental_refresh(dry_run=True); print(json.dumps(r, indent=2, ensure_ascii=False))"

# ─── 清理 ──────────────────────────────────────────────────

paper: ## 从 results/ 重算论文的每一张表、每一张图和每一个区间，然后编译
	@echo "== 表 =="
	$(PY) scripts/paper_tables.py
	$(PY) scripts/results_tables.py
	$(PY) scripts/protocol_report.py
	$(PY) scripts/error_profile.py
	$(PY) scripts/method_frontier.py --group frozen
	$(PY) scripts/method_frontier.py --group human
	@echo "== 区间（10000 次整群自助，约一分钟）=="
	$(PY) scripts/uncertainty.py --role held-out
	$(PY) scripts/uncertainty.py --role human --out tables/uncertainty_human.json
	@echo "== 图 =="
	$(PY) scripts/paper_figures.py --lang en --out figures
	$(PY) scripts/paper_figures.py --lang zh --out figures/zh
	@echo "== 可发布的逐运行表 =="
	$(PY) scripts/export_public_results.py
	@echo "== 核对论文里的数和重算出来的一致 =="
	$(PY) scripts/check_paper_numbers.py
	@echo "== 编译 =="
	cd paper && latexmk -pdf -interaction=nonstopmode main.tex >/dev/null
	@echo "paper/main.pdf"

paper-jcim-v1: ## 从正式 held-out r1 结果重建 JCIM v1 表、图和 PDF
	uv run --locked --extra paper python scripts/build_jcim_case_audit.py
	uv run --locked --extra paper python scripts/benchmark_construction_audit.py
	uv run --locked --extra paper python scripts/build_supporting_information.py
	uv run --locked --extra paper python scripts/build_jcim_v1_artifacts.py
	uv run --locked --extra paper python scripts/plot_jcim_v1_figures.py
	latexmk -cd -pdf -interaction=nonstopmode -halt-on-error -outdir=build paper/jcim_v1/main.tex
	latexmk -cd -pdf -interaction=nonstopmode -halt-on-error -outdir=build_si paper/jcim_v1/si.tex
	uv run --locked --extra paper python scripts/check_jcim_v1_manuscript.py
	uv run --locked --extra paper python scripts/check_jcim_v1_manuscript.py --check
	@echo "paper/jcim_v1/build/main.pdf"
	@echo "paper/jcim_v1/build_si/si.pdf"

check-numbers: ## 核对论文里写的数和 tables/ 里重算出来的一致
	$(PY) scripts/check_paper_numbers.py

check-refs: ## 核对 arXiv 引用，并确认非 arXiv 引用有人工来源记录
	$(PY) scripts/verify_references.py

clean: ## 清理 Docker 资源 (保留模型数据)
	cd deployment && docker compose down --rmi local
	@echo "✅ 已清理 (Ollama 模型数据已保留)"

clean-all: ## 完全清理 (包括模型数据)
	cd deployment && docker compose down --rmi local -v
	@echo "⚠️  已完全清理，包括 Ollama 模型数据"
