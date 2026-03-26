# ChemConsensus 高校实验室部署手册

## 系统要求

| 项目 | 最低配置 | 推荐配置 |
|------|---------|---------|
| CPU | 4 核 | 8 核 |
| 内存 | 16 GB | 32 GB |
| 磁盘 | 30 GB | 50 GB |
| GPU | 无 (CPU 推理) | NVIDIA 8GB+ VRAM |
| 系统 | Ubuntu 22.04 / macOS 13+ | Ubuntu 22.04 LTS |
| Python | 3.10+ | 3.12 |

---

## 方案一：Docker 部署（推荐）

### 1. 安装 Docker

```bash
# Ubuntu
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker $USER

# macOS
brew install --cask docker
```

### 2. 首次部署

```bash
git clone <repo-url> ChemConsensus
cd ChemConsensus
make setup    # 构建镜像 + 拉取 Ollama 模型 (~10GB)
```

### 3. 启动系统

```bash
make start    # 启动 Ollama + ChemConsensus
```

访问 `http://localhost:8501` 打开 Dashboard。

### 4. 日常运维

```bash
make status   # 查看服务状态
make logs     # 实时日志
make stop     # 停止
make restart  # 重启
```

---

## 方案二：直接安装

### 1. 安装 Python 环境

```bash
# 推荐使用 uv (高性能包管理器)
curl -LsSf https://astral.sh/uv/install.sh | sh
```

### 2. 安装 ChemConsensus

```bash
cd ChemConsensus

# 实验室部署 (核心 + LLM 客户端)
uv pip install ".[lab]"

# 完整安装 (含 RAG、UI、ML)
uv pip install ".[full]"
```

### 3. 安装 Ollama (离线 LLM)

```bash
# macOS
brew install ollama

# Linux
curl -fsSL https://ollama.ai/install.sh | sh

# 拉取推荐模型
ollama pull qwen2.5:14b    # 规划和仲裁
ollama pull qwen2.5:7b     # 安全评审
```

### 4. 配置环境变量

```bash
cp deployment/.env.example .env
# 编辑 .env 根据需要修改
```

### 5. 初始化安全知识库

```bash
# 入库 HKUST/ACS/OSHA 安全手册 + 102 种常用试剂 SDS
uv run python scripts/ingest_safety_docs.py --fetch-known --sds-dir data/supplier_sds/

# 添加本实验室的安全手册（可选）
uv run python scripts/ingest_safety_docs.py --pdf your_lab_manual.pdf --category regulation

# 添加仪器说明书（可选）
uv run python scripts/ingest_safety_docs.py --pdf IKA_manual.pdf --category instrument
```

知识库持久化在 `data/chroma_db/`，只需初始化一次。

### 6. 运行

```bash
# 确保 Ollama 正在运行
ollama serve &

# 启动 Dashboard
streamlit run src/chemconsensus/gui/app.py

# 或使用 CLI
chemconsensus --instruction "合成阿司匹林的方案"
```

---

## 离线模式说明

ChemConsensus 的核心物理仿真层（反应匹配、化学计量、热力学计算）**完全离线运行**，不依赖任何外部 API。

LLM 辅助功能（方案规划、安全评审、仲裁决策）支持两种模式：

| 模式 | 配置 | 网络要求 |
|------|------|---------|
| **离线** | Ollama + Qwen2.5 | 仅首次下载模型 |
| **在线** | OpenAI / DeepSeek | 持续网络连接 |

### 安全优先原则

- 确定性物理规则优先于 AI 推理
- AI 预测结果带可信度标记 (0.40-0.95)
- 低置信度预测自动触发人工复核提示
- 所有 LLM 调用默认关闭 (`allow_llm_fallback=False`)

---

## 故障排查

| 问题 | 解决方案 |
|------|---------|
| Ollama 无法启动 | 检查端口 11434 是否被占用 |
| 模型推理超慢 | 确认 GPU 驱动已安装，或使用更小模型 (`qwen2.5:7b`) |
| RDKit 安装失败 | 使用 `conda install -c conda-forge rdkit` |
| Dashboard 空白 | 检查 `streamlit` 是否安装：`pip install chemconsensus[ui]` |
| 测试失败 | 运行 `make test-golden` 确认核心物理层正常 |
